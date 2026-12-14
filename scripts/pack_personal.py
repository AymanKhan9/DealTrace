"""Build the self-contained desktop folder plus a separate static site archive."""

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "results/dealtrace-browser"
GUIDE = """DealTrace personal edition

For offline review, open index.html in a current browser and select a UTF-8 .txt NDA.
You need no account, key, Python or Docker to run the browser reader.
Review notes stay in the tab. Download Evidence JSON before closing it to resume later.

Full NDA screening with your own HydraDB Ship key
1. Use a trusted download. Extract the entire package. With uv and Git installed, run
   uv run --frozen --no-dev --python 3.12 connect.py --full
   The first launch installs dependencies and downloads two checksum-pinned encoders.
   Allow time for these downloads before the local browser window opens.
   For lightweight review and optional graph saving only, run python3 connect.py
   (on Windows use py connect.py) with Python 3.10+ and no extra packages.
2. In the local window at http://127.0.0.1 click HydraDB key in the top bar.
   Enter your database name and personal key. Check Remember and use a new local
   passphrase to save an encrypted copy, or keep the default session-only setting.
   Restart the helper and unlock with the passphrase to reuse your key.
3. Check connection reads account status. Authorize the next document before Ship
   receives any links. Full V6 uses SelfGraph locally and verifies numbered links
   from Ship before ranking. This reveals structure and may cost money. No source
   text or review notes go to Ship. Existing graphs in Ship persist independently.
4. Lock after use. Forget saved key removes the encrypted file on this computer.
   It cannot revoke your API key or delete graphs. Stop the helper with Ctrl+C.
   Never give a public website your key. Keep exported reviews private.

Browser mode uses a lightweight port of DealTrace's provision rules and reader.
The benchmark numbers apply only to full V6. Verify suggestions against the source.
Training data and hypotheses: ContractNLI, Koreeda and Manning, Stanford NLP.
https://stanfordnlp.github.io/contract-nli/
"""


def pack(path, files):
    tmp = path.with_suffix(".part")
    with zipfile.ZipFile(tmp, "w") as z:
        for name, data in files.items():
            z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(tmp) as z:
        if set(z.namelist()) != set(files) or any(
            z.read(k) != v for k, v in files.items()
        ):
            raise ValueError("Package did not round-trip.")
    tmp.replace(path)
    print("Verified", path.name, path.stat().st_size, "bytes")


def engine():
    paths = ["pyproject.toml", "uv.lock", "inspect_cuad.py"]
    for directory, names in {
        "dealtrace": "__init__ corpus graph language",
        "dealtrace/desk": "__init__ source",
        "dealtrace/nda": "__init__ ship_reader verify",
        "dealtrace/bench5": "__init__ common contract flan learn prep retrieval",
        "dealtrace/bench6": "__init__ crossfit prompts reader screen train",
    }.items():
        paths.extend(directory + "/" + name + ".py" for name in names.split())
    files = {name: (ROOT / name).read_bytes() for name in paths}
    for name, path, digest in [
        (
            "ranker",
            ".cache/bench5/models-2cc31655efa77b9c08.pkl",
            "9a4fc7751ab15868cbacffef093e51de531d4df64f88ff1499549450294e8a55",
        ),
        (
            "reader",
            ".cache/bench6/reader-b9a60bafde12e5f3a6.joblib",
            "c8ed145a8b5633e0938a88b2daa0da3e7bb316e7256792d8eaac5c2eb07a657f",
        ),
    ]:
        data = (ROOT / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("The validated public model differs")
        files["models/" + name + ".bin"] = data
    return files


if __name__ == "__main__":
    data = (SITE / "index.html").read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    helper = (
        (ROOT / "scripts/personal.py")
        .read_text()
        .replace("__PAGE_HASH__", sha)
        .encode()
    )
    package = SITE / "dealtrace-personal.zip"
    pack(
        package,
        {
            "index.html": data,
            "connect.py": helper,
            "START.txt": GUIDE.encode(),
            **engine(),
        },
    )
    pack(
        SITE.parent / "dealtrace-browser.zip",
        {"index.html": data, package.name: package.read_bytes()},
    )
