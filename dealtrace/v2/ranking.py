"""Contract-disjoint ranker fitting, threshold selection and answer decoding."""

from functools import lru_cache

import joblib
import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from dealtrace.graph import digest
from dealtrace.reader import grouped
from dealtrace.retrieve import top

from .data import ROOT, paragraph, query
from .features import ARM_NAMES, BUDGET, build, sample, targets
from .model import folds, key_for, reader, save
from .spans import select


def queries(doc):
    return sorted(grouped(paragraph(doc)).items())


@lru_cache(maxsize=256)
def question_vector(enc, text):
    return enc([text])[0]


async def training_examples(fit, held, enc):
    model = reader(fit)
    version = key_for(fit)
    for item in held:
        para = paragraph(item)
        key = digest(version + para["context"] + item["title"])
        path = ROOT / "features" / (key + ".joblib")
        if path.exists():
            yield joblib.load(path)
            continue
        doc = await build(para["context"], model, enc)
        questions = queries(item)
        examples = []
        for j, (cat, q) in enumerate(questions):
            if model.cats[j] != cat:
                raise ValueError("Question categories changed")
            features = sample(
                doc,
                cat,
                q["question"],
                j,
                question_vector(enc, query(cat, q["question"])),
            )
            y = targets(doc.ps, features.pool, q["answers"])
            examples.append((cat, features, y, bool(q["answers"])))
        save(path, examples)
        yield examples


def fit_rankers(rows):
    y = np.concatenate([r[2] for r in rows])
    result = {}
    for arm in ARM_NAMES[1:]:
        X = np.vstack([r[1].matrix(arm) for r in rows])
        clf = make_pipeline(
            StandardScaler(),
            LogisticRegression(alpha=5.0, random_state=19, max_iter=250),
        )
        clf.fit(X, y)
        result[arm] = clf
    return result


def order_scores(rankers, features, arm):
    logits = rankers["hybrid" if arm == "dense" else arm].decision_function(
        features.matrix(arm)
    )
    if arm == "dense":
        positions = [features.pool.index(i) for i in features.dense]
    else:
        positions = top(logits)[:BUDGET]
    return [(features.pool[pos], float(logits[pos])) for pos in positions]


def threshold(rows):
    # Choose a cutoff for balanced accuracy on the calibration set only.
    grid = np.linspace(-6, 2, 81)
    scores = np.array([v for _, v, _ in rows])
    truth = np.array([v for _, _, v in rows], dtype=bool)
    if not truth.any() or truth.all():
        return 0.0
    guesses = scores[:, None] >= grid
    objective = guesses[truth].mean(axis=0) - guesses[~truth].mean(axis=0)
    optimal = grid[objective == objective.max()]
    return float(optimal[len(optimal) // 2])


def calibrate(rankers, rows):
    thresholds = {}
    for arm in ARM_NAMES:
        data = [
            (cat, max(score for _, score in order_scores(rankers, x, arm)), positive)
            for cat, x, _, positive in rows
        ]
        shared = threshold(data)
        result = {}
        for cat in sorted({r[0] for r in data}):
            part = [r for r in data if r[0] == cat]
            pos = sum(r[2] for r in part)
            minority = min(pos, len(part) - pos)
            weight = minority / (minority + 16)
            result[cat] = weight * threshold(part) + (1 - weight) * shared
        thresholds[arm] = result
    return thresholds


async def train(base, rank, cal, enc, small=False):
    root = ROOT / "rankers"
    key = digest(key_for(base + rank + cal) + str(small))
    path = root / (key + ".joblib")
    if path.exists():
        return joblib.load(path)
    rows = []
    for i, (fit, held) in enumerate(folds(base, rank)):
        if not held:
            break
        async for examples in training_examples(fit, held[:4] if small else held, enc):
            rows.extend(examples)
            print("rank fold", i, len(rows) // 41, flush=True)
    rankers = fit_rankers(rows)
    calibration = []
    async for examples in training_examples(
        base + rank, cal[:2] if small else cal, enc
    ):
        calibration.extend(examples)
        print("calibration", len(calibration) // 41, flush=True)
    result = (rankers, calibrate(rankers, calibration))
    save(path, result)
    return result


def answer(doc, rankers, thresholds, arm, cat, j, features):
    selection = order_scores(rankers, features, arm)
    answers = []
    context = []
    for i, value in selection:
        p = doc.ps[i]
        path = features.paths.get(i, []) if arm == "graph" else []
        s = value - thresholds[arm][cat]
        context.append(
            {"start": p.start, "end": p.end, "path": path, "score": float(expit(s))}
        )
        snippets = select(p, cat, doc.parts[i], doc.values[i][:, j])
        for k, piece in enumerate(snippets):
            relative = piece.start - p.start
            if (
                not piece.text
                or p.text[relative : relative + len(piece.text)] != piece.text
            ):
                raise ValueError("Non-verbatim answer")
            answers.append(
                {
                    "text": piece.text,
                    "answer_start": piece.start,
                    "start": p.start,
                    "end": p.end,
                    "path": path,
                    "probability": float(expit(s - 1.4 * k)),
                }
            )
    # CUAD takes the last probability for repeated prediction text.
    answers.sort(key=lambda x: x["probability"])
    return {
        "hits": answers,
        "passages": context,
        "candidates": len(features.pool) if arm != "dense" else len(selection),
        "characters": sum(p["end"] - p["start"] for p in context),
    }
