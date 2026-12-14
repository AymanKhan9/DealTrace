"""Post-run, training-only sensitivity checks. Uses cached encodings and no LLM."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import GroupKFold

from dealtrace.graph import digest
from dealtrace.v4.encode import key
from dealtrace.v4.metrics import interval, save
from dealtrace.v4.rank import TOP, WIDTH, Article, labels, offsets
from dealtrace.v4.run import article_key, fit_groups
from dealtrace.v4.source import CACHE, FILES, groups
from dealtrace.v4.timeline import extract, projection

SEEDS = tuple(range(8))
OUT = Path("results/v4-ablation.json")


def data():
    info = json.loads(Path("results/v4-dev/freeze.json").read_text())["config"]
    for name, pin in info["files"].items():
        assert sha256(Path(name).read_bytes()).hexdigest() == pin
    assert (
        sha256((CACHE / FILES["train"][0]).read_bytes()).hexdigest()
        == info["data"]["train"]
    )
    used = set()
    edge = Counter()
    questions, x, y = [], [], []
    nulls = {i: [] for i in SEEDS}
    for dev, source in [(False, fit_groups()), (True, groups("dev"))]:
        for text, batch in source:
            identity = article_key(text)
            assert identity not in used
            used.add(identity)
            a = Article(text, projection(extract(text)[1]))
            seed = a.seed
            for i, route in a.route.items():
                for kind in ("PREVIOUS_DATED", "NEXT_DATED"):
                    for j in route.get(kind, []):
                        edge["chronology"] += 1
                        edge["within_two"] += int(abs(i - j) <= 2)
            path = key(text, [row["question"] for _, row in batch])
            if not path.exists():
                raise RuntimeError("Missing local training features")
            with np.load(path) as z:
                d, c = z["dense"], z["cross"]
            for i, (_, row) in enumerate(batch):
                args = row["question"], d[i], c[i]
                real = a.matrix(*args, "graph").astype("f")
                assert real.shape[1] == 59 and WIDTH["nearby"] == 29
                x.append(real)
                start = len(y)
                y.extend(labels(a.spans, row))
                questions.append((digest(text), dev, bool(offsets(row)), start, len(y)))
                for salt in SEEDS:
                    a.seed = seed ^ salt
                    alt = a.matrix(*args, "shuffled").astype("f")
                    assert np.array_equal(alt[:, :29], real[:, :29])
                    nulls[salt].append(alt[:, 29:])
                a.seed = seed
    return (
        questions,
        np.vstack(x),
        np.array(y),
        {k: np.vstack(v) for k, v in nulls.items()},
        edge,
    )


def score(x, y, questions, splits):
    hits = {}
    for fit, check in splits:
        fit_ids = {questions[i][0] for i in fit}
        assert not any(questions[i][0] in fit_ids for i in check)
        train = np.concatenate([np.arange(*questions[i][-2:]) for i in fit])
        model = HistGradientBoostingClassifier(
            max_iter=85,
            max_leaf_nodes=12,
            min_samples_leaf=30,
            learning_rate=0.08,
            l2_regularization=1,
            early_stopping=False,
            random_state=42,
        ).fit(x[train], y[train])
        test = np.concatenate([np.arange(*questions[i][-2:]) for i in check])
        scores = model.decision_function(x[test])
        cursor = 0
        for i in check:
            _, _, positive, lo, hi = questions[i]
            n = hi - lo
            if positive:
                assert i not in hits
                chosen = np.argsort(-scores[cursor : cursor + n], kind="stable")[:TOP]
                hits[i] = int(y[lo + chosen].any())
            cursor += n
    return np.array([hits[i] for i in sorted(hits)], dtype=int)


def matrices(x, nulls):
    yield "date", x[:, :23]
    yield "nearby", x[:, :29]
    structural = [29 + 6 * j + k for j in range(4) for k in (0, 1, 2, 5)]
    yield "link_relevance_and_count", x[:, list(range(29)) + structural]
    yield "no_inferred_bounds_or_joint_rank", x[:, :53]
    yield "no_nearby_block", np.column_stack([x[:, :23], x[:, 29:]])
    yield "graph", x
    for salt, arr in nulls.items():
        yield f"shuffle_{salt}", np.column_stack([x[:, :29], arr])


def main():
    q, x, y, nulls, edges = data()
    fit, dev = [
        np.array([i for i, row in enumerate(q) if row[1] == flag])
        for flag in (False, True)
    ]
    assert len(dev) == 232
    folds = list(GroupKFold(5).split(fit, groups=[q[i][0] for i in fit]))
    checks = {
        "validation": [(fit, dev)],
        "fit_grouped_oof": [(fit[tr], fit[te]) for tr, te in folds],
    }
    result = {"seeds_xor": SEEDS, "training_edges": dict(edges)}
    for phase, splits in checks.items():
        indices = sorted(i for _, part in splits for i in part)
        ids = [q[i][0] for i in indices if q[i][2]]
        scores = {}
        for name, matrix in matrices(x, nulls):
            v = score(matrix, y, q, splits)
            assert len(v) == len(ids)
            scores[name] = v
            print(phase, name, int(v.sum()), len(ids), flush=True)
        if phase == "validation":
            recorded = json.loads(Path("results/v4-dev/retrieval.json").read_text())[
                "systems"
            ]
            for name in ("date", "nearby", "graph", "shuffled"):
                assert np.isclose(
                    scores["shuffle_0" if name == "shuffled" else name].mean(),
                    recorded[name]["coverage"],
                )
        shuffled = np.stack([scores[f"shuffle_{i}"] for i in SEEDS])
        result[phase] = {
            "articles": len({q[i][0] for i in indices}),
            "questions": len(indices),
            "answerable": len(ids),
            "hits": {k: int(v.sum()) for k, v in scores.items()},
            "coverage": {k: float(v.mean()) for k, v in scores.items()},
            "graph_minus": {
                k: interval(scores["graph"] - v, ids)
                for k, v in scores.items()
                if k != "graph"
            },
            "graph_minus_seed_mean": interval(
                scores["graph"] - shuffled.mean(axis=0), ids
            ),
            "seed_mean": float(shuffled.mean()),
            "seed_sd": float(shuffled.mean(axis=1).std()),
        }
    save(OUT, result)


if __name__ == "__main__":
    main()
