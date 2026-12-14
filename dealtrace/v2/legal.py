"""SelfGraph extraction from contract text alone. Edges describe textual evidence,
not a legal opinion on enforceability. No CUAD annotations or categories enter here.
"""

import asyncio
import re
import time
from collections import defaultdict
from types import SimpleNamespace

import joblib
from selfgraph import (
    EntityInput,
    EvidenceInput,
    Extraction,
    HydraDBStore,
    RelationInput,
    SelfGraph,
)
from selfgraph.errors import StoreError, TransientError

from dealtrace.graph import connect, digest, edges, ingest, structure

from .data import ROOT, chunks, paragraph, split
from .model import save
from .provenance import fingerprint
from .spans import ALIAS, DATE

# A reference may bind multiple numbered provisions, e.g. Clauses 9.1 and 9.2.
REFS = re.compile(
    r"(?i)(?P<cue>subject to|except (?:as )?(?:provided in|under)|notwithstanding|pursuant to|in accordance with|as (?:defined|specified) in|under)?\s*(?:\b(?:sections?|clauses?|paragraphs?|articles?)\s+|§+\s*)(?P<list>\d+(?:\.\d+)*(?:\([a-z0-9]+\))*(?:\s*(?:,\s*(?:and\s+)?|and\s+|or\s+)\d+(?:\.\d+)*(?:\([a-z0-9]+\))*)*)"
)
NUMBER = re.compile(r"(?<![\d(])\d+(?:\.\d+)*")
DEFINITION = re.compile(
    r'["“]([A-Z][^"”\n]{1,53})["”]\s+(?:(?:shall |will )?(?:mean|include)s?|has the meaning|is defined|refers to)\b'
)
OPERATIVE = re.compile(
    r"(?i)\b(?:shall|must|is obligated to|agrees to|may not|undertakes to)\b[^.\n;]{2,130}"
)
RIGHT = re.compile(
    r"(?i)\b(?:has the right to|may terminate|is entitled to|hereby grants|shall have the right to)\b[^.\n;]{2,110}"
)
TRIGGER = re.compile(
    r"(?i)\b(?:upon|following|in the event of|after|prior to)\s+(?:a |the |any )?(change (?:of|in) control|assignment|expiration|termination|renewal|breach|merger|acquisition|insolvency|effective date)\b"
)
PERIOD = re.compile(
    r"(?i)\b(?:within|at least|no later than|not less than)\s+(?:[a-z-]+\s+)?\(?\d+\)?\s+(?:business |calendar )?(?:days?|months?|years?)\b"
)
LIMIT = re.compile(
    r"(?i)\b(?:shall (?:in no event |not )?exceed|limited to|aggregate liability|liability cap)\b[^.\n;]{1,96}"
)
CONDITION = re.compile(
    r"(?i)\b(?:provided (?:however,? )?that|on condition that|unless|except (?:that|as)|subject to)\b[^.\n;]{1,110}"
)
FACTS = [
    ("Obligation", "CREATES", OPERATIVE),
    ("Right", "GRANTS", RIGHT),
    ("Event", "TRIGGERED_BY", TRIGGER),
    ("Deadline", "HAS_DEADLINE", PERIOD),
    ("Condition", "QUALIFIED_BY", CONDITION),
    ("Limit", "STATES_LIMIT", LIMIT),
    ("Date", "MENTIONS_DATE", DATE),
]
CUES = {
    "subject to": "SUBJECT_TO",
    "notwithstanding": "OVERRIDES",
    "except": "EXCEPTION_TO",
    "as defined in": "USES_DEFINITION",
}


class ContractExtractor:
    async def extract(self, document):
        text = document.text
        ps = chunks(text)
        source = document.metadata["document"]
        nodes = {
            p.id: EntityInput(
                id=p.id,
                type="Clause",
                name=f"Passage {p.start}",
                properties={"start": p.start, "end": p.end, "section": p.section},
            )
            for p in ps
        }
        links = {}

        def link(p, kind, to, start, end):
            if p.id == to or start >= end or not text[start:end].strip():
                return
            key = (p.id, kind, to)
            if key in links:
                return
            links[key] = RelationInput(
                from_entity=p.id,
                type=kind,
                to_entity=to,
                evidence=[
                    EvidenceInput(
                        source_id=source,
                        quote=text[start:end],
                        start_offset=start,
                        end_offset=end,
                    )
                ],
            )

        def fact(p, typ, kind, m):
            start, end = p.start + m.start(), p.start + m.end()
            name = " ".join(m[0].split())
            # Keep obligations and qualifications local. Only literal dates,
            # explicitly named events and aliases share a node across clauses.
            shared = typ in {"Date", "Event", "Alias"}
            label = m[1].lower() if typ in ("Event", "Alias") else name.lower()
            uid = (
                typ.lower()
                + ":x"
                + digest(label if shared else f"{start} {label}")[:20]
            )
            if uid not in nodes:
                nodes[uid] = EntityInput(
                    id=uid,
                    type=typ,
                    name=(label if shared else f"{typ} at {start}"),
                    properties={"quote": name},
                )
            link(p, kind, uid, start, end)

        sections = defaultdict(list)
        definitions = defaultdict(list)
        for p in ps:
            if p.section:
                sections[p.section].append(p)
            for m in DEFINITION.finditer(p.text):
                if m[1] not in ("Party", "Parties", "Agreement", "Company", "Person"):
                    definitions[m[1]].append(p)
        unique = {
            name: found[0] for name, found in definitions.items() if len(found) == 1
        }
        pattern = (
            re.compile(
                r"\b(?:"
                + "|".join(map(re.escape, sorted(unique, key=len, reverse=True)))
                + r")s?\b"
            )
            if unique
            else None
        )
        term_hits = defaultdict(list)
        for p, kind, dst, start, end in structure(ps):
            if kind == "CONTINUES":
                link(p, kind, dst.id, start, end)
        for p in ps:
            if p.section and p != sections[p.section][0]:
                link(
                    p,
                    "SECTION_HEAD",
                    sections[p.section][0].id,
                    p.start,
                    min(p.start + 50, p.end),
                )
            for m in REFS.finditer(p.text):
                cue = (m["cue"] or "").lower()
                edge = next(
                    (v for k, v in CUES.items() if cue.startswith(k)), "REFERENCES"
                )
                for number in NUMBER.findall(m["list"]):
                    if number in sections and number != p.section:
                        link(
                            p,
                            edge,
                            sections[number][0].id,
                            p.start + m.start(),
                            p.start + m.end(),
                        )
            if pattern:
                for m in pattern.finditer(p.text):
                    term = m[0] if m[0] in unique else m[0][:-1]
                    term_hits[term].append((p, m))
            for typ, kind, regex in FACTS:
                for m in list(regex.finditer(p.text))[:2]:
                    fact(p, typ, kind, m)
            if p.start < 1800:
                for m in ALIAS.finditer(p.text):
                    fact(p, "Alias", "INTRODUCES_ALIAS", m)
        for term, hits in term_hits.items():
            if len(hits) > 45:
                continue
            for p, m in hits:
                link(
                    p,
                    "USES_DEFINITION",
                    unique[term].id,
                    p.start + m.start(),
                    p.start + m.end(),
                )
        self.evidence = {
            k: (r.evidence[0].start_offset, r.evidence[0].end_offset)
            for k, r in links.items()
        }
        return Extraction(entities=list(nodes.values()), relations=list(links.values()))


async def read_graph(text, ns, *, demo=False):
    for attempt in range(5):
        try:
            return await read_once(text, ns, demo)
        except StoreError as error:
            if attempt == 4 or not (
                isinstance(error, TransientError) or "timeout" in str(error).lower()
            ):
                raise
            print("Retrying graph write", ns, attempt + 1, flush=True)
            await asyncio.sleep(2 ** (attempt + 1))


async def read_once(text, ns, demo):
    ps = chunks(text)
    extractor = ContractExtractor()
    if demo:
        graph = connect(ns, extractor)
    else:
        store = HydraDBStore(
            "bolt://127.0.0.1:17688",
            auth=("neo4j", (ROOT / "token").read_text().strip()),
        )
        graph = SelfGraph(store=store, namespace=ns, extractor=extractor, redact=False)
    async with graph as g:
        await ingest(g, text)
        rows = []
        for i in range(0, len(ps), 100):
            rows.extend(await edges(g, ns, [p.id for p in ps[i : i + 100]]))
    if not hasattr(extractor, "evidence"):
        await extractor.extract(
            SimpleNamespace(text=text, metadata={"document": "contract"})
        )
    stored = {(r["src"], r["kind"], r["dst"]) for r in rows}
    if stored != set(extractor.evidence):
        raise RuntimeError(
            f"Graph round-trip mismatch in {ns}: {len(stored)} stored, {len(extractor.evidence)} extracted"
        )
    return [
        {**r, "evidence": extractor.evidence[(r["src"], r["kind"], r["dst"])]}
        for r in rows
    ]


async def contract_graph(text, run=None):
    # Feature caches are training only. Evaluation creates a new namespace.
    key = digest(fingerprint() + text)
    path = ROOT / "graphs" / (key + ".joblib")
    if run is None and path.exists():
        return joblib.load(path)
    ns = "dt2" + (run or "train") + key[:20]
    rows = await read_graph(text, ns)
    if run is None:
        save(path, rows)
    return rows


async def warm():
    _, rank, cal, dev = split()
    start = time.monotonic()
    for i, d in enumerate(rank + cal + dev):
        rows = await contract_graph(paragraph(d)["context"])
        print(i + 1, len(rows), round(time.monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    asyncio.run(warm())
