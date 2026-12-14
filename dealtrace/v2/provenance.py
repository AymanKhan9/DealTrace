"""Use one source and environment fingerprint for all trained artifacts."""

import json
from functools import lru_cache
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from dealtrace.evaluate import manifest_for
from dealtrace.graph import digest


def manifest():
    data = manifest_for("v2", 0)
    for path in sorted(Path("dealtrace/v2").glob("*.py")):
        data["files"][str(path)] = sha256(path.read_bytes()).hexdigest()
    for script in ("scripts/v2-db.sh", "scripts/v2-job.sh"):
        data["files"][script] = sha256(Path(script).read_bytes()).hexdigest()
    data["versions"].update(
        {k: version(k) for k in ("joblib", "scipy", "rank-bm25", "tokenizers")}
    )
    data["models"] = {"embed": data["models"]["embed"]}
    data["code"] = digest(
        json.dumps(
            [data[k] for k in ("files", "versions", "python", "data_sha256")],
            sort_keys=True,
        )
    )
    return data


@lru_cache
def fingerprint():
    return manifest()["code"]
