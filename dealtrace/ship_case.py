"""Public-only case projection. No uploads, browser state or benchmark inputs."""

import json
from dataclasses import dataclass

from selfgraph import SelfGraph
from selfgraph.stores.sqlite import SQLiteStore

from .case import NOTES, URLS, EventExtractor, sections
from .corpus import original
from .graph import LegalExtractor, digest, ingest, passages


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class PublicGraph:
    text: str
    nodes: list[dict]
    edges: list[dict]

    @property
    def revision(self):
        return digest(encode([digest(self.text), self.nodes, self.edges]))

    @property
    def collection(self):
        return "dealtrace_ship_public_v1_" + self.revision[:16]

    def case(self, rows):
        """Hydrate only an exact readback, including endpoints, types and source provenance."""
        if sorted(map(encode, rows)) != sorted(map(encode, self.edges)):
            raise ValueError("Public graph readback mismatch")
        keys = {row["id"]: row["key"] for row in self.nodes}
        names = {row["id"]: row["name"] for row in self.nodes}
        events = []
        links = []
        via = set()
        for row in rows:
            a, b = keys[row["src"]], keys[row["dst"]]
            meta = json.loads(row["evidence"])
            if a.startswith("section:"):
                if meta["via"]:
                    via.add((a[8:], b[8:]))
                links.append({"start": a[8:], "end": b[8:], "kind": row["kind"]})
            else:
                events.append(
                    {
                        **meta,
                        "src": a,
                        "dst": b,
                        "name": names[row["dst"]],
                        "predecessors": [],
                    }
                )
        events.sort(key=lambda e: e["when"])
        for n, event in enumerate(events):
            if event["source"] == "assignment":
                event["predecessors"] = [e["name"] for e in reversed(events[:n])]
        refs = {"14.6": []}
        for edge in links:
            if edge["start"] in {"14.6", "2.1"}:
                refs[edge["end"]] = [edge]
        for edge in links:
            if edge["start"] == "2.6" and edge["end"] not in refs:
                # The local projection carries the full path for clauses reached
                # from the initial walk and for the termination alternative.
                refs[edge["end"]] = (
                    [*refs["2.6"]] if (edge["start"], edge["end"]) in via else []
                ) + [edge]
        docs = sections(passages(self.text))
        return {
            "events": events,
            "sections": docs,
            "urls": URLS,
            "review": [s for s in ["14.6", "1.19", "2.6", "1.27", "11.2"] if s in refs],
            "paths": refs,
            "redacted": "[***]" in docs["1.27"]["text"],
            "sha": digest(self.text),
        }


class _PublicExtractor:
    def __init__(self):
        self.output = {}

    async def extract(self, document):
        key = document.metadata["document"]
        extractor = LegalExtractor() if key == "contract" else EventExtractor()
        result = await extractor.extract(document)
        self.output[key] = result
        return result


async def compile_public():
    """Run the app's SelfGraph extractors offline and retain only the public case paths."""
    text = original()
    source_hash = digest(text)
    extractor = _PublicExtractor()
    async with SelfGraph(
        store=SQLiteStore(":memory:"),
        namespace="dealtrace_public",
        extractor=extractor,
        redact=False,
    ) as graph:
        for name, body in {**NOTES, "contract": text}.items():
            await ingest(graph, body, name)
    labels = {}
    edges = {}
    for source in NOTES:
        result = extractor.output[source]
        labels.update({n.id: n.name for n in result.entities})
        for r in result.relations:
            edges[r.from_entity, r.to_entity] = (r.type, dict(r.properties))
    ps = passages(text)
    by_id = {p.id: p for p in ps}
    relations = extractor.output["contract"].relations
    seeds = {
        r.to_entity
        for r in relations
        if by_id[r.from_entity].section == "14.6"
        and by_id[r.to_entity].section == "2.6"
    }
    for r in relations:
        start, end = by_id[r.from_entity].section, by_id[r.to_entity].section
        if not end or start == end or start not in {"14.6", "2.1", "2.6"}:
            continue
        if start == "2.1" and end not in {"1.49", "1.70", "1.104"}:
            continue
        if r.type not in {"USES_DEFINITION", "REFERENCES"}:
            continue
        key = ("section:" + start, "section:" + end)
        for k, s in zip(key, (start, end), strict=True):
            labels[k] = "§" + s
        ev = r.evidence[0]
        if text[ev.start_offset : ev.end_offset] != ev.quote:
            raise ValueError("Public evidence offset mismatch")
        meta = {
            "source": "license",
            "sha": source_hash,
            "start": ev.start_offset,
            "end": ev.end_offset,
            "quote": ev.quote,
            "via": r.from_entity in seeds or end == "11.2",
        }
        if key not in edges or (meta["via"] and not edges[key][1]["via"]):
            edges[key] = (r.type, meta)
    keys = {k: i for i, k in enumerate(sorted(labels), 1)}
    nodes = [{"id": i, "key": k, "name": labels[k]} for k, i in keys.items()]
    rows = [
        {"src": keys[a], "dst": keys[b], "kind": kind, "evidence": encode(meta)}
        for (a, b), (kind, meta) in sorted(edges.items())
    ]
    if len(nodes) > 32 or len(rows) > 32 or len(encode(rows).encode()) > 16000:
        raise ValueError("Projection exceeds the public test budget")
    return PublicGraph(text, nodes, rows)
