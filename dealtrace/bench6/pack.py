"""Portable source or scored-trace bundle with an explicit file allowlist."""

import zipfile

from ..bench5.common import OUT, ROOT, load, sha
from ..bench5.pack import read_verified
from ..bench5.pack import sources as v5_sources
from .protocol import folder


def sources():
    names = v5_sources() | {
        "V6.md",
        "scripts/v6-bench.sh",
        "tests/test_bench6.py",
        "web/tests/nda.mjs",
        "web/src/nda.ts",
        "dealtrace/nda/example.txt",
    }
    for sub, files in {
        "nda": "__init__ api verify",
        "bench6": "__init__ corpus crossfit diagnose pack prompts protocol reader report run score screen smoke train",
    }.items():
        names.update("dealtrace/" + sub + "/" + name + ".py" for name in files.split())
    names.add("dealtrace/bench6/scorecard.html")
    return names


def traces():
    names = {
        "results/v6-report.md",
        "results/v6-submission.md",
        "results/v6-scorecard.html",
        "results/v5-integrity.json",
    }
    for split in ("validation", "test"):
        root = folder(split)
        for file in ("run", "instance", "summary"):
            names.add(f"results/v6-{split}/{file}.json")
        for i in load(root / "instance.json")["docs"]:
            if type(i) is not int:
                raise ValueError("Bad document ID")
            for stage in ("retrieved", "answers"):
                names.add(f"results/v6-{split}/{stage}/{i}.json")
    return names


def bundle(name, files):
    dest = OUT / name
    keys = {}
    temp = dest.with_suffix(".part")
    with zipfile.ZipFile(temp, "w") as z:
        for f in sorted(files | {"GNUmakefile"}):
            payload = (
                b"VERSION ?= v6\ninclude Makefile\n"
                if f == "GNUmakefile"
                else read_verified(ROOT, f)
            )
            z.writestr(zipfile.ZipInfo(f), payload, compress_type=zipfile.ZIP_DEFLATED)
            keys[f] = sha(payload)
        z.writestr(
            zipfile.ZipInfo("SHA256SUMS"),
            "".join(f"{digest}  {key}\n" for key, digest in keys.items()),
        )
    with zipfile.ZipFile(temp) as z:
        if z.testzip() or any(sha(z.read(f)) != v for f, v in keys.items()):
            raise ValueError("Damaged bundle")
    temp.replace(dest)
    print("Verified", name, len(keys), "files", sha(dest.read_bytes()))


if __name__ == "__main__":
    src = sources()
    for split in ("validation", "test"):
        for name, digest in load(folder(split) / "run.json")["spec"]["sha256"].items():
            if name not in src or sha(read_verified(ROOT, name)) != digest:
                raise ValueError("Changed dependency " + name)
    bundle("v6-source.zip", src)
    bundle("v6-repro.zip", src | traces())
