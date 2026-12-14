"""Recompute V4 from completed files only. Emit aggregate diagnostics, no examples."""

import json
import runpy
from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np

from dealtrace.graph import digest
from dealtrace.v4.metrics import save
from dealtrace.v4.rank import ARMS, TOP, offsets
from dealtrace.v4.source import CACHE, FILES, groups, passages

DEV, TEST = Path("results/v4-dev"), Path("results/v4-test")
ALL = (*ARMS, "closed")


def read(file):
    return json.loads(file.read_text())


def verify():
    frozen = read(DEV / "freeze.json")
    for folder in (DEV, TEST):
        info = read(folder / "run.json")
        assert info["finished"] and all(info[k] == v for k, v in frozen.items())
    assert (TEST / "summary.json").is_file() and read(TEST / "summary.json")[
        "questions"
    ] == 989
    assert {p.name for p in (TEST / "answers").glob("*.json")} == {
        f"{i}.json" for i in range(989)
    }
    extra = read(TEST / "scoring-adapter.json")["stamp"]
    assert extra["diagnostic"] == "literal_answer_presence"
    pins = {
        **frozen["config"]["files"],
        **extra["files"],
        DEV / "ranker.joblib": frozen["model"],
    }
    for name, (filename, _, pin) in FILES.items():
        assert pin == frozen["config"]["data"][name]
        pins[CACHE / filename] = pin
    for filename, pin in pins.items():
        assert sha256(Path(filename).read_bytes()).hexdigest() == pin, filename
    return runpy.run_path(str(CACHE / "utils.py"))


def close(a, b):
    np.testing.assert_allclose(a, b, atol=1e-11, rtol=0)


def check_interval(rows, key, control, record):
    diff = np.array([row["graph"][key] - row[control][key] for row in rows])
    clusters = sorted({r["article"] for r in rows})
    lookup = {c: i for i, c in enumerate(clusters)}
    weights = np.zeros(len(lookup))
    counts = np.zeros_like(weights)
    for row, delta in zip(rows, diff, strict=True):
        i = lookup[row["article"]]
        counts[i] += 1
        weights[i] += delta
    draws = np.random.default_rng(19).choice(len(lookup), size=(2000, len(lookup)))
    ci = np.percentile(
        weights[draws].sum(axis=1) / counts[draws].sum(axis=1), [2.5, 97.5]
    )
    close(record["ci95"], ci)
    close(record["delta"], diff.mean())
    assert (record["wins"], record["losses"]) == ((diff > 0).sum(), (diff < 0).sum())


def replay(folder, scorer):
    test = folder == TEST
    split = "test" if test else "dev"
    summary = read(folder / ("summary.json" if test else "retrieval.json"))
    manifest = read(folder / "run.json")
    rows = []
    refs = {}
    builds = Counter()
    for text, batch in groups(split):
        h = digest(text)
        packet = read(folder / "retrieved" / f"{h}.json")
        for k in ("index_ms", "graph_ms"):
            builds[k] += packet[k]
        valid = set(passages(text))
        for (idx, gold), item in zip(batch, packet["items"], strict=True):
            assert idx == item["id"] and item["question"] == gold["question"]
            assert set(item["arms"]) == set(ARMS) and idx not in refs
            targets = refs[idx] = gold["targets"]
            r = {"article": h, "idx": idx, "positive": any(targets)}
            for a, branch in item["arms"].items():
                spans = [tuple(hit["span"]) for hit in branch["hits"]]
                assert len(spans) == len(set(spans)) == min(TOP, len(valid))
                assert set(spans) <= valid and all(0 < j - i <= 320 for i, j in spans)
                parts = [text[i:j] for i, j in spans]
                present = (
                    any(t and t in p for t in targets for p in parts)
                    if test
                    else any(
                        i <= lo < hi <= j for i, j in spans for lo, hi in offsets(gold)
                    )
                )
                r[a] = {
                    "coverage": int(present),
                    "retrieval_ms": branch["ms"],
                    "parts": tuple(p.strip() for p in parts),
                }
            if test:
                out = read(folder / "answers" / f"{idx}.json")
                assert set(out) == set(ALL)
                r["closed"] = {"parts": ()}
                seen = {}
                for a, res in out.items():
                    v = r[a]
                    prompt = "\n".join(v["parts"])
                    assert seen.setdefault(prompt, res) == res
                    answer = res["answer"]
                    assert answer == (
                        ""
                        if res["raw"].upper().strip(" .") == "UNKNOWN"
                        else res["raw"]
                    )
                    assert res["ms"] > 0 and res["tokens"] > 0
                    v.update(
                        prompt=prompt,
                        answer=answer,
                        ms=res["ms"] + v.get("retrieval_ms", 0),
                        tokens=res["tokens"],
                    )
                    for k in ("exact", "f1"):
                        v[k] = max(scorer["compute_" + k](s, answer) for s in targets)
                r["calls"] = len(seen)
            rows.append(r)
    pos = [r for r in rows if r["positive"]]
    neg = [r for r in rows if not r["positive"]]
    n = len({r["article"] for r in rows})
    assert n == len(list((folder / "retrieved").glob("*.json")))
    assert (len(rows), len(pos), n) == ((989, 830, 257) if test else (232, 195, 64))
    assert (len(rows), len(pos), n) == (
        summary["questions"],
        summary["answerable"],
        summary["articles"],
    )
    for k, total in builds.items():
        close(total, manifest[k])
    for a in ALL if test else ARMS:
        m = summary["systems"][a]
        assert m["api_usd"] == 0
        if a != "closed":
            close(np.mean([r[a]["retrieval_ms"] for r in rows]), m["retrieval_ms"])
            close(np.mean([r[a]["coverage"] for r in pos]), m["coverage"])
            if a != "graph":
                check_interval(pos, "coverage", a, summary["coverage_pairs"][a])
        if test:
            official = scorer["get_raw_scores"](
                {r["idx"]: r[a]["answer"] for r in rows}, refs
            )
            assert official["total"] == len(rows)
            for k in ("exact", "f1"):
                close(official[k] / 100, m[k])
                if a not in ("graph", "closed"):
                    check_interval(rows, k, a, summary[k + "_pairs"][a])
            for ss, k in ((pos, "answerable_em"), (neg, "unanswerable_em")):
                close(np.mean([r[a]["exact"] for r in ss]), m[k])
            times = [r[a]["ms"] for r in rows]
            close(
                [
                    np.mean(times),
                    np.percentile(times, 95),
                    np.mean([r[a]["tokens"] for r in rows]),
                ],
                [m["mean_ms"], m["p95_ms"], m["tokens"]],
            )
    return rows


def compare(rows, a):
    def delta(group):
        values = [r["graph"]["exact"] - r[a]["exact"] for r in group]
        return {"n": len(values), "wins": values.count(1), "losses": values.count(-1)}

    buckets = {"identical": [], "reordered": [], "different": []}
    for r in rows:
        x, y = r["graph"], r[a]
        k = (
            "identical"
            if x["prompt"] == y["prompt"]
            else "reordered"
            if sorted(x["parts"]) == sorted(y["parts"])
            else "different"
        )
        buckets[k].append(r)
    tab = {k: delta(v) for k, v in buckets.items()}
    for k, cond in [
        ("answerable", lambda x, y: True),
        ("both", lambda x, y: x and y),
        ("neither", lambda x, y: not x and not y),
        ("graph_only", lambda x, y: x and not y),
        ("other_only", lambda x, y: y and not x),
    ]:
        tab[k] = delta(
            [
                r
                for r in rows
                if r["positive"] and cond(r["graph"]["coverage"], r[a]["coverage"])
            ]
        )
    tab["empty_reference"] = delta([r for r in rows if not r["positive"]])
    return tab


def main():
    scorer = verify()
    replay(DEV, scorer)
    rows = replay(TEST, scorer)
    output = {
        "unique_prompts": sum(r["calls"] for r in rows),
        "conversion": {},
        "paired": {},
    }
    for a in ARMS:
        by = {}
        for k, flag in [("present", 1), ("absent", 0)]:
            items = [r[a] for r in rows if r["positive"] and r[a]["coverage"] == flag]
            exact = sum(v["exact"] for v in items)
            blank = sum(not v["answer"] and not v["exact"] for v in items)
            by[k] = {
                "total": len(items),
                "exact": exact,
                "empty_miss": blank,
                "other_miss": len(items) - blank - exact,
            }
        output["conversion"][a] = by
        if a != "graph":
            output["paired"][a] = compare(rows, a)
    save(Path("results/v4-audit.json"), output)
    print(
        "Verified both splits, all 989 answers, official scores, paired intervals, timings and API costs."
    )


if __name__ == "__main__":
    main()
