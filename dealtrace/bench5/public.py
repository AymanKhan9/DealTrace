"""Frozen official-split transfer study. Only aggregate completed checkpoints."""

import argparse
import asyncio
import resource
import secrets
import time
from pathlib import Path

from .common import OUT, ROOT, elapsed, freeze, load, save, sha
from .contract import DATA, read
from .flan import FILES, REV, Flan
from .metrics import compute
from .prep import trained
from .retrieval import ARMS, K, Retrieval

GENERATIVE = ("dense", "hybrid", "reranked", "trained", "nearby", "shuffled", "graph")
PLAN = {
    "dataset": "ContractNLI",
    "zip": DATA,
    "unit": "official sentence or list item",
    "k": K,
    "reader": "FLAN-T5-small quantized, raw argmax unknown / yes / no; no test calibration",
    "model": REV,
    "artifacts": FILES,
    "llm_arms": GENERATIVE,
    "arms": ARMS,
    "split": "all official test contracts after dev verification, no subsampling",
    "primary": "complete annotated evidence @3, answerable only, graph minus trained proximity; full same-LLM 3-way accuracy reported separately",
    "decision": "At least +3 percentage points with 95% paired document-bootstrap lower endpoint above 0 for each claimed decisive comparison. Claim graph structure only if over trained hybrid, proximity and shuffled. Report every arm and failure.",
    "ablation": "fixed hybrid RRF/CE prior on trained, proximity, graph, shuffled. Text, trained, proximity, graph, shuffled have identical contract-held-out training evidence scores.",
    "secondary": "linear reader trained on out-of-fold top 3 by text. Report separately.",
    "inference": "order selected spans by original position for all generative inputs. Identical prompts within a question share one timed decision.",
    "dev": "first 8 validation documents by SHA-256 for pipeline verification only, no hyperparameter search",
}
FILES_USED = [
    ROOT / "dealtrace/graph.py",
    ROOT / "dealtrace/corpus.py",
    *(
        Path(__file__).resolve().with_name(k + ".py")
        for k in ("contract", "flan", "learn", "metrics", "prep", "retrieval", "public")
    ),
]


def fingerprint(folder, model):
    return freeze(
        folder / "run.json",
        {**PLAN, "llm_arms": list(GENERATIVE), "arms": list(ARMS), "fitted": model},
        FILES_USED,
    )


def splits(split):
    q, docs, y = read(split)
    q0, train, _ = read("train")
    if q != q0:
        raise ValueError("Hypothesis order changed")
    if split == "dev":
        ix = sorted(range(len(docs)), key=lambda i: docs[i].key)[:8]
        docs = [docs[i] for i in ix]
        y = [y[i] for i in ix]
    elif split == "test":
        if len(docs) != 123 or len(q) != 17:
            raise ValueError("Unexpected test release")
    tr = {d.key for d in train}
    dev = {d.key for d in read("dev")[1]}
    overlap = {
        "train": sum(d.key in tr for d in docs),
        "dev": sum(d.key in dev for d in docs) if split == "test" else None,
        "within": len(docs) - len({d.key for d in docs}),
    }
    return q, docs, y, overlap


def aggregate(folder, docs, truth, overlap, run, stage):
    llm = stage == "answers"
    rows = [load(folder / stage / f"{d.id}.json") for d in docs]
    if any(x["run"] != run or x["namespace"] == "local-dev" for x in rows):
        raise ValueError("Wrong graph or run")
    if llm and any(
        "flan" not in row[a] for x in rows for row in x["rows"] for a in GENERATIVE
    ):
        raise ValueError("Incomplete generation")
    results = compute(
        rows, docs, truth, GENERATIVE if llm else ARMS, "flan" if llm else "pred"
    )
    if results["questions"] != len(docs) * 17:
        raise ValueError("Incomplete scoring")
    results.update(
        {
            "run": run,
            "overlap": overlap,
            "reader": "FLAN-T5-small" if llm else "supervised linear",
            "build_ms": {
                k: sum(r["build_ms"][k] for r in rows) for k in rows[0]["build_ms"]
            },
            "edges": sum(len(x["graph"]) for x in rows),
            "peak_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }
    )
    path = folder / ("summary.json" if llm else "retrieval.json")
    if path.exists():
        old = load(path)
        for k in ("arms", "comparisons", "run", "questions", "overlap"):
            if results[k] != old[k]:
                raise ValueError("Recomputed score differs from saved score")
    else:
        save(path, results)
    print("Verified", stage, results["questions"], flush=True)


def generate(record, doc, q, reader):
    spans = doc.spans
    for j, row in enumerate(record["rows"]):
        cache = {}
        for arm in GENERATIVE:
            trial = row[arm]
            texts = [spans[i] for i in sorted(trial["hits"])]
            key = sha(reader.prompt(q[j], texts))
            if key not in cache:
                start = time.perf_counter()
                logits, tokens = reader.logits(q[j], texts)
                cache[key] = {
                    "flan": int(logits.argmax()),
                    "tokens": tokens,
                    "flan_ms": elapsed(start),
                    "prompt_hash": key,
                }
            trial.update(cache[key])
    return record


async def main(split, mode):
    folder = OUT / ("v5-nli-" + split)
    fit, model = trained()
    dev = OUT / "v5-nli-dev"
    if split == "test" and not (dev / "summary.json").exists():
        raise ValueError("Validate before opening the test set")
    run = fingerprint(folder, model)
    if split == "test" and load(dev / "summary.json")["run"] != run:
        raise ValueError("Validation fingerprint mismatch")
    if not (folder / "instance.json").exists():
        save(folder / "instance.json", {"id": secrets.token_hex(8)})
    instance = load(folder / "instance.json")["id"]
    q, docs, truth, overlap = splits(split)
    if len(set(d.id for d in docs)) != len(docs):
        raise ValueError("Nonunique document IDs")
    print(split, "contracts", len(docs), "overlap", overlap, flush=True)
    stages = ["retrieved", "answers"] if mode in ("all", "verify") else [mode]
    for stage in stages:
        engine = None
        for ix, d in enumerate(docs, 1):
            path = folder / stage / f"{d.id}.json"
            if path.exists():
                continue
            if mode == "verify":
                raise ValueError("Missing checkpoint")
            if stage == "retrieved":
                if engine is None:
                    engine = Retrieval(fit, q)
                result = await engine.infer(d, instance, live=True)
                result["run"] = run
            else:
                if engine is None:
                    engine = Flan()
                result = generate(load(folder / "retrieved" / path.name), d, q, engine)
            save(path, result)
            print(split, stage, ix, "/", len(docs), time.strftime("%T"), flush=True)
        del engine
        if fingerprint(folder, model) != run:
            raise ValueError("Inputs changed during run")
        aggregate(folder, docs, truth, overlap, run, stage)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("split", choices=["dev", "test"])
    p.add_argument(
        "--mode", choices=["all", "verify", "retrieved", "answers"], default="all"
    )
    args = p.parse_args()
    asyncio.run(main(args.split, args.mode))
