import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from dealtrace import api
from dealtrace import ship_graph as ship


@pytest.fixture(scope="module")
def graph():
    g = asyncio.run(ship.compile_public())
    assert g.revision == ship.PUBLIC_REVISION
    assert (len(g.nodes), len(g.edges)) == (17, 18)
    return g


def hosted_rows(g):
    nodes = {n["id"]: n for n in g.nodes}
    return [
        dict(
            e,
            origin=nodes[e["src"]]["key"],
            sender=nodes[e["src"]]["name"],
            target=nodes[e["dst"]]["key"],
            recipient=nodes[e["dst"]]["name"],
        )
        for e in reversed(g.edges)
    ]


@pytest.fixture
def tenant(monkeypatch, graph):
    calls = []
    collections = []

    async def compile_fixture():
        return graph

    monkeypatch.setattr(ship, "compile_public", compile_fixture)
    monkeypatch.setenv("HYDRADB_API_KEY", "unit-test-only")
    monkeypatch.setenv("HYDRADB_DATABASE", "unit-test")

    def server(request):
        assert request.url.host == "api.hydradb.com"
        assert request.headers["authorization"] == "Bearer unit-test-only"
        if request.url.path == "/databases/status":
            data = {"infra": {"ready_for_ingestion": True}}
        elif request.url.path == "/byog/collections":
            data = {"collections": collections}
        else:
            assert request.url.path == "/byog/query"
            body = json.loads(request.content)
            assert body["database"] == "unit-test"
            assert body["collection"] == graph.collection
            q = body["query"]
            calls.append(q)
            params = body["params"]
            if q == ship.NODES:
                assert params["rows"] == graph.nodes
                collections.append(graph.collection)
                data = []
            elif q == ship.EDGES:
                assert params["rows"] == [
                    dict(e, id=i) for i, e in enumerate(graph.edges, 1)
                ]
                data = []
            elif q == ship.READ:
                data = hosted_rows(graph)
            else:
                assert q == ship.HOPS
                data = ship.expected_paths(graph, params["root"])
        return httpx.Response(200, json={"success": True, "data": data})

    return calls, httpx.MockTransport(server)


def test_public_seed_once_and_verify(graph, tenant):
    calls, transport = tenant
    case, receipt = asyncio.run(ship.run("seed", transport))
    assert case == graph.case(graph.edges)
    assert receipt["two_hop_paths"] == 11
    assert calls == [ship.NODES, ship.EDGES, ship.READ, ship.HOPS, ship.HOPS]
    calls.clear()
    asyncio.run(ship.run("seed", transport))
    assert calls == [ship.READ, ship.HOPS, ship.HOPS]


def test_unknown_revision_cannot_write(graph):
    with pytest.raises(ship.ShipError, match="unapproved"):
        asyncio.run(
            ship.Ship(None, "test").seed(replace(graph, text=graph.text + " changed"))
        )


@pytest.mark.parametrize("field", ["sender", "kind", "evidence"])
def test_corrupted_graph(graph, field):
    rows = hosted_rows(graph)
    rows[0][field] = "altered"
    with pytest.raises(ship.ShipError):
        ship.verify_graph(graph, rows)


def test_missing_hops(graph, tenant):
    def truncated(request):
        body = json.loads(request.content)
        if body["query"] == ship.READ:
            rows = hosted_rows(graph)
        else:
            rows = ship.expected_paths(graph, body["params"]["root"])[:-1]
        return httpx.Response(200, json={"success": True, "data": rows})

    with pytest.raises(ship.ShipError, match="two-hop"):
        asyncio.run(ship.run("read", httpx.MockTransport(truncated)))


def test_wrong_store_fails_closed(monkeypatch):
    monkeypatch.setenv("DEALTRACE_GRAPH", "unrecognized")
    with pytest.raises(RuntimeError, match="DEALTRACE_GRAPH"), TestClient(api.app):
        pass


def test_no_echo_of_service_errors(tenant):
    transport = httpx.MockTransport(
        lambda r: httpx.Response(403, text=r.headers["authorization"])
    )
    with pytest.raises(ship.ShipError, match="403") as caught:
        asyncio.run(ship.run("status", transport))
    assert "unit-test-only" not in str(caught.value)


def test_preview_has_no_write_routes_or_background_reads(tenant, monkeypatch):
    calls, transport = tenant
    run = ship.run
    monkeypatch.setattr(ship, "run", lambda action: run(action, transport))
    monkeypatch.setenv("DEALTRACE_GRAPH", "ship")
    with TestClient(api.app) as client:
        case = client.get("/api/case").json()
        assert case["graph_store"]["store"] == "ship" and not case["inbox_store"]
        assert (
            case["holder"] != client.get("/api/case?cutoff=2019-01-01").json()["holder"]
        )
        for route in ("/api/inbox/index", "/api/trace"):
            assert client.post(route, json={}).status_code == 403
    assert calls == [ship.READ, ship.HOPS, ship.HOPS]
