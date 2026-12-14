"""Shared text-only features. Timings are measured before any cross-arm reuse."""

import os
import time
from pathlib import Path

import numpy as np

from dealtrace.graph import digest
from dealtrace.language import Encoder

from .source import CACHE, groups, passages


def key(text, questions):
    code = b"".join(
        Path(x).read_bytes()
        for x in (
            __file__,
            "dealtrace/v4/source.py",
            "dealtrace/language.py",
            "uv.lock",
        )
    )
    return CACHE / "features" / (digest(str(code) + text + repr(questions)) + ".npz")


class Encoders:
    def __init__(self):
        self.embed = Encoder("embed")
        self.cross = Encoder("rerank")

    def run(self, text, questions):
        path = key(text, questions)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            chunks = [text[a:b].strip() for a, b in passages(text)]
            tick = time.perf_counter()
            v = self.embed(chunks)
            index_ms = (time.perf_counter() - tick) * 1000
            rows = []
            order = sorted(range(len(chunks)), key=lambda i: len(chunks[i]))
            for q in questions:
                tick = time.perf_counter()
                d = v @ self.embed([q])[0]
                middle = time.perf_counter()
                c = self.cross([(q, chunks[i]) for i in order])[np.argsort(order)]
                end = time.perf_counter()
                rows.append((d, c, (middle - tick) * 1000, (end - middle) * 1000))
            tmp = path.with_suffix(".part")
            with tmp.open("wb") as f:
                np.savez(
                    f,
                    index_ms=index_ms,
                    dense=[r[0] for r in rows],
                    cross=[r[1] for r in rows],
                    times=[r[2:] for r in rows],
                )
            os.replace(tmp, path)
        with np.load(path) as f:
            return dict(f)


if __name__ == "__main__":
    enc = Encoders()
    start = time.monotonic()
    for i, (t, rows) in enumerate(groups("train")):
        f = enc.run(t, [r["question"] for _, r in rows])
        if i % 5 == 0:
            print(i + 1, round(time.monotonic() - start, 1), flush=True)
