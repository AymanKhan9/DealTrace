"""Post-run checks only. Never opens a question from an incomplete official run."""

import argparse
import json
import statistics
from collections import Counter

from .audit import audit_impact
from .common import OUT, ROOT, load, save, sha
from .contract import CHOICES, read, relationships
from .flan import Flan
from .metrics import compute
from .public import GENERATIVE
from .retrieval import ARMS, K


def require(value, why):
    if not value:
        raise ValueError(why)


def provenance(folder):
    run = load(folder / "run.json")["spec"]
    for path, expected in run["sha256"].items():
        require(
            sha((ROOT / path).read_bytes()) == expected,
            "Frozen benchmark dependency changed: " + path,
        )
    return run


def pairs(records, truth, qs):
    out = {}
    for a in GENERATIVE:
        if a == "graph":
            continue
        same = forced = identical = rescued = converted = lost = 0
        for result, gold in zip(records, truth, strict=True):
            for i, row in enumerate(result["rows"]):
                left = row["graph"]
                right = row[a]
                eq = left["prompt_hash"] == right["prompt_hash"]
                same += eq
                identical += left["flan"] == right["flan"]
                if eq:
                    require(left["flan"] == right["flan"], "Inconsistent prompt reuse")
                    forced += left["flan"] == gold[i][0]
                targets = set(gold[i][1])
                if (
                    targets
                    and targets <= set(left["hits"])
                    and not targets <= set(right["hits"])
                ):
                    rescued += 1
                    converted += (
                        left["flan"] == gold[i][0] and right["flan"] != gold[i][0]
                    )
                    lost += left["flan"] != gold[i][0] and right["flan"] == gold[i][0]
        out[a] = {
            "shared_prompts": same,
            "same_correct": forced,
            "same_verdict": identical,
            "pairs": len(records) * len(qs),
            "complete_only_graph": rescued,
            "reader_flips_won_on_rescues": converted,
            "reader_flips_lost_on_rescues": lost,
        }
    return out


def diagnostic(records, truth):
    """Describe reader behavior without changing any retrieved passage or prediction."""
    out = {}
    for arm in GENERATIVE:
        counts = [[0] * len(CHOICES) for _ in CHOICES]
        sizes = {name: Counter() for name in ("single", "multi", "over_budget")}
        for item, gold in zip(records, truth, strict=True):
            for row, (label, evidence) in zip(item["rows"], gold, strict=True):
                trial = row[arm]
                counts[label][trial["flan"]] += 1
                if not evidence:
                    continue
                name = "single" if len(evidence) == 1 else "multi"
                if len(evidence) > K:
                    name = "over_budget"
                part = sizes[name]
                part["pairs"] += 1
                full = set(evidence) <= set(trial["hits"])
                part["complete"] += int(full)
                part["correct_given_complete"] += int(full and label == trial["flan"])
        out[arm] = {"confusion": counts, "evidence": sizes}
    return {"order": CHOICES, "arms": out}


def verify_public(folder, split):
    official = load(folder / "summary.json")
    retrieval = load(folder / "retrieval.json")
    spec = provenance(folder)
    require(
        official["run"] == retrieval["run"] == sha(json.dumps(spec, sort_keys=True)),
        "Manifest differs from the completed experiment",
    )
    questions, docs, labels = read(split)
    if split == "dev":
        order = sorted(range(len(docs)), key=lambda i: docs[i].key)[:8]
        docs = [docs[i] for i in order]
        labels = [labels[i] for i in order]
    require(official["questions"] == len(docs) * len(questions), "Incomplete questions")
    for phase in ("answers", "retrieved"):
        require(
            {p.stem for p in (folder / phase).glob("*.json")}
            == {str(d.id) for d in docs},
            "Document manifest mismatch",
        )
    all_records = []
    retrieval_records = []
    unique_prompts = 0
    samples = []
    checks = 0
    for doc in docs:
        data = load(folder / "answers" / f"{doc.id}.json")
        before = load(folder / "retrieved" / f"{doc.id}.json")
        require(
            before.keys() == data.keys()
            and all(before[k] == data[k] for k in before if k != "rows"),
            "Reader checkpoint metadata differs from retrieval",
        )
        require(
            data["run"] == official["run"]
            and data["doc"] == doc.id
            and len(data["rows"]) == len(questions),
            "Question mismatch",
        )
        require(
            data["source"] == doc.key and data["namespace"].startswith("deskclauses"),
            "Source key mismatch",
        )
        require(
            data["graph"] == [list(x) for x in relationships(doc.spans)],
            "Unreplayable graph",
        )
        texts = doc.spans
        for j, row in enumerate(data["rows"]):
            seen = set()
            for arm in ARMS:
                hit = row[arm]
                require(
                    len(hit["hits"]) == K and len(set(hit["hits"])) == K,
                    "Wrong evidence budget",
                )
                require(
                    all(0 <= i < len(texts) for i in hit["hits"]), "Unknown passage"
                )
                for k, v in before["rows"][j][arm].items():
                    require(hit[k] == v, "Reader mutated retrieval trace")
                if arm not in GENERATIVE:
                    continue
                key = sha(
                    Flan.prompt(
                        None, questions[j], [texts[i] for i in sorted(hit["hits"])]
                    )
                )
                require(
                    hit["flan"] in (0, 1, 2)
                    and key == hit["prompt_hash"]
                    and 1 <= hit["tokens"] <= 384,
                    "Prompt audit failed",
                )
                checks += 1
                seen.add(key)
            unique_prompts += len(seen)
        all_records.append(data)
        retrieval_records.append(before)
        samples.append(len(texts))
    require(
        sum(len(r["graph"]) for r in all_records)
        == official["edges"]
        == retrieval["edges"],
        "Graph edge count does not match traces",
    )
    for key, total in official["build_ms"].items():
        require(
            total
            == retrieval["build_ms"][key]
            == sum(r["build_ms"][key] for r in all_records),
            "Index timing does not match traces",
        )
    for result, arms, reader in [
        (official, GENERATIVE, "flan"),
        (retrieval, ARMS, "pred"),
    ]:
        recalc = compute(
            all_records if reader == "flan" else retrieval_records,
            docs,
            labels,
            arms,
            reader,
        )
        for k, v in recalc.items():
            require(v == result[k], "Saved aggregate is not reproducible: " + k)
        for arm in arms:
            correct = total = match = n = 0
            for record, gold in zip(all_records, labels, strict=True):
                for row, (label, evidence) in zip(record["rows"], gold, strict=True):
                    total += 1
                    correct += row[arm][reader] == label
                    if evidence:
                        n += 1
                        match += all(e in row[arm]["hits"] for e in evidence)
            require(
                result["arms"][arm]["accuracy"] == correct / total
                and result["arms"][arm]["complete"] == match / n,
                "Independent counts differ",
            )
    trainkeys = {d.key for d in read("train")[1]}
    devkeys = {d.key for d in read("dev")[1]}
    overlap = {
        "train": sum(d.key in trainkeys for d in docs),
        "dev": sum(d.key in devkeys for d in docs) if split == "test" else None,
        "within": len(docs) - len({d.key for d in docs}),
    }
    require(
        official["overlap"] == retrieval["overlap"] == overlap,
        "Text overlap differs from the release",
    )
    seen = set()
    clean = []
    for i, d in enumerate(docs):
        if d.key not in seen and d.key not in trainkeys:
            clean.append(i)
        seen.add(d.key)
    unique = compute(
        [all_records[i] for i in clean],
        [docs[i] for i in clean],
        [labels[i] for i in clean],
        GENERATIVE,
        "flan",
    )
    by_size = Counter(len(evidence) for y in labels for _, evidence in y)
    conv = pairs(all_records, labels, questions)
    latency = {
        a: statistics.mean(
            row[a]["retrieval_ms"] for x in all_records for row in x["rows"]
        )
        for a in ARMS
    }
    detail = {
        "contracts": len(docs),
        "reader_detail": diagnostic(all_records, labels),
        "prompt_checks": checks,
        "distinct_within_questions": unique_prompts,
        "paired": conv,
        "sensitivity": unique,
        "evidence_size": dict(by_size),
        "spans": sum(samples),
        "retrieval_ms": latency,
        "over_budget": sum(n for k, n in by_size.items() if k > K),
    }
    save(folder / "audit.json", detail)
    return detail


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--split", choices=["impact", "dev", "test", "all"], default="all")
    args = p.parse_args()
    if args.split in ("impact", "all"):
        provenance(OUT / "v5-impact")
        a = audit_impact(OUT / "v5-impact")
        print("Impact, replayed", a["replay_matched"], "cases")
    if args.split == "all":
        require(
            load(OUT / "v5-nli-dev/run.json")["spec"]
            == load(OUT / "v5-nli-test/run.json")["spec"],
            "Development and test used different protocols",
        )
    for split in ("dev", "test"):
        if args.split in (split, "all"):
            audit = verify_public(OUT / ("v5-nli-" + split), split)
            print(
                split,
                "verified",
                audit["prompt_checks"],
                "ordered prompts;",
                audit["sensitivity"]["documents"],
                "unique non-training documents",
            )


if __name__ == "__main__":
    main()
