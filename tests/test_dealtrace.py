import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from dealtrace.api import app
from dealtrace.evaluate import prepare
from dealtrace.graph import connect, digest, ingest, passages, structure, walk
from dealtrace.reader import extract
from dealtrace.retrieve import ARMS, candidates
from dealtrace.score import complete, sweep

TEXT = '1.1 "Product" means the licensed compound.\n2.1 Assignment. See Section 3.2.\n3.2 Returns. The Product must be returned.'


def test_partition_and_provenance():
    t = TEXT + " repeated." * 400
    ps = passages(t)
    assert "".join(p.text for p in ps) == t
    assert all(p.text == t[p.start : p.end] and 0 < len(p.text) <= 800 for p in ps)
    refs = [(p.section, k, d.section, t[i:j]) for p, k, d, i, j in structure(ps)]
    assert ("2.1", "REFERENCES", "3.2", "Section 3.2") in refs
    assert ("3.2", "USES_DEFINITION", "1.1", "Product") in refs
    assert any(k == "CONTINUES" for _, k, _, _ in refs)


def test_offset():
    t = "New York offices. The laws of New York apply without limitation."
    name, offset = extract(passages(t)[0], "Governing Law")
    assert t[offset : offset + len(name)] == name
    assert offset == t.rindex("New York")


def test_full_span_coverage():
    gold = [{"answer_start": 5, "text": "abcde"}]
    assert complete(gold, [{"start": 3, "end": 7}, {"start": 7, "end": 11}])
    assert not complete(gold, [{"start": 3, "end": 7}, {"start": 8, "end": 11}])


def test_duplicate_scores():
    rows = [
        {
            "gold": [{"text": "correct"}],
            "id": "q",
            "arms": {
                "dense": {
                    "hits": [
                        {"text": "correct", "probability": 1},
                        {"text": "correct", "probability": 0},
                    ]
                }
            },
        }
    ]
    assert sweep(rows, "dense") == {"aupr": 0, "p80": 0}


def test_equal_pools():
    ps = passages("".join(f"{i}. Title.\n" for i in range(50)))
    order = list(range(50))
    routes = {p.id: [{"kind": "REFERENCES"}] for p in ps[29:]}
    for arm in ARMS[1:]:
        pool = candidates(arm, ps, order, routes)
        assert len(set(pool)) == len(pool) == 24
        assert pool[:16] == order[:16]
        if arm == "hybrid":
            assert pool == order[:24]
        if arm == "graph":
            assert pool[-8:] == order[29:37]


def test_resume(tmp_path):
    folder = tmp_path / "dev"
    meta = {
        "started": 1,
        "contracts": 1,
        "code": "a",
        "versions": {},
        "data_sha256": "a",
    }
    prepare(folder, meta)
    log = folder / "traces.jsonl"
    log.write_text(
        json.dumps({"id": "ok", "index_ms": 2, "graph_ms": 4}) + '\n{"broken'
    )
    _, done = prepare(folder, meta)
    assert done == {"ok": (2, 4)}
    assert log.read_bytes().endswith(b"\n")
    with pytest.raises(RuntimeError):
        prepare(folder, dict(meta, code="b"))


def test_real_hydra_isolation_and_continuations():
    async def check():
        text = TEXT + " test." * 220
        ps = passages(text)
        key = "check" + digest(text)[:12]
        async with connect(key) as g:
            await ingest(g, text)
            await ingest(g, text)
            paths = await walk(g, key, [ps[1].id])
            assert [r["kind"] for r in paths[ps[0].id]] == [
                "REFERENCES",
                "USES_DEFINITION",
            ]
            assert ps[3].id in paths
            assert ps[3].id not in await walk(g, key, [ps[1].id], continuations=False)
            assert len(await walk(g, key + "empty", [ps[1].id])) == 1

    asyncio.run(check())


def test_case_and_upload():
    with TestClient(app) as client:
        data = client.get("/api/case").json()
        assert data["verified"] and data["holder"] == "Regnum Corp."
        assert "Vyera Pharmaceuticals, LLC" in data["chain"][-1]["predecessors"]
        assert data["report"]["when"] == "2022-01-03"
        assert data["redacted"] and [r["end"] for r in data["paths"]["1.27"]] == [
            "2.6",
            "1.27",
        ]
        assert "one hundred eighty" in data["sections"]["11.2"]["text"]
        assert client.get("/api/case?cutoff=2019-12-20").json()["holder"] is None
        before = client.get("/api/case?cutoff=2021-12-31").json()
        assert (
            before["holder"].startswith("Vyera")
            and not before["verified"]
            and not before["report"]
        )
        recital = client.get("/api/case?effective=2021-12-22").json()
        assert recital["holder"].startswith("SevenScore") and not recital["verified"]
        assert client.get("/api/case?effective=2021-12-23").json()["verified"]
        assert (
            client.post("/api/trace", json={"text": TEXT, "section": "9"}).status_code
            == 404
        )
        res = client.post("/api/trace", json={"text": TEXT, "section": "2.1"}).json()
        assert {r["section"] for r in res} == {"1.1", "2.1", "3.2"}


def test_generative_prompt_excludes_labels_and_path():
    from dealtrace.generate import messages

    prompts = messages(
        "Which term?",
        "beforePUBLICafter",
        [
            {
                "start": 6,
                "end": 12,
                "path": ["hidden"],
                "probability": 0.9,
                "text": "private",
            }
        ],
    )
    assert prompts[-1]["content"] == "Which term?\nPassage 1: PUBLIC"


def test_generation_masks_excerpts_and_preserves_timing():
    import httpx

    from dealtrace.generate import decide

    def respond(request):
        assert json.loads(request.content)["temperature"] == 0
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "01"}}],
                "usage": {"total_tokens": 14},
            },
        )

    run = {"hits": [{"start": 0, "end": 3}, {"start": 3, "end": 6}], "ms": 123}
    with httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(respond)
    ) as client:
        result = decide(client, "Which term?", "abctwo", run)
    assert [h["probability"] for h in result["hits"]] == [0, 1]
    assert result["ms"] >= 123
