"""Paired scoring. No model selection here. Resample contracts, never individual claims."""

import numpy as np
from sklearn.metrics import f1_score

from .common import paired, times


def compute(records, docs, truth, arms, reader="pred"):
    by_doc = {r["doc"]: r for r in records}
    if len(by_doc) != len(docs):
        raise ValueError("Missing document checkpoints")
    rows = []
    for source, gold in zip(docs, truth, strict=True):
        rec = by_doc[source.id]
        if rec["source"] != source.key or len(rec["rows"]) != len(gold):
            raise ValueError("Mismatch between record and evaluation document")
        for j, ((label, evidence), run) in enumerate(
            zip(gold, rec["rows"], strict=True)
        ):
            if reader == "flan" and "flan" not in run[arms[0]]:
                continue
            row = {
                "doc": source.key,
                "j": j,
                "label": label,
                "positive": bool(evidence),
                "multi": len(evidence) > 1,
            }
            for arm in arms:
                trial = run[arm]
                pred = trial[reader]
                chosen = trial["hits"]
                if len(chosen) != len(set(chosen)) or not all(
                    0 <= i < len(source.bounds) for i in chosen
                ):
                    raise ValueError("Unknown span")
                row[arm] = {
                    "accuracy": int(pred == label),
                    "answer": pred,
                    "complete": int(set(evidence) <= set(chosen)),
                    "recall": len(set(evidence) & set(chosen)) / max(1, len(evidence)),
                    "chars": sum(
                        source.bounds[i][1] - source.bounds[i][0] for i in chosen
                    ),
                    "ms": trial["ms"]
                    if reader == "pred"
                    else trial["retrieval_ms"] + trial["flan_ms"],
                    "tokens": trial.get("tokens", 0),
                }
            rows.append(row)
    parts = {
        "accuracy": rows,
        "complete": [r for r in rows if r["positive"]],
        "multi": [r for r in rows if r["multi"]],
    }
    out = {
        "questions": len(rows),
        "positive": len(parts["complete"]),
        "multi": len(parts["multi"]),
        "documents": len({r["doc"] for r in rows}),
        "arms": {},
        "comparisons": {},
    }
    for arm in arms:
        values = {
            k: [r[arm]["complete" if k == "multi" else k] for r in cases]
            for k, cases in parts.items()
        }
        summary = {k: float(np.mean(v)) for k, v in values.items()}
        summary["macro_f1"] = float(
            f1_score(
                [r["label"] for r in rows],
                [r[arm]["answer"] for r in rows],
                labels=[0, 1, 2],
                average="macro",
                zero_division=0,
            )
        )
        summary["span_recall"] = float(
            np.mean([r[arm]["recall"] for r in parts["complete"]])
        )
        summary["mean_chars"] = float(np.mean([r[arm]["chars"] for r in rows]))
        summary["mean_tokens"] = float(np.mean([r[arm]["tokens"] for r in rows]))
        out["arms"][arm] = {**summary, **times([r[arm]["ms"] for r in rows])}
        if arm != "graph":
            out["comparisons"][arm] = {
                k: paired(
                    [r["doc"] for r in cases],
                    [r["graph"]["complete" if k == "multi" else k] for r in cases],
                    values[k],
                )
                for k, cases in parts.items()
            }
    out["clears"] = {
        a: {m: v["delta"] >= 0.03 and v["ci95"][0] > 0 for m, v in metrics.items()}
        for a, metrics in out["comparisons"].items()
    }
    return out
