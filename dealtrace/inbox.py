"""Build an immutable, analyst-confirmed graph snapshot of the public inbox."""

import json
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from selfgraph import EntityInput, EvidenceInput, Extraction, RelationInput

from .case import NOTES, EventExtractor
from .graph import connect, digest, ingest


def canonical(value):
    return " ".join(re.sub("[.,]", "", value.lower()).split())


def company(value):
    name = canonical(value)
    for key, full in (
        ("cytodyn", "cytodyn inc"),
        ("vyera", "vyera pharmaceuticals llc"),
        ("sevenscore", "sevenscore pharmaceuticals llc"),
        ("regnum", "regnum corp"),
    ):
        if name in (key, full):
            return "company:" + key
    return "company:" + digest(name)[:32]


class Transfer(BaseModel):
    id: str = Field(pattern=r"^doc-[0-9a-f]{64}$")
    text: str = Field(min_length=1, max_length=250000)
    title: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=10, max_length=2500)
    assignor: str = Field(alias="from", min_length=2, max_length=120)
    to: str = Field(min_length=2, max_length=120)
    effective: date
    available: date
    scope: Literal["full", "partial"]
    example: bool

    @model_validator(mode="after")
    def check_evidence(self):
        if len(self.text.encode()) > 250000 or self.id != "doc-" + digest(self.text):
            raise ValueError("Source hash or size mismatch")
        if self.quote not in self.text or company(self.assignor) == company(self.to):
            raise ValueError("Check transfer and source")
        if not all(
            canonical(v) and canonical(v) in canonical(self.quote)
            for v in (self.assignor, self.to)
        ):
            raise ValueError("Parties missing from source")
        dates = {self.effective.isoformat()}
        for pattern in ("%B", "%b"):
            for sep in (",", ""):
                for stop in ("", "."):
                    dates.add(
                        f"{self.effective.strftime(pattern)}{stop} {self.effective.day}{sep} {self.effective.year}".lower()
                    )
        if not any(d in self.quote.lower() for d in dates):
            raise ValueError("Date missing from excerpt")
        return self


class Snapshot(BaseModel):
    claims: list[Transfer] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_unique(self):
        if len({v.id for v in self.claims}) != len(self.claims):
            raise ValueError("Duplicate document")
        return self


class InboxExtractor:
    def __init__(self, claims):
        self.claims = claims

    async def extract(self, document):
        source = document.metadata["document"]
        if source in NOTES:
            return await EventExtractor().extract(document)
        d = self.claims[source]
        if document.text != d.text:
            raise ValueError("Source changed before extraction")
        start = document.text.index(d.quote)
        entities = [
            EntityInput(id=company(v), type="Company", name=v)
            for v in (d.assignor, d.to)
        ]
        return Extraction(
            entities=entities,
            relations=[
                RelationInput(
                    from_entity=entities[0].id,
                    to_entity=entities[1].id,
                    type="ASSIGNED" if d.scope == "full" else "PARTIAL_CLAIM",
                    properties={
                        "source": source,
                        "section": d.title,
                        "when": d.effective.isoformat(),
                        "available": d.available.isoformat(),
                        "example": d.example,
                        "offset": start,
                    },
                    evidence=[
                        EvidenceInput(
                            source_id=source,
                            quote=d.quote,
                            start_offset=start,
                            end_offset=start + len(d.quote),
                        )
                    ],
                )
            ],
        )


async def index_snapshot(snapshot, factory=connect):
    claims = {d.id: d for d in snapshot.claims}
    payload = [
        claims[k].model_dump(mode="json", exclude={"text"}) for k in sorted(claims)
    ]
    namespace = "inbox1" + digest(json.dumps([NOTES, payload], sort_keys=True))[:32]
    async with factory(namespace, InboxExtractor(claims)) as graph:
        for key, text in NOTES.items():
            await ingest(graph, text, key)
        for key in sorted(claims):
            await ingest(graph, claims[key].text, key)
        found = set()
        for target in {company(d.to) for d in claims.values()}:
            walk = await graph.neighbors(
                target, depth=1, direction="in", types=["ASSIGNED", "PARTIAL_CLAIM"]
            )
            for edge in walk.relations:
                props = edge.properties
                source = props.get("source")
                if source not in claims:
                    continue
                d = claims[source]
                if (
                    edge.from_entity == company(d.assignor)
                    and edge.to_entity == company(d.to)
                    and props.get("when") == d.effective.isoformat()
                    and props.get("available") == d.available.isoformat()
                    and edge.type
                    == ("ASSIGNED" if d.scope == "full" else "PARTIAL_CLAIM")
                    and props.get("offset") == d.text.index(d.quote)
                ):
                    found.add(source)
        if found != set(claims):
            raise ValueError("Stored relationships do not match the inbox")
        return {"namespace": namespace, "verified": sorted(found)}
