"""Score completed predictions. No target values pass into an inference method."""

import json
import runpy

import numpy as np

from .rank import ARMS, offsets
from .report import report
from .source import asset, groups


def save(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, indent=2, allow_nan=False))
    temp.replace(path)


def interval(values, groups_):
    article, inv = np.unique(groups_, return_inverse=True)
    n = len(article)
    weights = np.bincount(inv)
    sums = np.bincount(inv, weights=values)
    ids = np.random.default_rng(19).integers(0, n, (2000, n))
    sample = sums[ids].sum(axis=1) / weights[ids].sum(axis=1)
    return {
        "delta": float(np.mean(values)),
        "ci95": np.quantile(sample, [0.025, 0.975]).tolist(),
        "wins": int(np.sum(values > 0)),
        "losses": int(np.sum(values < 0)),
    }


def paired(rows, key):
    return {
        arm: interval(
            np.array([r["graph"][key] - r[arm][key] for r in rows]),
            [r["article"] for r in rows],
        )
        for arm in ARMS
        if arm != "graph"
    }


def mean(rows, a, key):
    return float(np.mean([r[a][key] for r in rows])) if rows else None


def score(folder, split, llm=False):
    scorer = runpy.run_path(str(asset("scorer")))
    metrics = []
    refs = {}
    expected = 0
    examples = {}
    for text, batch in groups(split):
        from dealtrace.graph import digest

        article = digest(text)
        retrieval = json.loads((folder / "retrieved" / (article + ".json")).read_text())
        if len(batch) != len(retrieval["items"]):
            raise ValueError("Incomplete batch")
        for (idx, gold), row in zip(batch, retrieval["items"], strict=True):
            if row["id"] != idx or row["question"] != gold["question"]:
                raise ValueError("Question mismatch")
            expected += 1
            targets = gold["targets"]
            refs[idx] = targets
            annotated = offsets(gold)
            out = {"article": article, "answerable": bool(annotated), "id": idx}
            if llm:
                answers = json.loads((folder / "answers" / f"{idx}.json").read_text())
            for arm, pred in row["arms"].items():
                spans = [h["span"] for h in pred["hits"]]
                covered = int(
                    any(i <= a < b <= j for i, j in spans for a, b in annotated)
                )
                out[arm] = {"coverage": covered, "ms": pred["ms"]}
            if llm:
                for arm in (*ARMS, "closed"):
                    res = answers[arm]
                    pred = res["answer"]
                    out.setdefault(arm, {}).update(
                        answer=pred,
                        exact=max(scorer["compute_exact"](s, pred) for s in targets),
                        f1=max(scorer["compute_f1"](s, pred) for s in targets),
                        total_ms=res["ms"] + out.get(arm, {}).get("ms", 0),
                        tokens=res["tokens"],
                    )
                if out["graph"]["exact"] != out["hybrid"]["exact"]:
                    winner = "graph" if out["graph"]["exact"] else "hybrid"
                    if winner not in examples:
                        examples[winner] = {
                            "question": row["question"],
                            "article": gold["idx"].split("#")[0],
                            "gold": targets,
                            "arms": {
                                arm: {
                                    "answer": answers[arm]["answer"],
                                    "hits": [
                                        {
                                            **h,
                                            "text": text[slice(*h["span"])],
                                            "sources": [
                                                [
                                                    {
                                                        **e,
                                                        "quote": text[
                                                            slice(*e["evidence"])
                                                        ],
                                                    }
                                                    for e in path
                                                ]
                                                for path in h["paths"]
                                            ],
                                        }
                                        for h in row["arms"][arm]["hits"]
                                    ],
                                }
                                for arm in ("hybrid", "graph")
                            },
                        }
            metrics.append(out)
    positive = [r for r in metrics if r["answerable"]]
    negative = [r for r in metrics if not r["answerable"]]
    systems = {}
    for arm in (*ARMS, "closed") if llm else ARMS:
        item = {"api_usd": 0}
        if arm != "closed":
            item.update(
                coverage=mean(positive, arm, "coverage"),
                retrieval_ms=mean(metrics, arm, "ms"),
            )
        if llm:
            official = scorer["get_raw_scores"](
                {r["id"]: r[arm]["answer"] for r in metrics}, refs
            )
            assert official["total"] == expected
            item.update(
                exact=official["exact"] / 100,
                f1=official["f1"] / 100,
                answerable_em=mean(positive, arm, "exact"),
                unanswerable_em=mean(negative, arm, "exact"),
                mean_ms=mean(metrics, arm, "total_ms"),
                p95_ms=float(np.percentile([r[arm]["total_ms"] for r in metrics], 95)),
                tokens=mean(metrics, arm, "tokens"),
            )
        systems[arm] = item
    summary = {
        "split": split,
        "questions": expected,
        "answerable": len(positive),
        "articles": len({r["article"] for r in metrics}),
        "systems": systems,
        "coverage_pairs": paired(positive, "coverage"),
    }
    if llm:
        summary["exact_pairs"] = paired(metrics, "exact")
        summary["f1_pairs"] = paired(metrics, "f1")
        summary["examples"] = examples
        summary["decisive"] = all(
            v["ci95"][0] > 0 and v["delta"] >= 0.03
            for v in summary["exact_pairs"].values()
        )
    if llm:
        report(folder, summary)
    save(folder / ("summary.json" if llm else "retrieval.json"), summary)
    print(
        json.dumps(
            {
                arm: {
                    k: round(v, 4)
                    for k, v in s.items()
                    if k in ("coverage", "exact", "f1")
                }
                for arm, s in systems.items()
            }
        ),
        flush=True,
    )
    return summary
