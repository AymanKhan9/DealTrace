"""Deterministic local archives. Only the listed benchmark sources and traces can enter."""

import json
import zipfile

from .common import OUT, ROOT, load, sha

FIXED = (
    "Makefile",
    "uv.lock",
    "pyproject.toml",
    "inspect_cuad.py",
    "V5-BENCHMARK.md",
    "scripts/resources.sh",
    "scripts/db.sh",
    "scripts/v5-bench.sh",
    "tests/test_bench5.py",
    "dealtrace/__init__.py",
    "dealtrace/corpus.py",
    "dealtrace/graph.py",
    "dealtrace/language.py",
    "dealtrace/bench5/scorecard.html",
)
MODULES = {
    "desk": "__init__ api graph handoff ledger practice projection source verify",
    "bench5": "__init__ audit check common contract flan impact learn metrics pack pilot prep public report retrieval",
}
FOLDERS = ("v5-impact", "v5-nli-dev", "v5-nli-test")


def sources():
    names = set(FIXED)
    for sub, nameset in MODULES.items():
        names.update(f"dealtrace/{sub}/{name}.py" for name in nameset.split())
    return names


def decisions():
    names = {"v5-report.md", "v5-scorecard.html"}
    for folder in FOLDERS:
        names.update(f"{folder}/{file}.json" for file in ("run", "summary", "audit"))
        if folder == "v5-impact":
            names.update(f"{folder}/room-{i}.json" for i in range(16))
        else:
            names.update(f"{folder}/{file}.json" for file in ("retrieval", "instance"))
            for phase in ("retrieved", "answers"):
                files = [
                    p
                    for p in (OUT / folder / phase).glob("*.json")
                    if p.stem.isdecimal()
                ]
                if len(files) != (8 if folder.endswith("-dev") else 123):
                    raise ValueError("Incomplete checkpoint count")
                names.update(p.relative_to(OUT).as_posix() for p in files)
    return names


def read_verified(root, name):
    path = root / name
    if (
        path.resolve(strict=True) != path
        or not path.is_relative_to(root)
        or not path.is_file()
    ):
        raise ValueError(f"Only regular workspace files are allowed: {name}")
    return path.read_bytes()


def archive(path, members):
    tmp = path.with_suffix(".part")
    digest = {}
    members = members | {"GNUmakefile"}
    with zipfile.ZipFile(tmp, "w") as z:
        for name in sorted(members):
            payload = (
                b"VERSION ?= v5\ninclude Makefile\n"
                if name == "GNUmakefile"
                else read_verified(ROOT, name)
            )
            digest[name] = sha(payload)
            z.writestr(
                zipfile.ZipInfo(name), payload, compress_type=zipfile.ZIP_DEFLATED
            )
        z.writestr(
            zipfile.ZipInfo("SHA256SUMS"),
            "".join(f"{s}  {n}\n" for n, s in sorted(digest.items())),
        )
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None or set(z.namelist()) != members | {"SHA256SUMS"}:
            raise ValueError("Archive check failed")
        for name, expected in digest.items():
            if sha(z.read(name)) != expected:
                raise ValueError("Archive content differs " + name)
    tmp.replace(path)
    print(path.name, len(members), "files", sha(path.read_bytes()))


def main():
    src = sources()
    for folder in FOLDERS:
        for name, expected in load(OUT / folder / "run.json")["spec"]["sha256"].items():
            if name not in src or sha(read_verified(ROOT, name)) != expected:
                raise ValueError("Missing or changed frozen dependency " + name)
    traces = decisions()
    hashes = json.loads(read_verified(OUT, "v5-integrity.json"))
    if set(hashes) != traces:
        raise ValueError("File manifest differs from expected benchmark artifacts")
    for name in traces:
        if sha(read_verified(OUT, name)) != hashes[name]:
            raise ValueError("Trace changed " + name)
    archive(OUT / "v5-source.zip", src)
    archive(
        OUT / "v5-repro.zip",
        src | {"results/" + n for n in traces | {"v5-integrity.json"}},
    )


if __name__ == "__main__":
    main()
