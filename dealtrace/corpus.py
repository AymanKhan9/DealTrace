"""Checksum-pinned public artifacts. Never send evaluation labels to a retriever."""

import json
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from inspect_cuad import SHA, URL

CACHE = Path(".cache")


def fetch(name, url, digest):
    CACHE.mkdir(exist_ok=True)
    path = CACHE / name
    if not path.exists():
        with urlopen(url, timeout=120) as response:
            data = response.read()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected content for {name}")
        path.write_bytes(data)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {path}")
    return path


def contracts(test=False):
    with ZipFile(fetch("data.zip", URL, SHA)) as z:
        return json.loads(
            z.read("test.json" if test else "train_separate_questions.json")
        )["data"]


def original():
    return next(
        d for d in contracts() if "CytodynInc_20200109_10-Q_EX-10.5_" in d["title"]
    )["paragraphs"][0]["context"]
