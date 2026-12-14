"""Capture only the public benchmark sources, before inference and outside Git."""

import json
import os
import tarfile
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


def snapshot():
    root = Path.cwd()
    files = [
        Path(n) for n in ("Makefile", "pyproject.toml", "uv.lock", "inspect_cuad.py")
    ]
    files += sorted(Path("dealtrace").rglob("*.py"))
    files += sorted(Path("scripts").glob("*.sh")) + [Path(__file__).relative_to(root)]
    blobs = {p: p.read_bytes() for p in files}
    hashes = {str(p): sha256(b).hexdigest() for p, b in blobs.items()}
    manifest = json.dumps(hashes, indent=2, sort_keys=True).encode()
    version = sha256(manifest).hexdigest()
    folder = root / ".cache" / "snapshots"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / version
    archive = root / "results" / "sources" / (version + ".tar.gz")
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        with TemporaryDirectory(dir=folder) as tmp:
            work = Path(tmp) / "src"
            for p, b in blobs.items():
                (work / p).parent.mkdir(parents=True, exist_ok=True)
                (work / p).write_bytes(b)
            (work / "sources.json").write_bytes(manifest)
            temp = archive.with_suffix(".part")
            with tarfile.open(temp, "w:gz") as tar:
                tar.add(work, arcname="dealtrace")
            temp.replace(archive)
            for name in (".cache", ".venv", "results"):
                (work / name).symlink_to(root / name, target_is_directory=True)
            os.rename(work, dest)
    for p, b in blobs.items():
        if (dest / p).read_bytes() != b:
            raise RuntimeError(f"Source snapshot changed: {p}")
    print(dest)


if __name__ == "__main__":
    snapshot()
