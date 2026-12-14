"""Project confirmed excerpts and sign-offs. Read candidate approvals back via HydraDB."""

from selfgraph import EntityInput, EvidenceInput, Extraction, RelationInput

from ..graph import connect, ingest
from .projection import TOPICS, encode
from .source import canon, sha


def topics(fact):
    return {
        "grant": TOPICS,
        "consent": ("consent",),
        "restriction": ("consent",),
        "assignment": ("holder", "consent"),
    }.get(fact["role"], ("holder",))


def spec(item):
    if "action" in item:
        return encode(item), [
            ("review:" + item["id"], "DEPENDS_ON", "topic:" + item["key"])
        ]
    node = "fact:" + item["id"]
    edges = [("topic:" + item["right"] + ":" + t, "CITES", node) for t in topics(item)]
    if item["role"] in ("assignment", "grant"):
        edges.extend(
            [
                ("party:" + sha(canon(item["sender"])), item["role"].upper(), node),
                (node, "RECEIVED_BY", "party:" + sha(canon(item["recipient"]))),
            ]
        )
    if item["role"] == "consent":
        edges.append((node, "SUPPORTS", "fact:" + item["target"]))
    return item["evidence"][0]["quote"], edges


class Confirmed:
    def __init__(self, item):
        self.item = item
        self.existing = set()

    async def extract(self, document):
        text, edges = spec(self.item)
        if document.text != text:
            raise ValueError("Excerpt changed during extraction.")
        nodes = {n for a, _, b in edges for n in (a, b)}
        entities = [
            EntityInput(id=n, type=n.split(":")[0].title(), name=n)
            for n in sorted(nodes - self.existing)
        ]
        proof = EvidenceInput(
            source_id=document.metadata["document"],
            quote=text,
            start_offset=0,
            end_offset=len(text),
        )
        props = {
            "ref": self.item["id"],
            "document": self.item.get("source", "review"),
            "offset": self.item.get("start", 0),
            "effective": self.item.get("effective") or self.item.get("asof", ""),
        }
        return Extraction(
            entities=entities,
            relations=[
                RelationInput(
                    from_entity=a,
                    type=kind,
                    to_entity=b,
                    properties=props,
                    evidence=[proof],
                )
                for a, kind, b in edges
            ],
        )


async def index(namespace, item, withdraw=False, factory=connect):
    text, edges = spec(item)
    review = "action" in item
    extractor = Confirmed(item)
    async with factory(namespace, extractor) as graph:
        if not withdraw:
            # Only relations carry the new excerpt. Reusing stable endpoints
            # avoids re-attaching source-level evidence to unrelated topics.
            ids = sorted({n for a, _, b in edges for n in (a, b)})
            extractor.existing = await graph.store.nodes_exist(namespace, "Entity", ids)
            await ingest(graph, text, "desk-" + item["id"])
        node = ("review:" if review else "fact:") + item["id"]
        walk = await graph.neighbors(
            node,
            depth=1 if review else 2,
            direction="out" if review else "in",
            types=["DEPENDS_ON", "CITES"],
            limit=5000,
        )
        found = {
            (r.from_entity, r.type, r.to_entity)
            for r in walk.relations
            if r.properties.get("ref") == item["id"]
        }
        expected = {e for e in edges if e[1] in ("DEPENDS_ON", "CITES")}
        if not expected <= found or getattr(walk, "truncated", False):
            raise ValueError("Incomplete graph projection. The change was not saved.")
        keys = {a for a, kind, _ in expected if kind == "CITES"}
        return {
            r.from_entity.removeprefix("review:")
            for r in walk.relations
            if r.type == "DEPENDS_ON"
            and r.to_entity in keys
            and r.from_entity == "review:" + r.properties.get("ref", "")
        }
