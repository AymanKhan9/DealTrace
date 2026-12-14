"""A curated SEC case. Notes are human transcriptions, never presented as quotes."""

import re

from selfgraph import EntityInput, EvidenceInput, Extraction, RelationInput

from .corpus import original
from .graph import connect, digest, ingest, passages, walk

BASE = "https://www.sec.gov/Archives/edgar/data/"
URLS = {
    "license": BASE + "1175680/000119312520004683/d855842dex105.htm",
    "assignment": BASE + "1716324/000147793222000165/rgmp_ex101.htm",
    "filing": BASE + "1716324/000147793222000165/rgmp_8k.htm",
}
# Structured review notes based on the linked filings. First transfer date
# is the date recited in the later exhibit, not independently confirmed.
NOTES = {
    "license": "2019-12-17 | CytoDyn Inc. granted a license to Vyera Pharmaceuticals, LLC | §2.1(a)",
    "assignment": """2020-10-29 | Vyera Pharmaceuticals, LLC assigned the license to SevenScore Pharmaceuticals, LLC | Third recital
2021-12-23 | SevenScore Pharmaceuticals, LLC assigned the license to Regnum Corp. | Preamble and §A.1–2""",
    "filing": "2022-01-03 | Regnum Corp. reported entering into the assignment | Item 1.01",
}
AVAILABLE = {
    "license": "2020-01-09",
    "assignment": "2022-01-07",
    "filing": "2022-01-07",
}


class EventExtractor:
    async def extract(self, document):
        source = document.metadata["document"]
        entities = {}
        relations = []

        def entity(name):
            key = "company:" + name.split()[0].lower()
            entities[key] = EntityInput(id=key, type="Company", name=name)
            return key

        for line in document.text.splitlines():
            when, statement, section = line.split(" | ")
            if "reported entering" in statement:
                a, b = entity(statement.split(" reported")[0]), "filing:report"
                entities[b] = EntityInput(id=b, type="Filing", name="Regnum 8-K")
                kind = "REPORTED_IN"
            else:
                before, after = re.split(
                    " (?:granted a license|assigned the license) to ", statement
                )
                a, b = entity(before), entity(after)
                kind = "GRANTED" if "granted" in statement else "ASSIGNED"
            start = document.text.index(line)
            relations.append(
                RelationInput(
                    from_entity=a,
                    type=kind,
                    to_entity=b,
                    properties={
                        "when": when,
                        "available": AVAILABLE[source],
                        "section": section,
                        "source": source,
                        "note": statement,
                    },
                    evidence=[
                        EvidenceInput(
                            source_id=source,
                            quote=line,
                            start_offset=start,
                            end_offset=start + len(line),
                        )
                    ],
                )
            )
        return Extraction(entities=list(entities.values()), relations=relations)


async def timeline():
    ns = "events" + digest(str(NOTES) + str(AVAILABLE))[:16]
    async with connect(ns, EventExtractor()) as g:
        for source, text in NOTES.items():
            await ingest(g, text, source)
        result = await g.neighbors("company:cytodyn", depth=4, direction="out")
        names = {n.entity.id: n.entity.name for n in result.neighbors}
        # Reverse walks identify earlier licensees affected by each assignment.
        predecessors = {}
        for r in result.relations:
            if r.type == "ASSIGNED":
                impact = await g.neighbors(
                    r.to_entity, depth=3, direction="in", types=["ASSIGNED"]
                )
                predecessors[r.to_entity] = [n.entity.name for n in impact.neighbors]
        return sorted(
            [
                {
                    **r.properties,
                    "predecessors": predecessors.get(r.to_entity, []),
                    "src": r.from_entity,
                    "dst": r.to_entity,
                    "name": names[r.to_entity],
                }
                for r in result.relations
            ],
            key=lambda e: e["when"],
        )


def snapshot(events, effective, cutoff):
    chain = []
    current = "company:cytodyn"
    report = None
    for event in events:
        if event["available"] > cutoff or event["src"] != current:
            continue
        if event["source"] == "filing":
            report = event
        elif event["when"] <= effective:
            chain.append(event)
            current = event["dst"]
    return {
        "chain": chain,
        "report": report,
        "holder": chain[-1]["name"] if chain else None,
        "verified": bool(
            chain
            and chain[-1]["dst"] == "company:regnum"
            and cutoff >= AVAILABLE["assignment"]
        ),
    }


LABELS = {
    "14.6": "Assignment",
    "1.19": "Change of Control",
    "2.6": "Competitive Products",
    "1.27": "Competitive Product",
    "11.2": "Unilateral Termination by Vyera",
    "2.1": "Grant of Licenses",
    "1.49": "Field",
    "1.104": "Territory",
    "1.70": "Licensed Product",
}


def sections(ps):
    out = {}
    for p in ps:
        if not p.section:
            continue
        meta = out.setdefault(
            p.section,
            {
                "start": p.start,
                "text": "",
                "label": LABELS.get(p.section, p.text.split("\n")[0][:68]),
            },
        )
        meta["text"] += p.text
    return out


async def build_case():
    text = original()
    ns = "license2" + digest(text)[:16]
    ps = passages(text)
    async with connect(ns) as g:
        await ingest(g, text)
        seeds = [p.id for p in ps if p.section == "14.6"]
        paths = await walk(g, ns, seeds)
        # Walk all parts of the referenced long clause to its termination option.
        if any(p.id in paths and p.section == "2.6" for p in ps):
            downstream = await walk(g, ns, [p.id for p in ps if p.section == "2.6"], 1)
            for key, path in downstream.items():
                if key not in paths and path:
                    paths[key] = path
        by_id = {p.id: p.section for p in ps}
        refs = {}
        for key, path in paths.items():
            section = by_id[key]
            if section not in refs:
                refs[section] = [
                    {
                        "start": by_id[r["src"]],
                        "end": by_id[r["dst"]],
                        "kind": r["kind"],
                    }
                    for r in path
                ]
        for edge in refs.get("11.2", [])[:1]:
            if edge["start"] == "2.6":
                refs["11.2"] = refs["2.6"] + refs["11.2"]
        terms = await walk(g, ns, [p.id for p in ps if p.section == "2.1"])
        for key, path in terms.items():
            if by_id[key] in ("1.49", "1.70", "1.104"):
                refs[by_id[key]] = [
                    {
                        "start": by_id[r["src"]],
                        "end": by_id[r["dst"]],
                        "kind": r["kind"],
                    }
                    for r in path
                ]
    docs = sections(ps)
    review = [s for s in ["14.6", "1.19", "2.6", "1.27", "11.2"] if s in refs]
    return {
        "events": await timeline(),
        "sections": docs,
        "urls": URLS,
        "review": review,
        "paths": refs,
        "redacted": "1.27" in refs and "[***]" in docs["1.27"]["text"],
        "sha": digest(text),
    }
