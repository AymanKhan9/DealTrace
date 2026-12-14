"""Rebuildable training features. Cached by implementation and dependency fingerprints."""

import time
from pathlib import Path

import joblib

from .common import CACHE, ROOT, elapsed, sha
from .contract import DATA, read
from .learn import Models


def model_key():
    names = [
        Path(__file__).resolve().with_name(k + ".py")
        for k in ("learn", "contract", "prep", "common")
    ]
    return sha(DATA + "".join(sha(p.read_bytes()) for p in [*names, ROOT / "uv.lock"]))


def trained():
    path = CACHE / ("models-" + model_key()[:18] + ".pkl")
    if not path.exists():
        _q, docs, y = read("train")
        start = time.perf_counter()
        fit = Models(docs, y)
        print("fit ms", round(elapsed(start)), flush=True)
        joblib.dump(fit, path.with_suffix(".part"))
        path.with_suffix(".part").replace(path)
    return joblib.load(path), sha(path.read_bytes())


if __name__ == "__main__":
    trained()
