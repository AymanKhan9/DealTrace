"""Contract structure from raw text through SelfGraph, persisted in HydraDB."""

import itertools
import re
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from selfgraph import (
    EntityInput,
    EvidenceInput,
    Extraction,
    HydraDBStore,
    RelationInput,
    SelfGraph,
)
from selfgraph.stores.hydradb import _sk

from .corpus import CACHE

HEADING = re.compile(
    r'(?im)^[ \t]*(?:section[ \t]+)?(\d{1,3}(?:\.\d{1,3}){0,3})[.)]?[ \t]+(?=[A-Z"“(])'
)
REF = re.compile(r"(?i)(?:\bsections?\s+|§\s*)(\d+(?:\.\d+)*)")
DEF = re.compile(
    r'["“]([A-Z][A-Za-z &/-]{1,55})["”]\s+(?:shall mean|means|has the meaning|is defined|refers to)\b'
)


@dataclass(frozen=True)
class Passage:
    start: int
    end: int
    section: str
    text: str

    @property
    def id(self):
        return f"clause:p{self.start}"


def passages(text):
    headers = {m.start(): m[1] for m in HEADING.finditer(text)}
    cuts = sorted({0, *headers, len(text)})
    result = []
    for start, end in itertools.pairwise(cuts):
        i = start
        while i < end:
            # Include separators to make the offsets a partition of the input.
            j = end
            if end - i > 800:
                choices = [
                    m.end()
                    for m in re.finditer(r"(?:[.!?;]\s+|\n+)", text[i : i + 800])
                    if m.end() >= 320
                ]
                j = i + (
                    choices[-1]
                    if choices
                    else max(320, text.rfind(" ", i, i + 800) - i)
                )
            result.append(Passage(i, j, headers.get(start, ""), text[i:j]))
            i = j
    return result


def structure(items):
    sections = {}
    definitions = {}
    for p in items:
        if p.section:
            sections.setdefault(p.section, p)
        for m in DEF.finditer(p.text):
            if m[1] not in {
                "Party",
                "Parties",
                "Agreement",
                "Person",
                "Company",
                "Effective Date",
            }:
                definitions.setdefault(m[1], p)
    terms = (
        re.compile(
            r"\b(?:"
            + "|".join(map(re.escape, sorted(definitions, key=len, reverse=True)))
            + r")\b"
        )
        if definitions
        else None
    )
    uses = {p.id: list(terms.finditer(p.text)) if terms else [] for p in items}
    counts = Counter(m[0] for matches in uses.values() for m in matches)
    for i, p in enumerate(items):
        if i and p.section and items[i - 1].section == p.section:
            yield items[i - 1], "CONTINUES", p, p.start, min(p.end, p.start + 50)
        seen = {p.id}
        for kind, matches, table in [
            ("REFERENCES", REF.finditer(p.text), sections),
            ("USES_DEFINITION", uses[p.id], definitions),
        ]:
            for m in matches:
                term = m[1] if kind == "REFERENCES" else m[0]
                dst = table.get(term)
                if (
                    not dst
                    or dst.id in seen
                    or (kind == "USES_DEFINITION" and counts[term] > 60)
                ):
                    continue
                seen.add(dst.id)
                yield p, kind, dst, p.start + m.start(), p.start + m.end()


class LegalExtractor:
    async def extract(self, document):
        text = document.text
        items = passages(text)
        entities = [
            EntityInput(
                id=p.id,
                type="Clause",
                name=f"Passage {p.start}",
                properties={"start": p.start, "end": p.end, "section": p.section},
            )
            for p in items
        ]
        relations = []
        for p, kind, dst, start, end in structure(items):
            relations.append(
                RelationInput(
                    from_entity=p.id,
                    type=kind,
                    to_entity=dst.id,
                    evidence=[
                        EvidenceInput(
                            source_id=document.metadata["document"],
                            quote=text[start:end],
                            start_offset=start,
                            end_offset=end,
                        )
                    ],
                )
            )
        return Extraction(entities=entities, relations=relations)


def digest(text):
    return sha256(text.encode()).hexdigest()


def connect(namespace, extractor=None):
    store = HydraDBStore(
        "bolt://127.0.0.1:17687", auth=("neo4j", (CACHE / "token").read_text().strip())
    )
    return SelfGraph(
        store=store,
        namespace=namespace,
        extractor=extractor or LegalExtractor(),
        redact=False,
    )


async def ingest(g, text, source="contract", force=False):
    return await g.insert.text(
        text,
        source_id=source,
        metadata={"document": source, "sha256": digest(text)},
        force=force,
    )


async def edges(g, ns, ids):
    # SelfGraph uses RELATES for every logical edge. Raw Cypher is NOT
    # implicitly scoped to the active namespace.
    r = await g.run_cypher(
        "MATCH (a)-[r:RELATES]->(b) WHERE a.id IN $keys AND NOT r.ns <> $ns AND r.is_current = true RETURN r.fa AS src, r.tb AS dst, r.etype AS kind",
        {"ns": ns, "keys": [_sk(ns, i) for i in ids]},
        max_rows=10000,
    )
    return sorted(r.rows, key=lambda e: (e["src"], e["kind"], e["dst"]))


async def walk(g, ns, seeds, depth=2, continuations=True):
    paths = {s: [] for s in seeds}
    frontier = list(seeds)
    for _ in range(depth):
        if not frontier:
            break
        rows = await edges(g, ns, frontier)
        frontier = []
        for row in rows:
            if row["kind"] == "CONTINUES" and not continuations:
                continue
            if row["dst"] not in paths:
                paths[row["dst"]] = paths[row["src"]] + [row]
                frontier.append(row["dst"])
    return paths
