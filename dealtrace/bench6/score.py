"""Compute paired estimates only from a complete and internally consistent run."""

import argparse
import json

import numpy as np
from scipy.special import softmax

from ..bench5.common import ROOT, load, save, sha, times
from .corpus import released
from .prompts import verify
from .protocol import ARMS, READERS, folder
from .run import validate_hits


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def check_spec(root):
    spec = load(root / "run.json")["spec"]
    for name, digest in spec["sha256"].items():
        check(sha((ROOT / name).read_bytes()) == digest, "Changed " + name)
    return spec["plan"], sha(json.dumps(spec, sort_keys=True))


def require_complete(root, docs):
    names = {str(d.id) for d in docs}
    for stage in ["answers", "retrieved"]:
        if {p.stem for p in (root / stage).glob("*.json")} != names:
            raise ValueError(
                "Incomplete or unexpected " + stage + " files. No scores computed."
            )


def load_run(split):
    root = folder(split)
    q, docs, y, clean = released(split)
    require_complete(root, docs)
    plan, stamp = check_spec(root)
    if split == "test":
        check(
            stamp == check_spec(folder("validation"))[1], "Test differs from validation"
        )
        parent = load(root.parent / "v5-integrity.json")
    instance = load(root / "instance.json")
    check(
        instance["clean"] == clean and instance["docs"] == [d.id for d in docs],
        "Wrong sample",
    )
    rows = []
    n = 0
    for doc in docs:
        data = load(root / "answers" / f"{doc.id}.json")
        prev = load(root / "retrieved" / f"{doc.id}.json")
        validate_hits(doc, prev)
        check(prev["v6"] == data["run"] == stamp, "Mismatched fingerprint")
        if split == "test":
            original = {k: v for k, v in prev.items() if k != "v6"}
            check(
                sha(json.dumps(original, sort_keys=True, indent=2) + "\n")
                == parent[f"v5-nli-test/retrieved/{doc.id}.json"],
                "Different retrieval from V5",
            )
        check(
            all(
                prev[k] == data[k]
                for k in ("source", "doc", "graph", "namespace", "build_ms")
            ),
            "Wrong contract",
        )
        check(len(data["trials"]) == 17, "Wrong number of questions")
        s = doc.spans
        for j, row in enumerate(data["trials"]):
            check(set(row) == set(ARMS), "Missing comparison")
            seen = {}
            for arm, r in row.items():
                ref = prev["rows"][j][arm]
                check(
                    r["hits"] == sorted(ref["hits"])
                    and r["retrieval_ms"] == ref["retrieval_ms"],
                    "Different evidence",
                )
                logs = verify(r["llm"], q[j], [s[i] for i in r["hits"]])
                prob = r["prob"]
                check(set(prob) == set(READERS), "Missing reader")
                for v in prob.values():
                    check(
                        len(v) == 3 and min(v) >= 0 and abs(sum(v) - 1) < 1e-6,
                        "Invalid probabilities",
                    )
                check(
                    np.allclose(softmax(logs), prob["raw"]), "FLAN probability mismatch"
                )
                check(
                    np.argmax(prob["linear"]) == ref["pred"],
                    "Supervised replay mismatch",
                )
                k = tuple(r["hits"])
                if k in seen:
                    check(
                        seen[k]["llm"] == r["llm"]
                        and all(
                            np.allclose(seen[k]["prob"][t], prob[t]) for t in READERS
                        ),
                        "Identical evidence has inconsistent answer",
                    )
                seen[k] = r
            n += len(seen)
        rows.append(data)
    return rows, y, clean, stamp, plan, n


def divide(a, b):
    x, y = np.broadcast_arrays(a, b)
    return np.divide(x, y, where=y != 0, out=np.zeros(x.shape, dtype=float))


def macro(cm):
    tp = np.diagonal(cm, axis1=-2, axis2=-1)
    return divide(2 * tp, cm.sum(axis=-2) + cm.sum(axis=-1)).mean(axis=-1)


class Pairs:
    def __init__(self, doc_keys, labels):
        self.y = labels
        keys, idx = np.unique(doc_keys, return_inverse=True)
        self.groups = len(keys)
        self.index = idx
        rng = np.random.default_rng(61214)
        picks = rng.integers(self.groups, size=(5000, self.groups))
        self.weights = np.stack(
            [np.bincount(row, minlength=self.groups) for row in picks]
        )

    def counts(self, pred):
        flattened = self.index * 9 + 3 * self.y + pred
        return np.bincount(flattened, minlength=self.groups * 9).reshape(self.groups, 9)

    def stats(self, pred):
        group = self.counts(pred)
        boot = (self.weights @ group).reshape(-1, 3, 3)
        cm = group.sum(axis=0).reshape(3, 3)
        return cm, np.trace(boot, axis1=1, axis2=2) / boot.sum(axis=(1, 2)), macro(boot)

    def compare(self, left, right):
        lc, la, lf = self.stats(left)
        rc, ra, rf = self.stats(right)
        correct = (left == self.y).astype(int) - (right == self.y).astype(int)
        return {
            "accuracy": float(correct.mean()),
            "macro_f1": float(macro(lc) - macro(rc)),
            "wins": int((correct == 1).sum()),
            "losses": int((correct == -1).sum()),
            "accuracy_ci": np.quantile(la - ra, [0.025, 0.975]).tolist(),
            "macro_f1_ci": np.quantile(lf - rf, [0.025, 0.975]).tolist(),
        }


def risk(prob, y, keep):
    guess = prob.argmax(axis=1)
    n = int(keep.sum())
    return {
        "accepted": n,
        "coverage": float(keep.mean()),
        "errors": int(((guess != y) & keep).sum()),
        "error_rate": float((guess[keep] != y[keep]).mean()) if n else None,
        "missed_contradictions": int(((y == 2) & (guess != 2) & keep).sum()),
    }


def matched(prob, y, n):
    keep = np.zeros(len(y), dtype=bool)
    keep[np.argsort(-prob.max(axis=1), kind="stable")[:n]] = True
    return risk(prob, y, keep)


def summarize(records, truth, threshold):
    pairs = [
        (record, trial, g)
        for record, gold in zip(records, truth, strict=True)
        for trial, g in zip(record["trials"], gold, strict=True)
    ]
    y = np.array([g[0] for _, _, g in pairs])
    multi = np.array([len(g[1]) > 1 for _, _, g in pairs])
    groups = [r["source"] for r, _, _ in pairs]
    paired = Pairs(groups, y)
    scores = {}
    ablation = {}
    predictions = {}
    for arm in ARMS:
        hits = [(trial[arm], d["overhead"], g[1]) for d, trial, g in pairs]
        complete = [
            set(target) <= set(hit["hits"]) for hit, _, target in hits if target
        ]
        scores[arm] = {
            "evidence": float(np.mean(complete)),
            "truncated": sum(t["llm"]["truncated"] for t, _, _ in hits),
            "multi_complete": float(
                np.mean([set(e) <= set(t["hits"]) for t, _, e in hits if len(e) > 1])
            ),
            "readers": {},
        }
        post = {}
        for reader in READERS:
            prob = np.asarray([hit["prob"][reader] for hit, _, _ in hits])
            post[reader] = prob
            pred = prob.argmax(axis=1)
            predictions[arm, reader] = pred
            cm = paired.counts(pred).sum(axis=0).reshape(3, 3)
            cost = [
                hit["retrieval_ms"]
                + ms[reader]
                + (
                    hit["llm"]["ms"]
                    if reader in ("raw", "calibrated", "combined")
                    else 0
                )
                for hit, ms, _ in hits
            ]
            scores[arm]["readers"][reader] = {
                "correct": int((pred == y).sum()),
                "accuracy": float((pred == y).mean()),
                "macro_f1": float(macro(cm)),
                "multi_accuracy": float((pred[multi] == y[multi]).mean()),
                "matrix": cm.tolist(),
                "recall": divide(np.diag(cm), cm.sum(axis=1)).tolist(),
                "log_loss": float(
                    -np.log(np.clip(prob[np.arange(len(y)), y], 1e-12, 1)).mean()
                ),
                **times(cost),
            }
        keep = post["reader"].max(axis=1) >= threshold
        scores[arm]["review"] = {
            "reader": risk(post["reader"], y, keep),
            "linear_matched": matched(post["linear"], y, keep.sum()),
        }
        ablation[arm] = {
            k: paired.compare(predictions[arm, a], predictions[arm, b])
            for k, a, b in [
                ("head_vs_linear", "reader", "linear"),
                ("head_vs_raw", "reader", "raw"),
                ("combined_vs_head", "combined", "reader"),
                ("calibration_vs_raw", "calibrated", "raw"),
                ("combined_vs_linear", "combined", "linear"),
                ("combined_vs_raw", "combined", "raw"),
            ]
        }
    comparisons = {
        r: {
            a: paired.compare(predictions["graph", r], predictions[a, r])
            for a in ARMS
            if a != "graph"
        }
        for r in READERS
    }
    p = ablation["graph"]["head_vs_linear"]
    e = ablation["graph"]["combined_vs_head"]
    return {
        "questions": len(y),
        "contracts": len(records),
        "groups": paired.groups,
        "multi": int(multi.sum()),
        "evidence_claims": sum(bool(g[1]) for _, _, g in pairs),
        "arms": scores,
        "ablations": ablation,
        "graph_deltas": comparisons,
        "strong_head_gain": bool(p["macro_f1"] >= 0.03 and p["macro_f1_ci"][0] > 0),
        "flan_adds_value": bool(e["macro_f1_ci"][0] > 0 and e["accuracy"] >= 0),
        "graph_specific": {
            r: all(
                comparisons[r][a]["accuracy"] >= 0.03
                and comparisons[r][a]["accuracy_ci"][0] > 0
                for a in ("trained", "nearby", "shuffled")
            )
            for r in READERS
        },
    }


def score(split):
    root = folder(split)
    records, gold, clean, stamp, plan, distinct = load_run(split)
    output = summarize(records, gold, plan["threshold"])
    if len(clean) != len(records):
        keep = [i for i, r in enumerate(records) if r["doc"] in clean]
        output["clean"] = summarize(
            [records[i] for i in keep], [gold[i] for i in keep], plan["threshold"]
        )
    output.update(
        {
            "run": stamp,
            "split": split,
            "unique_prompts": distinct,
            "threshold": plan["threshold"],
            "graph_edges": sum(len(d["graph"]) for d in records),
            "build_ms": {
                k: sum(d["build_ms"][k] for d in records)
                for k in records[0]["build_ms"]
            },
            "margin_ms": sum(d["reader_index_ms"] for d in records),
        }
    )
    path = root / "summary.json"
    if path.exists():
        check(load(path) == output, "Recomputed values disagree")
    else:
        save(path, output)
    print(
        "Verified",
        split,
        output["contracts"],
        "contracts",
        output["questions"],
        "questions",
        distinct,
        "unique FLAN decisions",
    )
    for name, r in output["arms"]["graph"]["readers"].items():
        print(name, round(r["accuracy"], 4), round(r["macro_f1"], 4))
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("split", choices=["validation", "test"])
    score(p.parse_args().split)
