"""Fit the next-slot models only on training contracts with nested held-out anchors."""

from collections import Counter
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from dealtrace.graph import digest
from dealtrace.retrieve import top
from dealtrace.v2.data import ROOT, paragraph, query
from dealtrace.v2.features import BUDGET, build, targets
from dealtrace.v2.model import folds, reader, save
from dealtrace.v2.provenance import fingerprint
from dealtrace.v2.ranking import queries, question_vector, train, training_examples

from .bundles import JOINT, PairIndex, context, linear, vocabulary
from .candidates import sample


def fit(X, y):
    scaler = StandardScaler().fit(X)
    clf = LogisticRegression(alpha=5.0, random_state=19, max_iter=250).fit(
        scaler.transform(X), y
    )
    weight = clf.coef_[0] / scaler.scale_
    return {"weight": weight, "bias": float(clf.intercept_[0] - weight @ scaler.mean_)}


def inner_folds(rows):
    for half in range(2):
        yield rows[1 - half :: 2], rows[half::2]


def add_question(X, Y, x, y, ctx, logits):
    order = top(logits)
    for slot in range(1, min(BUDGET, len(order))):
        remaining = order[slot:]
        if not y[remaining].any():
            break
        for arm in JOINT:
            X[arm].append(ctx.matrix(x, order[:slot], arm)[remaining])
        Y.append(y[remaining])


def ceilings(ps, gold, x, logits, pairs, counts):
    if not gold:
        return
    counts["positive"] += 1
    needed = {
        i
        for i, p in enumerate(ps)
        if any(
            p.start < a["answer_start"] + len(a["text"]) and a["answer_start"] < p.end
            for a in gold
        )
    }
    pool = set(x.pool)
    seed = {x.pool[k] for k in top(logits)[:BUDGET]}
    nearby = {i + d for i in seed for d in (-2, -1, 1, 2)}
    linked = {j for i in seed for j in pairs.routes.get(i, {})}
    if needed <= pool and sum(len(ps[i].text) for i in needed) <= 4000:
        counts["pool_4000_chars"] += 1
    if len(needed) > 5:
        return
    if needed <= pool:
        counts["pool_five"] += 1
    if needed <= seed:
        counts["teacher_five"] += 1
    if needed <= seed | linked and not needed <= seed | nearby:
        counts["only_linked"] += 1
    for extra, label in [(nearby, "prox"), (linked, "links")]:
        if needed <= pool | extra:
            counts["pool_plus_" + label] += 1


async def fit_joint(base, rank, enc):
    X = {arm: [] for arm in JOINT}
    Y = []
    counts = Counter()
    for outer, (fit_docs, held) in enumerate(folds(base, rank)):
        if not held:
            continue
        rows = [batch async for batch in training_examples(fit_docs, held, enc)]
        model = reader(fit_docs)
        for teacher, validation in inner_folds(list(zip(held, rows, strict=True))):
            teacher_rows = [row for _, batch in teacher for row in batch]
            anchor = fit(
                np.vstack([x.common for _, x, _, _ in teacher_rows]),
                np.concatenate([y for _, _, y, _ in teacher_rows]),
            )
            for item, batch in validation:
                text = paragraph(item)["context"]
                doc = await build(text, model, enc)
                ps, dense = doc.ps, doc.dense
                bits = vocabulary(ps)
                index = PairIndex(doc.graph)
                for j, (cat, q) in enumerate(queries(item)):
                    if model.cats[j] != cat:
                        raise ValueError("Category mismatch")
                    if not q["answers"]:
                        continue
                    x = sample(
                        doc,
                        cat,
                        q["question"],
                        j,
                        question_vector(enc, query(cat, q["question"])),
                    )
                    y = targets(ps, x.pool, q["answers"])
                    logits = linear(anchor, x.common)
                    ceilings(ps, q["answers"], x, logits, index, counts)
                    ctx = context(ps, dense, bits, index, x.pool)
                    add_question(X, Y, x, y, ctx, logits)
            print("training only", outer, dict(counts), flush=True)
    labels = np.concatenate(Y)
    return {arm: fit(np.vstack(X[arm]), labels) for arm in JOINT}, dict(counts)


async def models(base, rank, cal, enc):
    rankers, thresholds = await train(base, rank, cal, enc)
    key = digest(
        fingerprint()
        + "".join(
            Path("dealtrace/v3/" + name + ".py").read_text()
            for name in ("training", "bundles", "candidates")
        )
    )
    path = ROOT.parent / "v3" / (key + ".joblib")
    if not path.exists():
        save(path, await fit_joint(base, rank, enc))
    joint, counts = joblib.load(path)
    return (
        rankers["hybrid"],
        {k: thresholds[k] for k in ("dense", "hybrid")},
        joint,
        counts,
    )
