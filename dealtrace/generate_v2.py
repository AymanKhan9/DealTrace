"""Paired same-LLM replay over V2 passages with label-blind sampling."""

import argparse
import fcntl
import json
from collections import defaultdict
from hashlib import file_digest
from pathlib import Path

import numpy as np

from .corpus import contracts
from .generate import MODEL, PROMPT, decide, server
from .graph import digest
from .score import metrics
from .v2.evaluate import save_json

ARMS = ("dense", "hybrid", "neighbors", "graph")


def sample_ids(rows, count):
    by_category = defaultdict(list)
    for r in rows:
        by_category[r["category"]].append(r["id"])
    selected = []
    for cat, ids in sorted(by_category.items()):
        if count > len(ids):
            raise ValueError(f"Not enough examples for {cat}")
        selected.extend(
            sorted(ids, key=lambda k: digest("dealtrace-v2-llm:" + k))[: count or None]
        )
    if len(set(selected)) != len(selected):
        raise ValueError("Duplicate ids")
    return selected


def generate(client, text, question, run):
    context = run["passages"]
    if not 0 < len(context) <= 5 or sum(h["end"] - h["start"] for h in context) > 4000:
        raise ValueError("Invalid context")
    answer = decide(client, question, text, {"hits": context, "ms": run["ms"]})
    flags = {h["start"]: h["probability"] for h in answer["hits"]}
    answer["hits"] = [{**h, "probability": flags[h["start"]]} for h in run["hits"]]
    answer["hits"].sort(key=lambda h: h["probability"])
    return answer


def recover(path, ids):
    rows = []
    if path.exists():
        with path.open("rb+") as f:
            for line in iter(f.readline, b""):
                if not line.endswith(b"\n"):
                    f.truncate(f.tell() - len(line))
                    break
                item = json.loads(line)
                if item["id"] != ids[len(rows)]:
                    raise ValueError("Invalid replay order")
                rows.append(item)
    return rows


def replay(split, count, limit):
    folder = Path("results") / ("v2-" + split)
    source = json.loads((folder / "run.json").read_text())
    if not source.get("finished"):
        raise ValueError("Complete the retrieval run before replay")
    log = folder / "traces.jsonl"
    with log.open("rb") as f:
        checksum = file_digest(f, "sha256").hexdigest()
    with log.open() as f:
        entries = {r["id"]: r for r in map(json.loads, f)}
    if len(entries) != source["contracts"] * 41:
        raise ValueError("Incomplete source")
    ids = sample_ids(entries.values(), count)[:limit]
    stamp = digest(
        checksum
        + json.dumps(source)
        + Path(__file__).read_text()
        + Path("dealtrace/generate.py").read_text()
        + Path("scripts/llm.sh").read_text()
        + json.dumps(ids)
    )
    out = Path(
        str(folder) + f"-llm-{count or 'all'}" + (f"-first{limit}" if limit else "")
    )
    out.mkdir(exist_ok=True)
    path = out / (stamp + ".jsonl")
    meta = {
        "source_id": source["id"],
        "trace_sha256": checksum,
        "stamp": stamp,
        "model": MODEL,
        "prompt": PROMPT,
        "requested": len(ids),
        "per_category": count,
        "ids": ids,
        "trace": path.name,
        "arms": ARMS,
    }
    with (out / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = recover(path, ids)
        save_json(out / "run.json", meta)
        if len(rows) < len(ids):
            texts = {
                d["title"]: d["paragraphs"][0]["context"]
                for d in contracts(split == "test")
            }
            with server() as client, path.open("a") as stream:
                for i in range(len(rows), len(ids)):
                    row = entries[ids[i]]
                    text = texts[row["contract"]]
                    if digest(text) != row["sha256"]:
                        raise ValueError("Source text changed")
                    n = i % len(ARMS)
                    arms = {
                        k: generate(client, text, row["question"], row["arms"][k])
                        for k in ARMS[n:] + ARMS[:n]
                    }
                    result = {**row, "arms": arms}
                    print(json.dumps(result), file=stream, flush=True)
                    rows.append(result)
                    print(i + 1, len(ids), row["category"], flush=True)
        report = {**meta, "questions": len(rows), "systems": {}}
        for arm in ARMS:
            m = metrics(rows, arm)
            for k in ("generation_ms", "ms"):
                m["mean_" + k] = float(np.mean([row["arms"][arm][k] for row in rows]))
            for k in ("prompt_tokens", "completion_tokens"):
                m["mean_" + k] = float(
                    np.mean([row["arms"][arm]["usage"][k] for row in rows])
                )
            report["systems"][arm] = m
        save_json(out / "summary.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("smoke", "dev", "test"), required=True)
    parser.add_argument("--per-category", type=int, default=2)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.per_category < 0 or (args.limit is not None and args.limit <= 0):
        parser.error("Invalid sample size")
    replay(args.split, args.per_category, args.limit)
