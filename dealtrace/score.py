"""Replay stored predictions. Vectorized CUAD threshold sweep, matching
The Atticus Project/cuad evaluate.py, commit 67faa0e6023b04fcaae6cc09497ab00e5d63a2a2.
"""

import json
import sys
from pathlib import Path

import numpy as np


def bag(text):
    return set(text.translate(str.maketrans("/", " ", ".,;:")).lower().split(" "))


def matches(a, b, parties):
    left, right = bag(a), bag(b)
    return (parties and a in b) or len(left & right) / len(left | right) >= 0.5


def sweep(rows, arm):
    tp, fp = [], []
    for row in rows:
        gold = [a["text"] for a in row["gold"]]
        preds = {
            h["text"]: h["probability"] for h in row["arms"][arm]["hits"] if h["text"]
        }
        matched = set()
        for a in gold:
            valid = {b for b in preds if matches(a, b, "Parties" in row["id"])}
            matched.update(valid)
            tp.append(max((preds[b] for b in valid), default=0))
        fp.extend(v for b, v in preds.items() if b not in matched)
    thresholds = np.r_[np.arange(0.99, 0, -0.01), 0.001, 0]
    good = (np.array(tp)[:, None] > thresholds).sum(0)
    bad = (np.array(fp)[:, None] > thresholds).sum(0)
    recall = np.r_[0, good / max(1, len(tp))]
    precision = np.r_[1, good / np.maximum(good + bad, 1)]
    precision = np.maximum.accumulate(precision[::-1])[::-1]
    return {
        "aupr": float(np.trapezoid(precision, recall)),
        "p80": float(max(precision[recall >= 0.8], default=0)),
    }


def complete(gold, hits):
    ranges = sorted((h["start"], h["end"]) for h in hits)
    for a in gold:
        cursor = a["answer_start"]
        for lo, hi in ranges:
            if lo <= cursor:
                cursor = max(cursor, hi)
        if cursor < a["answer_start"] + len(a["text"]):
            return False
    return True


def metrics(rows, arm):
    matrix = np.zeros((2, 2), dtype=int)
    covered = multi = nmulti = 0
    times = []
    for row in rows:
        run = row["arms"][arm]
        hits = run["hits"]
        times.append(run["ms"])
        matrix[
            int(bool(row["gold"])), int(any(h["probability"] >= 0.5 for h in hits))
        ] += 1
        if row["gold"]:
            hit = complete(row["gold"], hits)
            covered += hit
            if len(row["gold"]) > 1:
                nmulti += 1
                multi += hit
    tn, fp, fn, tp = matrix.ravel().tolist()
    return dict(
        accuracy=(tp + tn) / len(rows),
        balanced_accuracy=0.5 * (tp / max(tp + fn, 1) + tn / max(tn + fp, 1)),
        missed=fn / max(tp + fn, 1),
        complete=covered / max(1, tp + fn),
        multi=multi / max(nmulti, 1),
        p50_ms=float(np.median(times)),
        p95_ms=float(np.percentile(times, 95)),
        api_usd_per_query=0,
        **sweep(rows, arm),
    )


def intervals(rows, arms):
    """Paired 95% percentile intervals, resampling whole contracts."""
    grouped = {}
    for row in rows:
        grouped.setdefault(row["contract"], []).append(row)
    draws = np.random.default_rng(19).integers(len(grouped), size=(1000, len(grouped)))

    def paired(arm):
        totals = []
        for questions in grouped.values():
            positive = correct = covered = 0
            for row in questions:
                hits = row["arms"][arm]["hits"]
                correct += any(h["probability"] >= 0.5 for h in hits) == bool(
                    row["gold"]
                )
                if row["gold"]:
                    positive += 1
                    covered += complete(row["gold"], hits)
            totals.append((correct, len(questions), covered, positive))
        values = np.asarray(totals)[draws].sum(axis=1)
        return values[:, ::2] / np.maximum(values[:, 1::2], 1)

    base = paired("hybrid")
    return {
        a: dict(
            zip(
                ["accuracy", "complete"],
                np.percentile(paired(a) - base, [2.5, 97.5], axis=0).T.tolist(),
            )
        )
        for a in arms
        if a != "hybrid"
    }


def score(folder):
    manifest = json.loads((folder / "run.json").read_text())
    rows = [json.loads(s) for s in (folder / "traces.jsonl").read_text().splitlines()]
    if (
        not manifest.get("finished")
        or len(rows) != 41 * manifest["contracts"]
        or len({r["id"] for r in rows}) != len(rows)
    ):
        raise ValueError("Incomplete or duplicate evaluation")
    docs = {r["contract"]: r for r in rows}
    report = {
        "run": manifest,
        "questions": len(rows),
        "index_ms": sum(r["index_ms"] for r in docs.values()),
        "graph_ms": sum(r["graph_ms"] for r in docs.values()),
        "systems": {a: metrics(rows, a) for a in manifest["arms"]},
    }
    report["delta_vs_hybrid_95"] = intervals(rows, manifest["arms"])
    print(json.dumps(report["systems"], indent=2))
    categories = {
        c: {
            a: metrics([r for r in rows if r["category"] == c], a)
            for a in manifest["arms"]
        }
        for c in sorted({r["category"] for r in rows})
    }
    (folder / "categories.json").write_text(json.dumps(categories, indent=2))
    (folder / "summary.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    score(Path(sys.argv[1]))
