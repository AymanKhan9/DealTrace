import hashlib
import json
import os
import platform
import sys
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache" / "bench5"
OUT = ROOT / "results"
CACHE.mkdir(parents=True, exist_ok=True)


def sha(data):
    return hashlib.sha256(
        data if isinstance(data, bytes) else data.encode()
    ).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    partial.replace(path)


def load(path):
    return json.loads(path.read_text())


def freeze(path, plan, sources):
    files = {
        str(p.relative_to(ROOT)): sha(p.read_bytes())
        for p in [
            Path(__file__).resolve(),
            ROOT / "uv.lock",
            ROOT / "dealtrace/language.py",
            *sources,
        ]
    }
    spec = {
        "plan": plan,
        "sha256": files,
        "versions": {
            p: version(p)
            for p in ("numpy", "scikit-learn", "onnxruntime", "selfgraph", "rank-bm25")
        },
        "python": platform.python_version(),
    }
    if path.exists():
        if load(path)["spec"] != spec:
            raise ValueError(
                "Evaluation is frozen. Retain prior results and use a new experiment directory."
            )
    else:
        save(
            path,
            {
                "spec": spec,
                "started_utc": time.strftime("%FT%TZ", time.gmtime()),
                "machine": platform.machine(),
                "threads": os.getenv("OMP_NUM_THREADS"),
                "argv": sys.argv,
            },
        )
    return sha(json.dumps(spec, sort_keys=True))


def elapsed(start):
    return (time.perf_counter() - start) * 1000


def paired(groups, graph, control, seed=51214):
    ix = np.unique(groups, return_inverse=True)[1]
    diff = np.asarray(graph, dtype=float) - np.asarray(control, dtype=float)
    total = np.bincount(ix, weights=diff)
    n = np.bincount(ix)
    rng = np.random.default_rng(seed)
    sample = rng.integers(len(n), size=(5000, len(n)))
    draws = total[sample].sum(axis=1) / n[sample].sum(axis=1)
    return {
        "delta": float(diff.mean()),
        "wins": int((diff > 0).sum()),
        "losses": int((diff < 0).sum()),
        "ci95": np.quantile(draws, [0.025, 0.975]).tolist(),
        "pairs": len(diff),
        "groups": len(n),
    }


def times(values):
    return {
        "mean_ms": float(np.mean(values)),
        "p95_ms": float(np.percentile(values, 95)),
        "api_usd": 0.0,
    }


def order(values):
    return np.argsort(-np.array(values), kind="stable")


def rr(values):
    ranks = np.empty(len(values))
    ranks[order(values)] = 1 / (10 + np.arange(1, len(values) + 1))
    return ranks
