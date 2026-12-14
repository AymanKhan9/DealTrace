"""Predeclared V2 evaluation. All model selection stops before loading test data."""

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
from dealtrace.score import complete, score

from .data import identity, paragraph, query, split
from .features import ARM_NAMES, BUDGET, POOL, build, sample
from .model import reader
from .provenance import fingerprint
from .provenance import manifest as source_manifest
from .ranking import answer, queries, train


def config(groups):
    data = source_manifest()
    data.update(
        reader="LocalReader + extractive span decoder",
        candidate_policy="shared hybrid, neighbors and graph shortlist, dense top 5",
        arms=list(ARM_NAMES),
        pool=POOL,
        budget=BUDGET,
        character_limit=800 * BUDGET,
        primary="graph minus neighbors on complete evidence coverage",
        threshold="0.5 after contract-held-out calibration",
        split_hashes={
            name: [identity(doc) for doc in group]
            for name, group in zip(
                ("base", "rank", "calibration", "dev"), groups, strict=True
            )
        },
    )
    data["code"] = digest(
        data["code"] + json.dumps(data["split_hashes"], sort_keys=True)
    )
    return data


def reader_digest(model):
    h = sha256(
        json.dumps([model.cats, model.vec.get_feature_names_out().tolist()]).encode()
    )
    for matrix in (model.vec.idf_, model.weights, model.bias):
        h.update(matrix.tobytes())
    return h.hexdigest()


def official_queries(item):
    # Preserve each official id and every answer, including repeated spans.
    return sorted((q["id"].rsplit("__", 1)[1], q) for q in paragraph(item)["qas"])


def comparison(rows, arm, other):
    """Resample whole contracts and keep the same paired rows in each draw."""
    by_doc = {}
    wins = losses = 0
    for r in rows:
        if not r["gold"]:
            continue
        a, b = [complete(r["gold"], r["arms"][k]["hits"]) for k in (arm, other)]
        counts = by_doc.setdefault(r["contract"], [0, 0, 0, 0])
        counts[0] += int(a) - int(b)
        counts[1] += 1
        wins += a and not b
        losses += b and not a
        if len(r["gold"]) > 1:
            counts[2] += int(a) - int(b)
            counts[3] += 1
    if not by_doc:
        return {}
    values = np.array(list(by_doc.values()))
    draws = np.random.default_rng(19).integers(len(values), size=(2000, len(values)))
    totals = values[draws].sum(1)
    deltas = totals[:, ::2] / np.maximum(totals[:, 1::2], 1)
    return {
        "wins": wins,
        "losses": losses,
        "positive": int(values[:, 1].sum()),
        "delta": float(values[:, 0].sum() / values[:, 1].sum()),
        "interval95": np.percentile(deltas[:, 0], [2.5, 97.5]).tolist(),
        "multi_interval95": np.percentile(deltas[:, 1], [2.5, 97.5]).tolist(),
    }


def summarize(folder):
    score(folder)
    report = json.loads((folder / "summary.json").read_text())
    rows = [json.loads(s) for s in (folder / "traces.jsonl").read_text().splitlines()]
    report["paired"] = {
        other: comparison(rows, "graph", other)
        for other in ("dense", "hybrid", "neighbors", "shuffled")
        if other in report["systems"]
    }
    for arm, metrics in report["systems"].items():
        metrics["mean_chars"] = float(
            np.mean([r["arms"][arm]["characters"] for r in rows])
        )
        metrics["mean_ms"] = float(np.mean([r["arms"][arm]["ms"] for r in rows]))
    pair = report["paired"]["neighbors"]
    g, n = report["systems"]["graph"], report["systems"]["neighbors"]
    report["evidence_gate"] = bool(
        pair
        and pair["delta"] >= 0.03
        and pair["interval95"][0] > 0
        and report["paired"].get("shuffled", {}).get("interval95", [0])[0] > 0
        and g["multi"] >= n["multi"]
        and g["aupr"] >= n["aupr"]
    )
    save_json(folder / "summary.json", report)
    print("Graph vs adjacency", pair, "gate", report["evidence_gate"], flush=True)


def save_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def evaluate_one(doc, cat, q, j, rankers, thresholds, encoder, rotation):
    arms = {}
    matched = None
    for arm in ARM_NAMES[rotation:] + ARM_NAMES[:rotation]:
        tick = time.perf_counter()
        vec = encoder([query(cat, q)])[0]
        x = sample(doc, cat, q, j, vec, graph=arm)
        if matched is not None and matched != x.pool:
            raise RuntimeError("Unmatched shortlist")
        matched = x.pool
        output = answer(doc, rankers, thresholds, arm, cat, j, x)
        output["ms"] = 1000 * (time.perf_counter() - tick)
        if output["characters"] > BUDGET * 800:
            raise RuntimeError("Context overflow")
        arms[arm] = output
    return arms, [doc.ps[i].start for i in matched]


async def run(mode):
    fingerprint()
    groups = split()
    base, rank, cal, dev = groups
    small = mode == "smoke"
    folder = Path("results") / ("v2-" + mode)
    config_data = config(groups)
    config_data.update(
        split="v2-" + mode,
        contracts={"smoke": 2, "dev": 80, "test": 102}[mode],
        cached_index=mode != "test",
    )
    if Path("sources.json").is_file():
        config_data["source_archive"] = (
            sha256(Path("sources.json").read_bytes()).hexdigest() + ".tar.gz"
        )
    if mode == "test":
        config_data["prior_test_runs"] = len(
            list(Path("results/archive").glob("v2-test-*/run.json"))
        )
        freeze = Path("results/v2-dev/frozen.json")
        if (
            not freeze.exists()
            or json.loads(freeze.read_text())["code"] != config_data["code"]
        ):
            raise RuntimeError(
                "Run make v2-dev with this exact revision before testing."
            )
    path = folder / "run.json"
    if path.exists():
        old = json.loads(path.read_text())
        if old.get("finished") and old["code"] == config_data["code"]:
            if not (folder / "summary.json").exists() or "paired" not in json.loads(
                (folder / "summary.json").read_text()
            ):
                summarize(folder)
            if mode == "dev":
                save_json(folder / "frozen.json", old)
            print(
                "Already complete. Use make v2-replay for cached scoring or archive the folder for fresh timings."
            )
            return
    manifest, done = prepare(folder, config_data)
    tick = time.perf_counter()
    enc = Encoder("embed")
    rankers, thresholds = await train(base, rank, cal, enc, small)
    model = reader(base + rank)
    coefficients = {
        k: {
            "coef": v[-1].coef_[0].tolist(),
            "intercept": float(v[-1].intercept_[0]),
            "mean": v[0].mean_.tolist(),
            "scale": v[0].scale_.tolist(),
        }
        for k, v in rankers.items()
    }
    learned = {
        "thresholds": thresholds,
        "coefficients": coefficients,
        "reader_sha256": reader_digest(model),
    }
    model_hash = digest(json.dumps(learned, sort_keys=True))
    if manifest.get("model_hash", model_hash) != model_hash:
        raise RuntimeError("Learned model changed during resume")
    if mode == "test" and model_hash != json.loads(freeze.read_text())["model_hash"]:
        raise RuntimeError("Ranker differs from frozen validation model")
    manifest["model_hash"] = model_hash
    save_json(folder / "model.json", learned)
    manifest.setdefault("startup_ms", 1000 * (time.perf_counter() - tick))
    save_manifest(folder, manifest)
    docs = contracts(test=True) if mode == "test" else dev[: manifest["contracts"]]
    if len(docs) != manifest["contracts"]:
        raise RuntimeError("Unexpected contract count")
    if mode == "test":
        training = {h for group in manifest["split_hashes"].values() for h in group}
        manifest["train_text_overlap"] = sum(identity(d) in training for d in docs)
        if manifest["train_text_overlap"]:
            raise RuntimeError("Official test contains a normalized training contract")
        save_manifest(folder, manifest)
    print(mode, "ready", len(docs), "contracts", flush=True)
    with (folder / "traces.jsonl").open("a") as log:
        for di, item in enumerate(docs):
            qs = official_queries(item) if mode == "test" else queries(item)
            if len(qs) != 41:
                raise ValueError("Unexpected question count")
            previous = [done[q["id"]] for _, q in qs if q["id"] in done]
            if len(previous) == len(qs):
                continue
            text = paragraph(item)["context"]
            tick = time.perf_counter()
            doc = await build(
                text, model, enc, manifest["id"] if mode == "test" else None
            )
            index_ms, graph_ms = (
                previous[0] if previous else (doc.build_ms, doc.graph_ms)
            )
            for j, (cat, q) in enumerate(qs):
                if q["id"] in done:
                    continue
                if model.cats[j] != cat:
                    raise ValueError("Mismatched categories")
                arms, pool = evaluate_one(
                    doc,
                    cat,
                    q["question"],
                    j,
                    rankers,
                    thresholds,
                    enc,
                    (j + di) % len(ARM_NAMES),
                )
                row = {
                    "contract": item["title"],
                    "category": cat,
                    "id": q["id"],
                    "index_ms": index_ms,
                    "graph_ms": graph_ms,
                    "question": q["question"],
                    "sha256": digest(text),
                    "pool": pool,
                    "arms": arms,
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
    if config(groups)["code"] != manifest["code"]:
        raise RuntimeError("Source changed during evaluation")
    manifest["finished"] = time.time()
    save_manifest(folder, manifest)
    summarize(folder)
    if mode == "dev":
        save_json(folder / "frozen.json", manifest)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["smoke", "dev", "test"])
    p.add_argument("--replay", action="store_true")
    a = p.parse_args()
    Path("results").mkdir(exist_ok=True)
    with Path(f"results/v2-{a.mode}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if a.replay:
            summarize(Path("results") / ("v2-" + a.mode))
        else:
            asyncio.run(run(a.mode))
