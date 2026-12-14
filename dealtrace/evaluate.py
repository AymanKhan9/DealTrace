"""Contract-scoped benchmark. Never index annotations or add test-set examples."""

import argparse
import asyncio
import fcntl
import json
import platform
import subprocess
import time
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from inspect_cuad import SHA

from .corpus import contracts
from .graph import connect, digest, ingest
from .language import MODELS, Encoder
from .reader import Reader, grouped
from .retrieve import ARMS, BUDGET, Index
from .score import score

ROOT = Path(__file__).resolve().parents[1]


def manifest_for(split, n):
    paths = [
        Path("uv.lock"),
        Path("inspect_cuad.py"),
        Path("scripts/db.sh"),
        Path("pyproject.toml"),
    ]
    paths.extend(
        Path("dealtrace") / (name + ".py")
        for name in [
            "evaluate",
            "score",
            "graph",
            "corpus",
            "retrieve",
            "language",
            "reader",
            "official",
        ]
    )
    hashes = {str(p): sha256(p.read_bytes()).hexdigest() for p in paths}
    rev = subprocess.run(
        ["git", "rev-parse", "HEAD"], text=True, capture_output=True, check=False
    ).stdout.strip()
    return {
        "split": split,
        "contracts": n,
        "code": digest(json.dumps(hashes, sort_keys=True)),
        "files": hashes,
        "data_sha256": SHA,
        "base_revision": rev,
        "arms": list(ARMS),
        "models": MODELS,
        "budget": BUDGET,
        "threshold": 0.5,
        "versions": {
            k: version(k) for k in ["selfgraph", "onnxruntime", "numpy", "scikit-learn"]
        },
        "platform": platform.platform(),
        "python": platform.python_version(),
        "id": uuid4().hex[:12],
        "started": time.time(),
    }


def save_manifest(folder, manifest):
    path = folder / "run.json"
    temp = folder / "new.json"
    temp.write_text(json.dumps(manifest, indent=2))
    temp.replace(path)


def prepare(folder, manifest):
    path = folder / "run.json"
    if path.exists():
        old = json.loads(path.read_text())
        if not old.get("finished"):
            for k in ["contracts", "code", "versions", "data_sha256"]:
                if old[k] != manifest[k]:
                    raise RuntimeError(
                        "An incomplete run has a different configuration. Move it aside to restart."
                    )
            manifest = old
            manifest.setdefault("resumed", []).append(time.time())
        else:
            history = folder.parent / "archive"
            history.mkdir(exist_ok=True)
            folder.rename(
                history / (folder.name + "-" + old.get("id", str(old["started"])))
            )
    folder.mkdir(exist_ok=True)
    save_manifest(folder, manifest)
    done = {}
    log = folder / "traces.jsonl"
    if log.exists():
        with log.open("rb+") as f:
            for line in iter(f.readline, b""):
                if not line.endswith(b"\n"):
                    f.truncate(f.tell() - len(line))
                    break
                row = json.loads(line)
                done[row["id"]] = (row["index_ms"], row["graph_ms"])
    return manifest, done


async def run(split, limit):
    test = split == "test"
    train = contracts()
    docs = contracts(True) if test else train[:limit]
    folder = ROOT / "results" / split
    manifest, done = prepare(folder, manifest_for(split, len(docs)))
    start = time.perf_counter()
    embed, cross = Encoder("embed"), Encoder("rerank")
    reader = Reader(train[10:])
    manifest.setdefault("startup_ms", 1000 * (time.perf_counter() - start))
    save_manifest(folder, manifest)
    print("Reader ready", round(time.perf_counter() - start, 2), flush=True)
    with (folder / "traces.jsonl").open("a") as log:
        for di, d in enumerate(docs):
            para = d["paragraphs"][0]
            questions = grouped(para)
            previous = [done[q["id"]] for q in questions.values() if q["id"] in done]
            if len(previous) == len(questions):
                continue
            text = para["context"]
            ns = "eval" + manifest["id"] + digest(text)[:20]
            t = time.perf_counter()
            index = Index(text, embed, reader, cross)
            built = time.perf_counter()
            async with connect(ns) as g:
                await ingest(g, text)
                indexed = time.perf_counter()
                index_ms, graph_ms = (
                    previous[0]
                    if previous
                    else ((built - t) * 1000, (indexed - built) * 1000)
                )
                for qi, (cat, q) in enumerate(questions.items()):
                    if q["id"] in done:
                        continue
                    row = {
                        "contract": d["title"],
                        "category": cat,
                        "id": q["id"],
                        "index_ms": index_ms,
                        "graph_ms": graph_ms,
                        "arms": {},
                        "question": q["question"],
                        "sha256": digest(text),
                    }
                    k = qi % len(ARMS)
                    for arm in ARMS[k:] + ARMS[:k]:
                        tick = time.perf_counter()
                        out, count = await index.answer(arm, cat, q["question"], g, ns)
                        row["arms"][arm] = {
                            "ms": 1000 * (time.perf_counter() - tick),
                            "hits": out,
                            "candidates": count,
                        }
                    row["gold"] = q["answers"]
                    print(json.dumps(row), file=log, flush=True)
            print(
                di + 1,
                len(docs),
                round(time.perf_counter() - t, 2),
                d["title"][:35],
                flush=True,
            )
    manifest["finished"] = time.time()
    save_manifest(folder, manifest)
    score(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=10)
    args = parser.parse_args()
    if Path.cwd() != ROOT:
        parser.error("Run from the repository root")
    split = "test" if args.test else ("dev" if args.limit == 10 else "smoke")
    Path("results").mkdir(exist_ok=True)
    with Path(f"results/{split}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        asyncio.run(run(split, args.limit))
