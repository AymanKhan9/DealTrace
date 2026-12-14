"""TimeQA human paraphrases. The retriever only receives context and question."""

import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

from dealtrace.corpus import fetch
from dealtrace.graph import digest

BASE = "https://raw.githubusercontent.com/wenhuchen/Time-Sensitive-QA/38b05989070c1168b2bef3d5a2656afeeba763dc/"
CACHE = Path(".cache/v4")
FILES = {
    "train": (
        "train.gz",
        "dataset/human_train.hard.json.gzip",
        "454aecd48bc5dcdcb00635706cbb53f0036ab5ec0d17cff185740eaaa2e922b3",
    ),
    "test": (
        "test.jsonl",
        "dataset/human_test.hard.json",
        "0318963bb2af931143be50ca24402d03c075c4b5a4898fda9bf4d5b2f0c6c188",
    ),
    "scorer": (
        "utils.py",
        "utils.py",
        "e7baa25dc927032a9ee08bf720304e9b47bb3c49c89d0a006e6691b064060e07",
    ),
}


def asset(name):
    CACHE.mkdir(exist_ok=True, parents=True)
    filename, url, sha = FILES[name]
    return fetch("v4/" + filename, BASE + url, sha)


def groups(split):
    partition = defaultdict(list)
    test = split == "test"
    with (open if test else gzip.open)(asset("test" if test else "train"), "rt") as f:
        for i, line in enumerate(f):
            row = json.loads(line)
            text = row["context"]
            partition[text].append((i, row))
    keys = sorted(partition, key=digest)
    for n, text in enumerate(keys):
        if (
            test
            or split == "train"
            or (split == "dev" and n % 5 == 0)
            or (split == "fit" and n % 5)
        ):
            yield text, partition[text]


# Split prose, long sentences and list entries, retaining source offsets.
BOUNDARY = re.compile(
    r"(?<=[.!?;])\s+(?=[A-Z0-9(])|\s+(?=-\s+(?:[A-Z(0-9?]|[a-z]+\s+\d{4}))"
)


def passages(text):
    cuts = [0]
    for m in BOUNDARY.finditer(text):
        if m.end() - cuts[-1] >= 22 and not re.search(
            r"\b[A-Z] \. $", text[max(0, m.end() - 5) : m.end()]
        ):
            cuts.append(m.end())
    spans = []
    for a, b in zip(cuts, cuts[1:] + [len(text)]):
        while b - a > 320:
            c = text.rfind(" ", a + 180, a + 320)
            c = c + 1 if c > 0 else a + 320
            spans.append((a, c))
            a = c
        if b > a:
            spans.append((a, b))
    return spans
