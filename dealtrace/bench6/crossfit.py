"""Contract-grouped margins for the shared V6 reader. Only ContractNLI training data."""

import time
from pathlib import Path

import joblib
import numpy as np

from ..bench5.common import ROOT, sha
from ..bench5.contract import DATA, read
from ..bench5.learn import Text, labels

CACHE = ROOT / ".cache/bench6"
CACHE.mkdir(parents=True, exist_ok=True)


def key():
    files = [
        Path(__file__),
        ROOT / "uv.lock",
        *(
            ROOT / "dealtrace/bench5" / f"{name}.py"
            for name in ("common", "learn", "contract")
        ),
    ]
    return sha(DATA + "".join(sha(p.read_bytes()) for p in files))[:16]


def group(doc):
    return int(doc.key[:8], 16) % 3


def oof():
    q, docs, truth = read("train")
    y = [labels(d, g) for d, g in zip(docs, truth, strict=True)]
    result = [None] * len(docs)
    for fold in range(3):
        train = [i for i, d in enumerate(docs) if group(d) != fold]
        held = [i for i, d in enumerate(docs) if group(d) == fold]
        if {docs[i].key for i in train} & {docs[i].key for i in held}:
            raise ValueError("Contract leakage in word model")
        path = CACHE / f"fold-{key()}-{fold}.joblib"
        if not path.exists():
            start = time.perf_counter()
            text = Text([docs[i] for i in train], [y[i] for i in train])
            preds = {i: text.run(docs[i].spans) for i in held}
            tmp = path.with_suffix(".part")
            joblib.dump(preds, tmp)
            tmp.replace(path)
            del text
            print(
                "Trained fold",
                fold,
                len(held),
                "held out in",
                round(time.perf_counter() - start, 2),
                "s",
                flush=True,
            )
        batch = joblib.load(path)
        if set(batch) != set(held):
            raise ValueError("Stale fold cache")
        for i, m in batch.items():
            if m.shape != (len(docs[i].bounds), len(q), 3) or not np.isfinite(m).all():
                raise ValueError("Invalid evidence scores")
            result[i] = m
    return q, docs, truth, result


if __name__ == "__main__":
    print("Grouped predictions for", len(oof()[1]), "contracts")
