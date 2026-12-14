"""Source-only temporal index. Dates are uncertain ranges of calendar months."""

import itertools
import re
from collections import defaultdict
from pathlib import Path

from selfgraph import (
    EntityInput,
    EvidenceInput,
    Extraction,
    HydraDBStore,
    RelationInput,
    SelfGraph,
)

from dealtrace.graph import digest, edges, ingest

from .source import passages

MONTHS = [
    "jan",
    "feb",
    "mar",
    "apr",
    "may",
    "jun",
    "jul",
    "aug",
    "sep",
    "oct",
    "nov",
    "dec",
]
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?\s+"
YEAR = r"(?<!\d)(?:1\d{3}|20\d{2})(?!\d)"
STAMP = re.compile(rf"\b({MONTH})?({YEAR})(s?)\b", re.IGNORECASE)
GAP = re.compile(
    rf"\s*(?:[-–—/]|to\b|until\b|through\b|and\b)\s*(?:\d{{1,2}}\s+)?({MONTH})?({YEAR}|\d{{2}}\b|present|current|\?)",
    re.IGNORECASE,
)
NAME = re.compile(r"\b[A-Z][a-z]{3,}(?:\s+[A-Z][a-z]{2,})+\b")


def month(year, m):
    return year * 12 + (MONTHS.index(m[:3].lower()) if m else 0)


def dates(text):
    skip = -1
    for m in STAMP.finditer(text):
        if m.start() < skip:
            continue
        y = int(m[2])
        start = month(y, m[1])
        end = start + (0 if m[1] else 119 if m[3] else 11)
        a, b = m.span()
        prefix = text[max(0, a - 18) : a].lower()
        pair = GAP.match(text, b)
        kind = "AT"
        if pair and ("and" not in pair[0].lower() or "between" in prefix):
            second = pair[2]
            if second.isdigit():
                z = int(second)
                if len(second) == 2:
                    z += y // 100 * 100 + 100 * (z < y % 100)
                stop = month(z, pair[1]) + (0 if pair[1] else 11)
                if start <= stop:
                    end = stop
                    kind = "RANGE"
            elif second == "?":
                kind = "OPEN_START"
            else:
                end, kind = 36000, "SINCE"
            if kind != "AT":
                b = skip = pair.end()
        elif re.search(r"(?:since|from)\s*$", prefix):
            kind = "OPEN_START"
            if "since" in prefix:
                end, kind = 36000, "SINCE"
        elif re.search(r"(?:until|through|\?\s*[-–—])\s*$", prefix):
            kind = "OPEN_END"
        yield start, end, kind, a, b


def query_time(q):
    stamps = list(dates(q))
    if not stamps:
        return None
    start, end, _, a, _b = stamps[-1]
    cue = q[max(0, a - 20) : a].lower()
    if len(stamps) > 1 and re.search(r"\b(?:and|to)\b", cue):
        start = min(start, stamps[-2][0])
    if end - start == 11:
        if "early" in cue:
            end = start + 3
        elif "late" in cue:
            start = end - 3
    if "before" in cue or "prior to" in cue:
        start = end = start - 1
    if "after" in cue:
        start = end = end + 1
    return start, end


def pid(i):
    return f"event:e{i}"


def extract(text):
    spans = passages(text)
    nodes = {}
    links = {}
    dated = set()
    names = defaultdict(list)
    header = None

    def link(i, k, dst, a, b):
        links.setdefault((pid(i), k, dst), (a, b))

    for i, (a, b) in enumerate(spans):
        raw = text[a:b]
        nodes[pid(i)] = ("Event", f"Event at {a}", a, b)
        if raw.lstrip().startswith("-"):
            if header is not None:
                link(i, "LIST_HEADER", pid(header), a, b)
        else:
            header = i
        for name in NAME.finditer(raw):
            names[name[0]].append((i, a + name.start(), a + name.end()))
        for lo, hi, k, s, e in dates(raw):
            key = f"period:t{lo}x{hi}"
            nodes.setdefault(key, ("Period", f"Months {lo} through {hi}", a + s, a + e))
            link(i, k, key, a + s, a + e)
            dated.add(i)
    for i, (a, b) in enumerate(spans):
        before = next((j for j in range(i - 1, max(-1, i - 7), -1) if j in dated), None)
        after = next(
            (j for j in range(i + 1, min(len(spans), i + 7)) if j in dated), None
        )
        for kind, j in [("PREVIOUS_DATED", before), ("NEXT_DATED", after)]:
            if j is not None:
                link(i, kind, pid(j), a, b)
    for found in names.values():
        if 2 <= len(found) <= 8:
            for (i, a, b), (j, c, d) in itertools.pairwise(found):
                if i != j:
                    link(i, "SAME_NAME", pid(j), a, b)
                    link(j, "SAME_NAME", pid(i), c, d)
    return nodes, links


class TimelineExtractor:
    async def extract(self, document):
        nodes, links = extract(document.text)
        return Extraction(
            entities=[
                EntityInput(
                    id=uid, type=typ, name=name, properties={"start": a, "end": b}
                )
                for uid, (typ, name, a, b) in nodes.items()
            ],
            relations=[
                RelationInput(
                    from_entity=i,
                    type=k,
                    to_entity=j,
                    evidence=[
                        EvidenceInput(
                            source_id=document.metadata["document"],
                            quote=document.text[a:b],
                            start_offset=a,
                            end_offset=b,
                        )
                    ],
                )
                for (i, k, j), (a, b) in links.items()
            ],
        )


def projection(links):
    return [
        {"src": i, "kind": k, "dst": j, "evidence": [a, b]}
        for (i, k, j), (a, b) in sorted(links.items())
    ]


async def load_graph(text, ns):
    store = HydraDBStore(
        "bolt://127.0.0.1:17688",
        auth=("neo4j", Path(".cache/v2/token").read_text().strip()),
    )
    graph = SelfGraph(
        store=store, namespace=ns, extractor=TimelineExtractor(), redact=False
    )
    async with graph as g:
        await ingest(g, text, source="time" + digest(text)[:20])
        found = {}
        _, expected = extract(text)
        ids = [pid(i) for i in range(len(passages(text)))]
        for offset in range(0, len(ids), 64):
            for r in await edges(g, ns, ids[offset : offset + 64]):
                key = (r["src"], r["kind"], r["dst"])
                found[key] = expected[key]
        if found != expected:
            raise ValueError("Incomplete HydraDB temporal projection")
        return projection(found)
