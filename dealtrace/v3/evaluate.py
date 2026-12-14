"""Follow-up after V2 aggregates. V3 reserves the last 60 training-dev contracts."""

import argparse
import asyncio
import fcntl
import json
import time
from hashlib import sha256
from pathlib import Path

import numpy as np

from dealtrace.corpus import contracts
from dealtrace.evaluate import prepare, save_manifest
from dealtrace.graph import digest
from dealtrace.language import Encoder
from dealtrace.score import metrics, score
from dealtrace.v2.data import identity, paragraph, query, split
from dealtrace.v2.evaluate import (
    comparison,
    config,
    official_queries,
    reader_digest,
    save_json,
)
from dealtrace.v2.features import build
from dealtrace.v2.model import reader
from dealtrace.v2.ranking import queries
from dealtrace.v2.spans import META

from .bundles import ARMS, JOINT, PairIndex, context, decode, selection, vocabulary
from .candidates import sample
from .training import models

DEV = Path("results/v3-dev")


def manifest(groups, mode):
    info = config(groups)
    paths = [*Path("dealtrace/v3").glob("*.py"), Path("scripts/v3-job.sh")]
    for p in paths:
        info["files"][str(p)] = sha256(p.read_bytes()).hexdigest()
    hashes = info["split_hashes"]
    hashes["pilot"], hashes["dev"] = hashes["dev"][:20], hashes["dev"][20:]
    info.update(
        split="v3-" + mode,
        contracts={"smoke": 2, "dev": 60, "test": 102}[mode],
        arms=list(ARMS),
        cached_index=mode != "test",
        follow_up_after="V2 official aggregate results",
        test_policy="One follow-up after validation and scorer parity, regardless of validation gain.",
        candidate_policy="Shared 24 including neighboring passages. Dense selects direct top 5.",
        threshold="V2 hybrid for all learned arms; V2 dense threshold for dense.",
        code=digest(json.dumps([info["code"], info["files"], hashes], sort_keys=True)),
    )
    if Path("sources.json").exists():
        info["source_archive"] = (
            sha256(Path("sources.json").read_bytes()).hexdigest() + ".tar.gz"
        )
    return info


def parameters(reader, anchor, thresholds, joint):
    return {
        "reader_digest": reader_digest(reader),
        "thresholds": thresholds,
        "anchor": {
            "mean": anchor[0].mean_.tolist(),
            "scale": anchor[0].scale_.tolist(),
            "weight": anchor[-1].coef_.tolist(),
            "intercept": anchor[-1].intercept_.tolist(),
        },
        "joint": {
            k: {"weight": v["weight"].tolist(), "bias": v["bias"]}
            for k, v in joint.items()
        },
    }


def evaluate_one(
    doc, bits, index, cat, question, j, enc, anchor, thresholds, joint, rotation
):
    outputs = {}
    pool = None
    for arm in ARMS[rotation:] + ARMS[:rotation]:
        tick = time.perf_counter()
        x = sample(doc, cat, question, j, enc([query(cat, question)])[0])
        if pool is not None and pool != x.pool:
            raise ValueError("Mismatched pool")
        pool = x.pool
        logits = anchor.decision_function(x.common)
        ctx = (
            context(doc.ps, doc.dense, bits, index, pool, arm) if arm in JOINT else None
        )
        chosen = selection(arm, x, ctx, logits, joint.get(arm))
        threshold = thresholds["dense" if arm == "dense" else "hybrid"][cat]
        result = decode(doc, cat, j, arm, x, chosen, logits, threshold)
        result["ms"] = 1000 * (time.perf_counter() - tick)
        outputs[arm] = result
    return outputs, [doc.ps[i].start for i in pool]


def report(folder):
    score(folder)
    summary = json.loads((folder / "summary.json").read_text())
    with (folder / "traces.jsonl").open() as f:
        rows = list(map(json.loads, f))
    paired = {
        other: comparison(rows, "graph", other) for other in ARMS if other != "graph"
    }
    summary["paired"] = paired
    nonmeta = [r for r in rows if r["category"] not in META]
    summary["excluding_metadata"] = {arm: metrics(nonmeta, arm) for arm in ARMS}
    systems = summary["systems"]
    for arm, m in systems.items():
        for source, key in [("characters", "mean_chars"), ("ms", "mean_ms")]:
            m[key] = float(np.mean([r["arms"][arm][source] for r in rows]))
    graph, prox = systems["graph"], systems["neighbors"]
    summary["evidence_gate"] = bool(
        all(
            paired[k]["interval95"][0] > 0
            for k in ("bundle", "neighbors", "shuffled", "hybrid", "dense")
        )
        and paired["neighbors"]["delta"] >= 0.03
        and paired["bundle"]["delta"] >= 0.03
        and paired["hybrid"]["delta"] >= 0.03
        and paired["dense"]["delta"] >= 0.05
        and graph["multi"] >= prox["multi"]
        and graph["aupr"] >= prox["aupr"]
    )
    save_json(folder / "summary.json", summary)
    print(
        "Graph vs hybrid",
        paired["hybrid"],
        "gate",
        summary["evidence_gate"],
        flush=True,
    )


def check_frozen(info, frozen):
    for field in ("code", "model_hash"):
        if (
            not frozen.get("finished")
            or not info.get(field)
            or info[field] != frozen.get(field)
        ):
            raise RuntimeError("Test requires matching frozen validation " + field)


async def run(mode):
    groups = split()
    base, rank, cal, dev = groups
    info = manifest(groups, mode)
    folder = Path("results") / info["split"]
    path = folder / "run.json"
    if path.exists():
        previous = json.loads(path.read_text())
        if previous["code"] != info["code"] and mode == "test":
            raise RuntimeError("Preserving existing V3 test experiment")
        if previous["code"] == info["code"] and previous.get("finished"):
            summary = folder / "summary.json"
            if not summary.exists() or "paired" not in json.loads(summary.read_text()):
                report(folder)
            if mode == "dev":
                save_json(folder / "frozen.json", previous)
            return
    if mode == "test":
        frozen = json.loads((DEV / "frozen.json").read_text())
        if frozen["code"] != info["code"]:
            raise RuntimeError("Changed validation source")
    info, done = prepare(folder, info)
    tick = time.perf_counter()
    enc = Encoder("embed")
    anchor, thresholds, joint, ceilings = await models(base, rank, cal, enc)
    model = reader(base + rank)
    params = parameters(model, anchor, thresholds, joint)
    signature = digest(json.dumps(params, sort_keys=True))
    if info.setdefault("model_hash", signature) != signature:
        raise RuntimeError("Model drift")
    info.setdefault("startup_ms", 1000 * (time.perf_counter() - tick))
    info["training_diagnostics"] = ceilings
    save_json(folder / "model.json", params)
    if mode == "test":
        check_frozen(info, frozen)
        docs = contracts(test=True)
        seen = {h for group in info["split_hashes"].values() for h in group}
        if any(identity(d) in seen for d in docs):
            raise RuntimeError("Training overlap")
    else:
        docs = dev[20:] if mode == "dev" else dev[:2]
    if len(docs) != info["contracts"]:
        raise RuntimeError("Unexpected sample size")
    save_manifest(folder, info)
    with (folder / "traces.jsonl").open("a") as log:
        for di, item in enumerate(docs):
            qs = official_queries(item) if mode == "test" else queries(item)
            if [cat for cat, _ in qs] != model.cats:
                raise ValueError("Category mismatch")
            prior = [done[q["id"]] for _, q in qs if q["id"] in done]
            if len(prior) == len(qs):
                continue
            text = paragraph(item)["context"]
            tick = time.perf_counter()
            doc = await build(text, model, enc, info["id"] if mode == "test" else None)
            start = time.perf_counter()
            bits = vocabulary(doc.ps)
            mid = time.perf_counter()
            index = PairIndex(doc.graph)
            end = time.perf_counter()
            index_ms, graph_ms = (
                prior[0]
                if prior
                else (
                    doc.build_ms + 1000 * (mid - start),
                    doc.graph_ms + 1000 * (end - mid),
                )
            )
            for j, (cat, q) in enumerate(qs):
                if q["id"] in done:
                    continue
                outputs, pool = evaluate_one(
                    doc,
                    bits,
                    index,
                    cat,
                    q["question"],
                    j,
                    enc,
                    anchor,
                    thresholds,
                    joint,
                    (j + di) % len(ARMS),
                )
                row = {
                    "contract": item["title"],
                    "category": cat,
                    "id": q["id"],
                    "question": q["question"],
                    "sha256": digest(text),
                    "index_ms": index_ms,
                    "graph_ms": graph_ms,
                    "pool": pool,
                    "arms": outputs,
                    "gold": q["answers"],
                }
                print(json.dumps(row), file=log, flush=True)
            print(
                mode,
                di + 1,
                len(docs),
                round(time.perf_counter() - tick, 2),
                flush=True,
            )
    if manifest(groups, mode)["code"] != info["code"]:
        raise RuntimeError("Source changed")
    info["finished"] = time.time()
    save_manifest(folder, info)
    report(folder)
    if mode == "dev":
        save_json(folder / "frozen.json", info)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("smoke", "dev", "test"))
    p.add_argument("--replay", action="store_true")
    args = p.parse_args()
    Path("results").mkdir(exist_ok=True)
    with Path("results/v3.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.replay:
            report(Path("results") / ("v3-" + args.mode))
        else:
            asyncio.run(run(args.mode))
