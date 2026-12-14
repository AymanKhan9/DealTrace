"""Frozen retrieval and generation phases with atomic, per-article checkpoints."""

import argparse
import asyncio
import hashlib
import json
import platform
import time
from importlib.metadata import version
from pathlib import Path

import joblib

from dealtrace.generate import MODEL, server
from dealtrace.graph import digest

from .encode import Encoders
from .metrics import save, score
from .rank import ARMS, TOP, Article, train
from .source import FILES, groups
from .timeline import extract, load_graph, projection

PROMPT = """Answer the question for the specified time. Use only the provided excerpts if present. Return the shortest verbatim answer, usually a single name or title, without explanation. If the answer is unknown, return UNKNOWN."""
ROOT = Path("results")


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def config():
    files = sorted(Path("dealtrace/v4").glob("*.py")) + [
        Path(p)
        for p in (
            "dealtrace/language.py",
            "dealtrace/graph.py",
            "dealtrace/corpus.py",
            "dealtrace/generate.py",
            "scripts/llm.sh",
            "scripts/v2-db.sh",
            "scripts/v4-job.sh",
            "uv.lock",
            "pyproject.toml",
        )
    ]
    return {
        "files": {str(p): hash_file(p) for p in files},
        "data": {k: v[-1] for k, v in FILES.items()},
        "python": platform.python_version(),
        "packages": {
            p: version(p)
            for p in ("numpy", "scikit-learn", "selfgraph", "onnxruntime", "rank_bm25")
        },
        "arms": list(ARMS),
        "limit": TOP,
        "excluded_fit_text_hashes": sorted(OVERLAP),
        "test_policy": "All human hard test questions after dev, irrespective of validation margin. Graph needs +3pp exact match and a positive lower 95% paired bound against every retrieval arm.",
        "max_chars_per_hit": 320,
        "model": MODEL,
        "prompt": PROMPT,
    }


def prepare(split):
    cfg = config()
    folder = ROOT / f"v4-{split}"
    freeze = ROOT / "v4-dev/freeze.json"
    if split == "test" and (
        not freeze.exists() or json.loads(freeze.read_text())["config"] != cfg
    ):
        raise ValueError("Matching validation freeze required")
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "run.json"
    if not manifest.exists():
        if list(folder.iterdir()):
            raise ValueError("Existing run has no manifest")
        snapshot = Path("sources.json")
        save(
            manifest,
            {
                "config": cfg,
                "split": split,
                "started": time.time(),
                "archive": Path.cwd().name + ".tar.gz" if snapshot.exists() else None,
            },
        )
    info = json.loads(manifest.read_text())
    if info["config"] != cfg:
        raise ValueError("Frozen sources changed. Keep the prior run intact.")
    return folder, info


# Computed solely from normalized article text in both releases. Preserve every test row.
OVERLAP = {
    "f4af591f9afa971717b5d54f1aa40c808e1d3527be65c069ec1713863d5f6601",
    "d3dce09567686da7ff1241be0ec536f491d871018541621b75c0bd576a20f443",
}


def article_key(text):
    return digest(" ".join(text.lower().split()))


def fit_groups():
    for text, rows in groups("fit"):
        if article_key(text) not in OVERLAP:
            yield text, rows


def fitting(enc):
    for i, (text, rows) in enumerate(fit_groups()):
        features = enc.run(text, [r["question"] for _, r in rows])
        yield Article(text, projection(extract(text)[1])), rows, features
        if i % 25 == 0:
            print("training", i + 1, flush=True)


def fit():
    folder, info = prepare("dev")
    modelpath = folder / "ranker.joblib"
    if not modelpath.exists():
        model = train(fitting(Encoders()))
        tmp = modelpath.with_suffix(".part")
        joblib.dump(model, tmp)
        tmp.replace(modelpath)
    if info.setdefault("model", hash_file(modelpath)) != hash_file(modelpath):
        raise ValueError("Ranker changed")
    save(folder / "run.json", info)


async def retrieve(split):
    folder, info = prepare(split)
    if info.get("finished"):
        return
    enc = Encoders()
    modelpath = ROOT / "v4-dev/ranker.joblib"
    model_hash = hash_file(modelpath)
    if (
        split == "test"
        and model_hash != json.loads((ROOT / "v4-dev/freeze.json").read_text())["model"]
    ):
        raise ValueError("Ranker mismatch")
    if info.setdefault("model", model_hash) != model_hash:
        raise ValueError("Changed model")
    save(folder / "run.json", info)
    model = joblib.load(modelpath)
    train_docs = {article_key(t) for t, _ in fit_groups()}
    if split == "test":
        train_docs.update(article_key(t) for t, _ in groups("dev"))
    destination = folder / "retrieved"
    destination.mkdir(exist_ok=True)
    n = 0
    graph_ms = index_ms = 0
    for i, (text, batch) in enumerate(groups(split)):
        identity = digest(text)
        if article_key(text) in train_docs:
            raise ValueError("Article leaked across train and evaluation")
        path = destination / (identity + ".json")
        if not path.exists():
            encoded = enc.run(text, [r["question"] for _, r in batch])
            start = time.perf_counter()
            namespace = "dt4" + digest(str(info["started"]) + identity)[:28]
            links = await load_graph(text, namespace)
            elapsed = (time.perf_counter() - start) * 1000
            start = time.perf_counter()
            article = Article(text, links)
            cost = (time.perf_counter() - start) * 1000
            items = []
            for j, (idx, row) in enumerate(batch):
                q = row["question"]
                arms = article.retrieve(
                    q,
                    encoded["dense"][j],
                    encoded["cross"][j],
                    encoded["times"][j],
                    model,
                )
                items.append({"id": idx, "question": q, "arms": arms})
            save(
                path,
                {
                    "items": items,
                    "namespace": namespace,
                    "edges": len(links),
                    "graph_ms": elapsed,
                    "index_ms": float(encoded["index_ms"]) + cost,
                },
            )
        data = json.loads(path.read_text())
        n += len(data["items"])
        graph_ms += data["graph_ms"]
        index_ms += data["index_ms"]
        save(folder / "progress.json", {"questions": n, "articles": i + 1})
        print("retrieved", i + 1, n, flush=True)
    if config() != info["config"]:
        raise ValueError("Sources changed")
    score(folder, split)
    info.update(finished=time.time(), questions=n, graph_ms=graph_ms, index_ms=index_ms)
    if split == "dev":
        save(folder / "freeze.json", {"config": info["config"], "model": model_hash})
    save(folder / "run.json", info)


def ask(client, q, context):
    payload = {
        "model": MODEL,
        "temperature": 0,
        "seed": 19,
        "cache_prompt": False,
        "max_tokens": 32,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": f"Excerpts\n{context}\nQuestion\n{q}\nAnswer"},
        ],
    }
    start = time.perf_counter()
    reply = client.post("/v1/chat/completions", json=payload)
    reply.raise_for_status()
    elapsed = (time.perf_counter() - start) * 1000
    result = reply.json()
    raw = result["choices"][0]["message"]["content"].strip()
    return {
        "answer": "" if raw.upper().strip(" .") == "UNKNOWN" else raw,
        "raw": raw,
        "ms": elapsed,
        "tokens": result["usage"]["total_tokens"],
    }


def generate():
    folder, info = prepare("test")
    if not info.get("finished"):
        raise ValueError("Finish retrieval first")
    if (folder / "summary.json").exists():
        return
    dest = folder / "answers"
    dest.mkdir(exist_ok=True)
    with server() as client:
        n = 0
        for text, batch in groups("test"):
            data = json.loads(
                (folder / "retrieved" / (digest(text) + ".json")).read_text()
            )
            for row in data["items"]:
                n += 1
                path = dest / f"{row['id']}.json"
                if path.exists():
                    continue
                contexts = {
                    arm: "\n".join(text[slice(*h["span"])].strip() for h in p["hits"])
                    for arm, p in row["arms"].items()
                }
                contexts["closed"] = ""
                unique = {}
                answers = {}
                arms = list(contexts)
                j = n % len(arms)
                for arm in arms[j:] + arms[:j]:
                    context = contexts[arm]
                    if context not in unique:
                        unique[context] = ask(client, row["question"], context)
                    answers[arm] = unique[context]
                save(path, answers)
                print(
                    "answered",
                    n,
                    "of",
                    info["questions"],
                    "unique prompts",
                    len(unique),
                    flush=True,
                )
    if config() != info["config"]:
        raise ValueError("Changed source")
    score(folder, "test", True)


def warm_test():
    prepare("test")
    encoder = Encoders()
    for n, (text, rows) in enumerate(groups("test")):
        encoder.run(text, [r["question"] for _, r in rows])
        if n % 5 == 0:
            print("test articles encoded", n + 1, flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=("warm", "fit", "dev", "test", "generate", "report"))
    step = p.parse_args().step
    if step == "warm":
        warm_test()
    elif step == "fit":
        fit()
    elif step == "generate":
        generate()
    elif step == "report":
        folder, info = prepare("test")
        if not info.get("finished"):
            raise ValueError("Incomplete")
        score(folder, "test", True)
    else:
        asyncio.run(retrieve(step))


if __name__ == "__main__":
    main()
