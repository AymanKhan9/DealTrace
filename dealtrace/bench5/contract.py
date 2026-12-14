"""Pinned ContractNLI input, label-free structure and provenance-preserving projection."""

import json
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass

from selfgraph import EntityInput, EvidenceInput, Extraction, RelationInput

from ..corpus import fetch
from ..graph import connect, edges, ingest
from .common import sha

DATA = "e03fc77bbf8b53e2976a250e81d8a294bc3d5e5fb014521e477dee9340d6287b"
URL = "https://stanfordnlp.github.io/contract-nli/resources/contract-nli.zip"
CHOICES = ["NotMentioned", "Entailment", "Contradiction"]


@dataclass
class Source:
    id: int
    text: str
    bounds: list

    @property
    def spans(self):
        return [self.text[a:b] for a, b in self.bounds]

    @property
    def key(self):
        return sha(" ".join(self.text.casefold().split()))


def read(split):
    if split not in ("train", "dev", "test"):
        raise ValueError(split)
    with zipfile.ZipFile(fetch("bench5/nli.zip", URL, DATA)) as z:
        data = json.loads(z.read("contract-nli/" + split + ".json"))
    labels = sorted(data["labels"])
    questions = [data["labels"][k]["hypothesis"] for k in labels]
    sources = []
    truth = []
    for item in data["documents"]:
        sources.append(Source(item["id"], item["text"], item["spans"]))
        annotations = item["annotation_sets"][0]["annotations"]
        truth.append(
            [
                (
                    CHOICES.index(annotations[k]["choice"]),
                    sorted(set(annotations[k]["spans"])),
                )
                for k in labels
            ]
        )
    return questions, sources, truth


ITEM = re.compile(
    r"^\s*(?:[•▪–-]|\((?:\d{1,2}|[a-z]|[ivx]{1,5})\)|(?:[a-z]|[ivx]{1,5}|\d{1,2})[.)]\s)",
    re.IGNORECASE,
)
EXCEPTION = re.compile(
    r"\b(?:except|provided,? however|unless|but excluding|shall not (?:include|apply)|notwithstanding|other than|exclusions?|does not include|excluding|exceptions?)\b",
    re.IGNORECASE,
)
NUMBER = re.compile(r"^\s*(?:section\s+)?(\d+(?:\.\d+)*)(?:[.)\s]|$)", re.IGNORECASE)
REFERENCE = re.compile(
    r"(?:\b(?:section|paragraph|clause|article)\s+|§\s*)(\d+(?:\.\d+)*)", re.IGNORECASE
)


def relationships(spans):
    """Directed child → governing provision. Computed without questions or annotations."""
    nodes = defaultdict(list)
    for i, t in enumerate(spans):
        if m := NUMBER.match(t):
            nodes[m[1]].append(i)
    out = set()
    head = None
    for i, txt in enumerate(spans):
        s = txt.strip()
        prev = spans[i - 1].strip() if i else ""
        if i and (
            prev.endswith((":", ",", ";", " or", " and"))
            or ITEM.match(s)
            or s[:1].islower()
        ):
            if head is None or prev.endswith(":") or i - head > 12:
                head = i - 1
            if head >= 0:
                out.add(
                    (
                        i,
                        "EXCEPTION" if EXCEPTION.search(spans[head]) else "GOVERNED_BY",
                        head,
                    )
                )
                if head < i - 1:
                    out.add((i, "SIBLING", i - 1))
        else:
            head = None
        if i and EXCEPTION.search(s[:90]):
            out.add((i, "EXCEPTION", i - 1))
        if i and len(prev) < 74 and not prev.endswith((".", ";")) and len(s) > 60:
            out.add((i, "HEADING", i - 1))
        for ref in REFERENCE.findall(s):
            if len(nodes[ref]) == 1 and nodes[ref][0] != i:
                out.add((i, "REFERENCES", nodes[ref][0]))
    return sorted(out)


def node(i):
    return "provision:s" + str(i)


class Clauses:
    def __init__(self, doc):
        self.doc = doc

    async def extract(self, document):
        if self.doc.text != document.text:
            raise ValueError("Altered source")
        links = relationships(self.doc.spans)
        nodes = sorted({j for a, _, b in links for j in (a, b)})
        relations = []
        for i, kind, j in links:
            a, b = self.doc.bounds[i]
            e = EvidenceInput(
                source_id=document.metadata["document"],
                start_offset=a,
                end_offset=b,
                quote=document.text[a:b],
            )
            relations.append(
                RelationInput(
                    from_entity=node(i), type=kind, to_entity=node(j), evidence=[e]
                )
            )
        return Extraction(
            entities=[
                EntityInput(
                    id=node(i),
                    type="Provision",
                    name=node(i),
                    properties={"offset": self.doc.bounds[i][0]},
                )
                for i in nodes
            ],
            relations=relations,
        )


async def stored(doc, run):
    expected = relationships(doc.spans)
    ns = "deskclauses" + sha(run + doc.key)[:22]
    ids = {node(i): i for i in range(len(doc.bounds))}
    actual = set()
    if expected:
        async with connect(ns, Clauses(doc)) as g:
            await ingest(g, doc.text, "nda" + doc.key[:18])
            keys = sorted({node(i) for i, _, _ in expected})
            for i in range(0, len(keys), 64):
                for edge in await edges(g, ns, keys[i : i + 64]):
                    actual.add((ids[edge["src"]], edge["kind"], ids[edge["dst"]]))
    if sorted(actual) != expected:
        raise ValueError("Graph differs from extracted provision links")
    return sorted(actual), ns
