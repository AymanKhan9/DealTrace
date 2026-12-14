"""Cache three FLAN scores on hash-selected training contracts only."""

import time
from pathlib import Path

import numpy as np

from ..bench5.common import ROOT, elapsed, load, order, save, sha
from ..bench5.flan import Flan
from .crossfit import CACHE, key, oof

CAL_DOCS = 112


def selected(docs):
    unique = {doc.key: i for i, doc in enumerate(docs)}
    return [unique[k] for k in sorted(unique, key=lambda k: sha("cal6" + k))[:CAL_DOCS]]


def signature():
    dependencies = [Path(__file__), ROOT / "dealtrace/bench5/flan.py"]
    return sha(key() + "".join(sha(p.read_bytes()) for p in dependencies))[:18]


def predict(reader, question, snippets):
    start = time.perf_counter()
    prompt = reader.prompt(question, snippets)
    logits, tokens = reader.logits(question, snippets)
    ms = elapsed(start)
    return {
        "prompt": sha(prompt),
        "logits": np.round(logits, 6).tolist(),
        "tokens": tokens,
        "truncated": len(reader.tok.encode(prompt).ids) > 384,
        "ms": ms,
    }


def verify(row, question, snippets):
    logit = np.asarray(row["logits"])
    if (
        row["prompt"] != sha(Flan.prompt(None, question, snippets))
        or logit.shape != (3,)
        or not np.isfinite(logit).all()
        or not 1 <= row["tokens"] <= 384
    ):
        raise ValueError("Reader output does not match selected evidence")
    return logit


def calibration(q, docs, raw, build=False):
    cache = CACHE / signature()
    outputs = {}
    engine = None
    for count, i in enumerate(selected(docs), 1):
        doc = docs[i]
        spans = doc.spans
        answers = [
            [spans[k] for k in sorted(order(raw[i][:, j, 0])[:3])]
            for j in range(len(q))
        ]
        path = cache / f"{doc.id}.json"
        if not path.exists() and build:
            if engine is None:
                engine = Flan()
            save(
                path,
                [
                    predict(engine, query, s)
                    for query, s in zip(q, answers, strict=True)
                ],
            )
        outputs[i] = [
            verify(row, query, s)
            for row, query, s in zip(load(path), q, answers, strict=True)
        ]
        if build and count % 10 == 0:
            print("Training FLAN", count, "/", CAL_DOCS, time.strftime("%T"))
    return outputs


if __name__ == "__main__":
    q, docs, _, raw = oof()
    print("Verifying", len(calibration(q, docs, raw, True)), "training contracts")
