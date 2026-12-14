"""Stable contract groups and text-only embedding cache for training."""

import json
import os
import re
from time import perf_counter

import numpy as np

from dealtrace.corpus import CACHE, contracts
from dealtrace.graph import digest, passages
from dealtrace.language import MODELS, Encoder
from dealtrace.reader import grouped

from .provenance import fingerprint

ROOT = CACHE / "v2"


def paragraph(doc):
    return doc["paragraphs"][0]


def identity(doc):
    return digest(re.sub(r"\s+", " ", paragraph(doc)["context"].casefold()).strip())


def split():
    # Keep one copy of each normalized contract. V1 pilot
    # contracts may train the base classifier but cannot enter validation.
    docs = contracts()
    pilot = {identity(d) for d in docs[:10]}
    lookup = {identity(d): d for d in docs}
    groups = sorted(set(lookup) - pilot, key=lambda h: digest("dealtrace2" + h))

    def take(keys):
        return [lookup[h] for h in keys]

    dev = take(groups[:80])
    calibration = take(groups[80:112])
    rank = take(groups[112:192])
    base = take(groups[192:] + sorted(pilot))
    return base, rank, calibration, dev


def chunks(text):
    return [p for p in passages(text) if p.text.strip()]


def query(cat, question):
    return cat + ". " + question.split("Details: ")[-1]


def cached_vectors(enc, items, *, fresh=False):
    if fresh:
        return enc(items)
    key = digest(json.dumps([fingerprint(), MODELS["embed"], 384, 8, items]))
    folder = ROOT / "embeddings"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (key + ".npy")
    if not path.exists():
        result = enc(items)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        with tmp.open("wb") as f:
            np.save(f, result, allow_pickle=False)
        tmp.replace(path)
    return np.load(path, allow_pickle=False)


def warm():
    _, rank, cal, dev = split()
    enc = Encoder("embed")
    start = perf_counter()
    for i, doc in enumerate(rank + cal + dev):
        p = paragraph(doc)
        cached_vectors(enc, [v.text for v in chunks(p["context"])])
        cached_vectors(
            enc, [query(k, q["question"]) for k, q in sorted(grouped(p).items())]
        )
        print(
            i + 1,
            "of",
            len(rank + cal + dev),
            round(perf_counter() - start, 1),
            flush=True,
        )


if __name__ == "__main__":
    warm()
