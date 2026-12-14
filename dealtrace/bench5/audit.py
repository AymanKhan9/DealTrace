"""Recompute all budget points from the saved orders and replay-all decisions."""

from collections import Counter

from .common import OUT, load, paired, save
from .impact import score


def audit_impact(folder):
    plan = load(folder / "run.json")["spec"]["plan"]
    cases = [load(folder / f"room-{i}.json") for i in range(plan["rooms"])]
    rows = [r for case in cases for r in case["rows"]]
    if len(rows) != plan["rooms"] * 12:
        raise ValueError("Wrong room count")
    if any(len({row["case"] for row in x["rows"]}) != 12 for x in cases):
        raise ValueError("Duplicate intervention")
    all_counts = Counter()
    curves = {}
    scores = {}
    for arm in plan["controls"]:
        curve = []
        details = []
        for row in rows:
            ref = set(row["arms"]["all"]["k"]["18"]["pred"])
            if ref != set(row["expected"]):
                raise ValueError("Fixture expectation disagrees with exhaustive replay")
            rank = row["arms"][arm]["order"]
            if len(set(rank)) != len(rank) or not set(rank) <= set(
                row["arms"]["all"]["order"]
            ):
                raise ValueError("Eligibility or uniqueness error")
            for k in plan["budgets"]:
                prefix = rank if arm == "all" else rank[:k]
                if set(row["arms"][arm]["k"][str(k)]["pred"]) != ref.intersection(
                    prefix
                ):
                    raise ValueError("Verifier differs from reference")
            details.append((rank, ref))
            if arm == "graph":
                all_counts[row["case"]] += 1
                if row["dropped"] != len(ref):
                    raise ValueError("Missing guard test")
        by_case = {}
        for k in range(1, 19):
            picks = [rank if arm == "all" else rank[:k] for rank, g in details]
            exact = [
                int(g.issubset(r)) for r, (_, g) in zip(picks, details, strict=True)
            ]
            found = sum(
                len(g.intersection(r)) for r, (_, g) in zip(picks, details, strict=True)
            )
            total = sum(len(g) for _, g in details)
            checks = sum(map(len, picks))
            curve.append(
                {
                    "k": k,
                    "changes_exact": sum(exact),
                    "true_approvals_found": found,
                    "recall": found / total,
                    "total_checks": checks,
                    "extra_checks": checks - found,
                }
            )
            if k == plan["primary_k"]:
                scores[arm] = exact
                for name in sorted({x["case"] for x in rows}):
                    by_case[name] = sum(
                        v for x, v in zip(rows, exact, strict=True) if x["case"] == name
                    )
        curves[arm] = {
            "points": curve,
            "first_perfect_k": next(
                (
                    r["k"]
                    for r in curve
                    if r["changes_exact"] == len(rows) and arm != "all"
                ),
                None,
            ),
            "cases": by_case,
        }
    summary = load(folder / "summary.json")
    replay = score(cases)
    if any(summary.get(k) != v for k, v in replay.items() if k != "peak_kib"):
        raise ValueError("Saved impact summary differs from per-room traces")
    for arm, s in summary["k"][str(plan["primary_k"])].items():
        if s["correct"] != sum(scores[arm]):
            raise ValueError("Count changed")
        if arm != "graph":
            check = paired([r["room"] for r in rows], scores["graph"], scores[arm])
            if s["graph_delta"] != check:
                raise ValueError("Paired comparison mismatch")
    result = {
        "counts": dict(all_counts),
        "arms": curves,
        "replay_matched": len(rows),
        "review_outcome": "oracle gated candidate recall, no precision claim",
    }
    save(folder / "audit.json", result)
    return result


if __name__ == "__main__":
    report = audit_impact(OUT / "v5-impact")
    print("Verified", report["replay_matched"], "interventions")
    for a, d in report["arms"].items():
        print(a, "first perfect k", d["first_perfect_k"])
