"""Reader-only comparison on fixed, source-ordered evidence sets."""

import argparse
import asyncio
import secrets
import time

import numpy as np
from scipy.special import softmax

from ..bench5.common import OUT, elapsed, load, save, sha
from ..bench5.contract import relationships
from ..bench5.flan import Flan
from ..bench5.learn import reader_features
from ..bench5.prep import trained as parent
from ..bench5.retrieval import Retrieval
from .corpus import released
from .prompts import predict, verify
from .protocol import ARMS, READERS, folder, frozen, validate_parent
from .reader import vector
from .train import trained


def validate_hits(doc, result):
    if (
        result["source"] != doc.key
        or result["doc"] != doc.id
        or len(result["rows"]) != 17
        or not result["namespace"].startswith("deskclauses")
    ):
        raise ValueError("Mismatched source")
    if [tuple(edge) for edge in result["graph"]] != relationships(doc.spans):
        raise ValueError("Stored and projected edges differ")
    for row in result["rows"]:
        for arm in ARMS:
            trial = row[arm]
            hits = trial["hits"]
            if (
                len(hits) != 3
                or len(set(hits)) != 3
                or not all(type(i) is int and 0 <= i < len(doc.bounds) for i in hits)
            ):
                raise ValueError("Invalid evidence")


def prompts(engine, evidence, doc, q):
    s = doc.spans
    answers = []
    for j, row in enumerate(evidence["rows"]):
        unique = {}
        records = {}
        for arm in ARMS:
            choice = tuple(sorted(row[arm]["hits"]))
            if choice not in unique:
                unique[choice] = predict(engine, q[j], [s[i] for i in choice])
            records[arm] = unique[choice]
        answers.append(records)
    return answers


def interpret(evidence, doc, q, logs, fit, model):
    s = doc.spans
    start = time.perf_counter()
    margins = fit.text.run(s)
    index_ms = elapsed(start)
    X = []
    logits = []
    old = []
    for arm in ARMS:
        a = []
        b = []
        c = []
        for j, question in enumerate(q):
            hits = sorted(evidence["rows"][j][arm]["hits"])
            quotes = [s[i] for i in hits]
            m = margins[hits]
            a.append((m, quotes, j))
            b.append(verify(logs[j][arm], question, quotes))
            c.append(reader_features(m[:, j]))
        X.append(a)
        logits.append(b)
        old.append(c)
    logits = np.asarray(logits)
    start = time.perf_counter()
    x = np.asarray([[vector(*example) for example in group] for group in X])
    vec_ms = elapsed(start)
    start = time.perf_counter()
    p = model.head.predict(x)
    reader_ms = vec_ms + elapsed(start)
    start = time.perf_counter()
    combined = model.correction.predict(p, logits)
    extra_ms = elapsed(start)
    start = time.perf_counter()
    calibrated = model.flan.predict_proba(
        (logits - logits.mean(axis=2, keepdims=True)).reshape(-1, 3)
    ).reshape(-1, 17, 3)
    cal_ms = elapsed(start)
    start = time.perf_counter()
    old = np.array(old)
    linear = np.zeros_like(p)
    for j, m in enumerate(fit.readers):
        linear[:, j, m.classes_] = m.predict_proba(old[:, j])
    lin_ms = elapsed(start)
    probs = {
        "raw": softmax(logits, axis=-1),
        "calibrated": calibrated,
        "linear": linear,
        "reader": p,
        "combined": combined,
    }
    n = len(q) * len(ARMS)
    overhead = {
        "raw": 0,
        "calibrated": cal_ms / n,
        "linear": lin_ms / n,
        "reader": reader_ms / n,
        "combined": (reader_ms + extra_ms) / n,
    }
    trials = []
    for j in range(17):
        row = {}
        for i, arm in enumerate(ARMS):
            base = evidence["rows"][j][arm]
            if int(linear[i, j].argmax()) != base["pred"]:
                raise ValueError("V5 reader replay mismatch")
            row[arm] = {
                "hits": sorted(base["hits"]),
                "retrieval_ms": base["retrieval_ms"],
                "llm": logs[j][arm],
                "prob": {r: probs[r][i, j].tolist() for r in READERS},
            }
        trials.append(row)
    return {
        "doc": doc.id,
        "source": doc.key,
        "overhead": overhead,
        "reader_index_ms": index_ms,
        "graph": evidence["graph"],
        "namespace": evidence["namespace"],
        "build_ms": evidence["build_ms"],
        "trials": trials,
    }


def original(doc, parent_run):
    path = OUT / "v5-nli-test/retrieved" / f"{doc.id}.json"
    if (
        sha(path.read_bytes())
        != load(OUT / "v5-integrity.json")[str(path.relative_to(OUT))]
    ):
        raise ValueError("V5 trace checksum mismatch")
    data = load(path)
    if data["run"] != parent_run:
        raise ValueError("V5 trace fingerprint mismatch")
    return data


async def run(split):
    fit, fit_hash = parent()
    model = trained()
    root = folder(split)
    if split == "test" and not (folder("validation") / "summary.json").is_file():
        raise ValueError("Complete validation before secondary test replay")
    signature = frozen(split, model, fit_hash)
    if (
        split == "test"
        and load(folder("validation") / "summary.json")["run"] != signature
    ):
        raise ValueError("Changes after freeze")
    parent_run = validate_parent(fit_hash) if split == "test" else None
    q, docs, _, clean = released(split)
    if model.questions != q:
        raise ValueError("Claim order changed")
    if not (root / "instance.json").exists():
        save(
            root / "instance.json",
            {"id": secrets.token_hex(10), "docs": [d.id for d in docs], "clean": clean},
        )
    batch = load(root / "instance.json")
    if [d.id for d in docs] != batch["docs"] or clean != batch["clean"]:
        raise ValueError("Document split changed")
    print(
        split,
        len(docs),
        "documents",
        len(clean),
        "unique nontraining",
        signature,
        flush=True,
    )
    engine = None
    for i, d in enumerate(docs, 1):
        path = root / "retrieved" / f"{d.id}.json"
        if not path.exists():
            if split == "test":
                data = original(d, parent_run)
            else:
                if engine is None:
                    engine = Retrieval(fit, q)
                data = await engine.infer(d, batch["id"], live=True)
            validate_hits(d, data)
            data["v6"] = signature
            save(path, data)
            if split != "test":
                print(split, "retrieved", i, len(docs), time.strftime("%T"), flush=True)
        elif load(path)["v6"] != signature:
            raise ValueError("Changed checkpoint")
    del engine
    engine = None
    for i, d in enumerate(docs, 1):
        path = root / "answers" / f"{d.id}.json"
        if path.exists():
            if load(path)["run"] != signature:
                raise ValueError("Changed answer checkpoint")
            continue
        data = load(root / "retrieved" / path.name)
        validate_hits(d, data)
        if engine is None:
            engine = Flan()
        result = interpret(data, d, q, prompts(engine, data, d, q), fit, model)
        result["run"] = signature
        save(path, result)
        print(split, "answered", i, len(docs), time.strftime("%T"), flush=True)
    if frozen(split, model, fit_hash) != signature:
        raise ValueError("Code changed")
    print(split, "complete", len(docs) * len(q), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=("validation", "test"))
    asyncio.run(run(parser.parse_args().split))
