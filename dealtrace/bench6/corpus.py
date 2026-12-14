"""Use the released sentence boundaries. Isolate V5 development exposure."""

import json
import zipfile

from ..bench5.common import sha
from ..bench5.contract import DATA, URL, read
from ..corpus import fetch


def text_keys(split):
    with zipfile.ZipFile(fetch("bench5/nli.zip", URL, DATA)) as z:
        docs = json.loads(z.read("contract-nli/" + split + ".json"))["documents"]
    return {d["id"]: sha(" ".join(d["text"].casefold().split())) for d in docs}


def released(split):
    train = set(text_keys("train").values())
    test = set(text_keys("test").values())
    q, docs, truth = read("dev" if split == "validation" else "test")
    if len(q) != 17 or len(docs) != (61 if split == "validation" else 123):
        raise ValueError("Unexpected ContractNLI release")
    skip = set()
    if split == "validation":
        skip.update(d.key for d in sorted(docs, key=lambda d: d.key)[:8])
        skip.update(d.key for d in docs[:2])
        skip.update(train | test)
    keep = []
    clean = []
    seen = set()
    for i, d in enumerate(docs):
        if d.key in skip or (split == "validation" and d.key in seen):
            continue
        keep.append(i)
        if d.key not in train and d.key not in seen:
            clean.append(d.id)
        seen.add(d.key)
    return q, [docs[i] for i in keep], [truth[i] for i in keep], clean


if __name__ == "__main__":
    for phase in ("train", "dev", "test"):
        a = text_keys(phase)
        print(phase, len(a), len(set(a.values())))
