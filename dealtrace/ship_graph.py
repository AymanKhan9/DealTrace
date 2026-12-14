"""Fixed-query Ship BYOG adapter for DealTrace's public case graph only."""

import argparse
import asyncio
import json
import os
import time
from pathlib import Path

import httpx

from .ship_case import PublicGraph, compile_public

PUBLIC_REVISION = "1c679cb90ad0a489426be804d777bcc5b8953a85501c915eded4b3c836b496ee"
NODES = "UNWIND $rows AS row MERGE (n {id: row.id}) SET n:DealItem, n.ref = row.key, n.title = row.name"
EDGES = (
    "UNWIND $rows AS row MATCH (a:DealItem {id: row.src}), (b:DealItem {id: row.dst}) "
    "MERGE (a)-[r:DEAL_LINK {id: row.id}]->(b) SET r.kind = row.kind, r.evidence = row.evidence"
)
READ = (
    "MATCH (a:DealItem)-[r:DEAL_LINK]->(b:DealItem) "
    "RETURN a.id AS src, a.ref AS origin, a.title AS sender, b.id AS dst, "
    "b.ref AS target, b.title AS recipient, r.kind AS kind, r.evidence AS evidence LIMIT 64"
)
HOPS = (
    "MATCH (a:DealItem {id: $root})-[r:DEAL_LINK]->(b:DealItem)-[s:DEAL_LINK]->(c:DealItem) "
    "RETURN a.ref AS origin, b.ref AS via, c.ref AS target, "
    "r.kind AS first_kind, s.kind AS second_kind, r.evidence AS first_source, s.evidence AS second_source LIMIT 64"
)


class ShipError(RuntimeError):
    pass


def credentials():
    key = os.getenv("HYDRADB_API_KEY", "").strip()
    if not key:
        try:
            key = (Path.home() / ".config/dealtrace/ship.key").read_text().strip()
        except OSError:
            raise ShipError("Ship key unavailable") from None
    if not key or not key.isascii() or not key.isprintable():
        raise ShipError("Invalid Ship key")
    return key


def endpoint(key, transport=None):
    return httpx.AsyncClient(
        base_url="https://api.hydradb.com",
        headers={"Authorization": "Bearer " + key, "API-Version": "2"},
        timeout=25,
        follow_redirects=False,
        trust_env=False,
        transport=transport,
    )


class Ship:
    def __init__(self, client, database):
        self.client = client
        self.database = database
        self.timings = []

    async def call(self, path, *, body=None):
        started = time.monotonic()
        try:
            if body is None:
                r = await self.client.get(path, params={"database": self.database})
            else:
                r = await self.client.post(path, json=body)
            self.timings.append(round(1000 * (time.monotonic() - started), 1))
            if r.status_code != 200:
                raise ShipError(f"Ship {path} returned HTTP {r.status_code}")
            packet = r.json()
        except (ValueError, httpx.HTTPError):
            raise ShipError(
                f"Ship {path} failed. Check connectivity and response format."
            ) from None
        if (
            not isinstance(packet, dict)
            or packet.get("success") is not True
            or "data" not in packet
        ):
            raise ShipError("Ship did not confirm success")
        return packet["data"]

    async def status(self):
        status = await self.call("/databases/status")
        if (
            not isinstance(status, dict)
            or not isinstance(status.get("infra"), dict)
            or status["infra"].get("ready_for_ingestion") is not True
        ):
            raise ShipError("Ship database is not ready")
        info = await self.call("/byog/collections")
        if (
            not isinstance(info, dict)
            or not isinstance(info.get("collections"), list)
            or not all(isinstance(c, str) for c in info["collections"])
        ):
            raise ShipError("Cannot confirm graph collection list")
        return info["collections"]

    async def _query(self, g, statement, **params):
        result = await self.call(
            "/byog/query",
            body={
                "database": self.database,
                "collection": g.collection,
                "query": statement,
                "params": params,
            },
        )
        if not isinstance(result, list) or not all(
            isinstance(row, dict) for row in result
        ):
            raise ShipError("Unexpected graph row format")
        return result

    async def seed(self, g: PublicGraph):
        if g.revision != PUBLIC_REVISION:
            raise ShipError("Refusing to write an unapproved public graph revision")
        if g.collection in await self.status():
            return "already present · read only"
        await self._query(g, NODES, rows=g.nodes)
        await self._query(
            g, EDGES, rows=[{"id": i, **row} for i, row in enumerate(g.edges, 1)]
        )
        return "created"

    async def read(self, g):
        rows = await self._query(g, READ)
        return verify_graph(g, rows)

    async def verify_paths(self, g):
        results = []
        for key in ("section:14.6", "company:vyera"):
            root = next(n["id"] for n in g.nodes if n["key"] == key)
            rows = await self._query(g, HOPS, root=root)
            expected = expected_paths(g, root)
            if not expected or sorted(map(canonical, rows)) != sorted(
                map(canonical, expected)
            ):
                raise ShipError("Hosted two-hop path or source mismatch")
            results.extend(rows)
        return results


def canonical(obj):
    return json.dumps(obj, sort_keys=True)


def expected_paths(g, root):
    names = {n["id"]: n["key"] for n in g.nodes}
    return [
        {
            "origin": names[root],
            "via": names[r["dst"]],
            "target": names[s["dst"]],
            "first_kind": r["kind"],
            "second_kind": s["kind"],
            "first_source": r["evidence"],
            "second_source": s["evidence"],
        }
        for r in g.edges
        if r["src"] == root
        for s in g.edges
        if r["dst"] == s["src"]
    ]


def verify_graph(g, rows):
    edges = []
    nodes = set()
    try:
        for row in rows:
            nodes.add((row["src"], row["origin"], row["sender"]))
            nodes.add((row["dst"], row["target"], row["recipient"]))
            edges.append({k: row[k] for k in ("src", "dst", "kind", "evidence")})
        if nodes != {(n["id"], n["key"], n["name"]) for n in g.nodes}:
            raise ShipError("Hosted node mismatch")
        return g.case(edges)
    except (KeyError, ValueError, TypeError):
        raise ShipError("Hosted edge or provenance mismatch") from None


async def run(action="read", transport=None):
    async with endpoint(credentials(), transport) as client:
        ship = Ship(client, os.getenv("HYDRADB_DATABASE", "default-tenant"))
        if action == "status":
            await ship.status()
            return None, {"database_ready": True, "graph_collections_readable": True}
        g = await compile_public()
        phase = await ship.seed(g) if action == "seed" else "read only"
        case = await ship.read(g)
        paths = await ship.verify_paths(g)
        receipt = {
            "store": "ship",
            "collection": g.collection,
            "revision": g.revision,
            "operation": phase,
            "nodes": len(g.nodes),
            "edges": len(g.edges),
            "two_hop_paths": len(paths),
            "request_ms": ship.timings,
        }
        return case, receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["status", "seed", "read"])
    parser.add_argument("--public-case-only", action="store_true")
    args = parser.parse_args()
    if args.action == "seed" and not args.public_case_only:
        parser.error("Seeding requires --public-case-only")
    try:
        _, report = asyncio.run(run(args.action))
    except ShipError as exc:
        raise SystemExit(str(exc)) from None
    print(json.dumps(report, indent=2))
