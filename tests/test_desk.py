import asyncio
import io
import json
import os
import sqlite3
import zipfile
from functools import partial
from pathlib import Path

import pytest
from selfgraph import SelfGraph
from selfgraph.stores.sqlite import SQLiteStore

from dealtrace.desk.graph import index
from dealtrace.desk.ledger import Busy, Claim, Review, Room, Withdrawal
from dealtrace.desk.practice import DATE, TRANSFER, seed
from dealtrace.desk.source import MAX_BYTES, Document, anchors, suggest
from dealtrace.desk.verify import bundle, verify


def rooms(root):
    def factory(namespace, extractor):
        return SelfGraph(
            store=SQLiteStore(str(root / "graph.sqlite")),
            namespace=namespace,
            extractor=extractor,
            redact=False,
        )

    return partial(
        Room,
        root,
        "practice",
        project=index
        if os.getenv("DESK_LIVE") == "1"
        else partial(index, factory=factory),
    )


def run(coro):
    return asyncio.run(coro)


def proposal(doc, role, **params):
    suggested = next(s for s in suggest(doc.text) if s["role"] == role)
    return Claim(**{**suggested, "analyst": "Pat", "source": doc.id, **params})


def confirm(ledger, doc, role="assignment", **extras):
    scope = ledger.view(DATE, DATE)["facts"][0]["right"]
    return run(ledger.confirm(proposal(doc, role, right=scope, **extras)))


def new(tmp):
    room = rooms(tmp)
    with room(0) as r:
        run(seed(r))
        return room, len(r.events)


def names(r):
    return [
        row["value"] for row in r.view(DATE, DATE)["rows"] if row["topic"] == "holder"
    ]


def test_workflow(tmp_path):
    room, rev = new(tmp_path)
    with room(rev) as r:
        state = r.view(DATE, DATE)
        assert names(r) == ["Arbor Health", "Cedar Labs"]
        assert len(state["rows"]) == 6 and all(
            row["status"] == "approved" for row in state["rows"]
        )
        doc, _ = r.document(state["docs"][1]["id"])
        f = confirm(r, doc)
        assert names(r) == ["Meridian Pharma", "Cedar Labs"]
        change = r.events[-1]["impact"]
        assert {x["key"].split(":")[1] for x in change["reopened"]} == {
            "holder",
            "consent",
        }
        assert change["parity"] and change["checked"] == 2 and change["unchanged"] == 4
        assert r.view("2026-05-14", DATE)["rows"][0]["value"] == "Arbor Health"
        assert r.view(DATE, "2026-06-24")["rows"][0]["value"] == "Arbor Health"
        row = r.view(DATE, DATE)["rows"][1]
        assert row["requests"] and row["status"] == "reopened"
        approve = Review(key=row["key"], action="approved", reviewer="Pat")
        with pytest.raises(ValueError, match="requests"):
            run(r.review(approve, DATE, DATE))
        proof = confirm(r, doc, "consent", target=f["id"])
        assert proof["consenter"] == "Northwind Bio"
        assert r.view(DATE, DATE)["rows"][1]["value"] == "1 of 1 evidenced"
        run(r.review(approve, DATE, DATE))
        assert r.view(DATE, DATE)["rows"][1]["review"]["self_reviewed"]
        with pytest.raises(ValueError, match="linked"):
            run(
                r.withdraw(
                    Withdrawal(target=f["id"], reviewer="Jamie", note="Disputed")
                )
            )
        run(
            r.withdraw(
                Withdrawal(target=proof["id"], reviewer="Jamie", note="Disputed")
            )
        )
        assert len(r.events[-1]["impact"]["reopened"]) == 1
        run(r.withdraw(Withdrawal(target=f["id"], reviewer="Jamie", note="Superseded")))
        assert names(r)[0] == "Arbor Health"
        assert r.view(DATE, DATE)["rows"][0]["status"] == "reopened"
        data = bundle(r, DATE, DATE)
        last = r.events[-1]["hash"]
        before = r.view(DATE, DATE)
    with room() as r:
        assert r.view(DATE, DATE) == before
    ok = verify(io.BytesIO(data))
    assert (
        ok["audit_head"] == last
        and ok["internally_consistent"]
        and ok["citations"] >= 6
    )
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert json.loads(archive.read("evidence.jsonl").splitlines()[-1])["withdrawn"]
        assert b"Rights review" in archive.read("index.html")
        assert b"Meridian Pharma" in archive.read("changes.csv")
        for target in (
            "index.html",
            "schedule.csv",
            "audit.jsonl",
            "sources/" + doc.id,
        ):
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as fake:
                for name in archive.namelist():
                    payload = archive.read(name)
                    fake.writestr(name, payload + (b"x" if name == target else b""))
            with pytest.raises(ValueError):
                verify(output)
    with pytest.raises(Busy), room(rev):
        pass


@pytest.mark.parametrize(
    ("sentence", "role", "expected"),
    [
        (
            "Arbor Health hereby assigns to NewCo all rights effective February 4, 2026. Executed on May 10, 2026.",
            "assignment",
            {"holder", "consent"},
        ),
        (
            "Arbor Health hereby assigns to NewCo all rights effective August 2, 2026.",
            "assignment",
            set(),
        ),
        (
            "WHEREAS Arbor Health assigned all rights to NewCo effective February 2, 2025.",
            "recital",
            {"holder"},
        ),
        (
            "Arbor Health assigns part of its rights to NewCo effective February 3, 2026.",
            "partial",
            {"holder"},
        ),
        (
            "Arbor Health shall not assign any rights without consent effective February 3, 2026.",
            "restriction",
            {"consent"},
        ),
        (
            "Arbor Health assigns to NewCo all rights effective May 15, 2026 upon closing.",
            "conditional",
            {"holder"},
        ),
        ("Unrelated company annual report.", "", set()),
    ],
)
def test_selective_reopening(tmp_path, sentence, role, expected):
    room, rev = new(tmp_path)
    with room(rev) as r:
        doc = r.source(sentence.encode(), "update.txt", "2026-06-29")
        if role:
            confirm(
                r, doc, role, executed="2026-05-10" if "Executed" in sentence else None
            )
            impact = r.events[-1]["impact"]
            assert impact["parity"] and impact["unchanged"] == 6 - len(expected)
            assert {x["key"].split(":")[1] for x in impact["reopened"]} == expected
        rows = r.view(DATE, DATE)["rows"]
        assert {x["topic"] for x in rows if x["status"] == "reopened"} == expected
        assert all(x["status"] == "approved" for x in rows[3:])
        if "Executed" in sentence:
            assert rows[0]["flags"]
        if role in ("partial", "conditional", "recital"):
            assert rows[0]["requests"] and "NewCo" not in rows[0]["value"]


def test_conflict_and_wrong_party(tmp_path):
    room, rev = new(tmp_path)
    with room(rev) as r:
        doc, _ = r.document(r.events[-1]["data"]["id"])
        with pytest.raises(ValueError, match="recipient"):
            confirm(r, doc, recipient="Northwind Bio")
        f = confirm(r, doc)
        bad = r.source(
            b"East Bank consents to the assignment by Arbor Health to Meridian Pharma effective May 15, 2026.",
            "other.txt",
            DATE,
        )
        with pytest.raises(ValueError, match="grantor"):
            confirm(r, bad, "consent", target=f["id"])
        run(
            r.review(
                Review(key=f["right"] + ":holder", action="approved", reviewer="Maya"),
                DATE,
                DATE,
            )
        )
        alt = r.source(
            b"Arbor Health assigns to Vale all rights effective May 10, 2026.",
            "alt.txt",
            DATE,
        )
        confirm(r, alt)
        assert names(r) == ["Unresolved", "Cedar Labs"]
        assert len(r.events[-1]["impact"]["reopened"]) == 1


def test_failure_and_restart(tmp_path):
    room, rev = new(tmp_path)

    async def broken(*args, **kwargs):
        return set()

    with pytest.raises(ValueError, match="differ"), room(rev) as r:
        doc, _ = r.document(r.events[-1]["data"]["id"])
        r.project = broken
        confirm(r, doc)
    with pytest.raises(KeyboardInterrupt), room(rev) as r:
        confirm(r, doc)
        raise KeyboardInterrupt
    with room(rev) as r:
        assert names(r)[0] == "Arbor Health"
        confirm(r, doc)
        assert names(r)[0] == "Meridian Pharma"
    with sqlite3.connect(tmp_path / "practice.sqlite") as c:
        c.execute("DELETE FROM events WHERE seq=2")
    with pytest.raises(ValueError, match="integrity"), room():
        pass


def test_source_map_and_guards():
    raw = "<head>not content</head><script>unsafe()</script><div hidden>Hidden</div><p>📌 M&amp;A <b>terms</b></p>".encode()
    d = Document(raw, "test.html")
    assert d.text == "📌 M&A terms"
    c = d.cite(2, 5)
    assert c["quote"] == "M&A" and raw[c["raw_start"] : c["raw_end"]] == b"M&amp;A"
    txt = Document(b"\xef\xbb\xbfAB\r\nCD", "x.txt")
    assert txt.text == "AB\nCD" and txt.cite(3, 5)["raw_start"] == 7
    for bad in (b"\x00", b"\xff", b"  ", b"x" * (MAX_BYTES + 1)):
        with pytest.raises(ValueError):
            Document(bad, "bad.html")
    d = Document(b"<p>" + b"x" * (MAX_BYTES - 7) + b"</p>", "max.htm")
    assert len(d.text) == MAX_BYTES - 7
    basic = Document(TRANSFER, "ex.htm")
    with pytest.raises(ValueError, match="effective date"):
        anchors(basic, proposal(basic, "assignment", effective="2026-01-03"))
    text = "Signed May 1, 2025. Acme assigns to Solar all rights effective May 15, 2026 upon closing."
    d = Document(text.encode(), "a.txt")
    with pytest.raises(ValueError, match="condition"):
        anchors(
            d,
            Claim(
                source=d.id,
                start=text.index("Acme"),
                end=text.index(" upon"),
                sender="Acme",
                recipient="Solar",
                effective="2026-05-15",
                analyst="Jess",
                role="assignment",
            ),
        )
    alias = Document(
        b"Assignor assigns to Assignee all rights effective May 15, 2026.", "a.txt"
    )
    with pytest.raises(ValueError, match="Resolve"):
        anchors(alias, proposal(alias, "assignment"))


def test_grant_scope(tmp_path):
    room, rev = new(tmp_path)
    with room(rev) as r:
        doc, _ = r.document(r.events[0]["data"]["id"])
        with pytest.raises(ValueError, match="section"):
            run(r.confirm(proposal(doc, "grant", label="Other", section="20")))
        with pytest.raises(ValueError, match="Overlapping"):
            run(r.confirm(proposal(doc, "grant", label="Other")))


@pytest.mark.skipif(
    not os.getenv("DESK_SEC_EXCERPTS"),
    reason="optional local public exhibit excerpt pair",
)
def test_public_secondary_chain(tmp_path):
    paths = Path(os.environ["DESK_SEC_EXCERPTS"])
    with rooms(tmp_path)(0) as r:
        grant_doc = r.source(
            (paths / "license.txt").read_bytes(), "license.txt", "2025-03-20"
        )
        grant = run(
            r.confirm(proposal(grant_doc, "grant", label="Exclusive field license"))
        )
        assert grant["sender"] == "Vanderbilt University"
        assert grant["recipient"] == "Theralink Technologies, Inc."
        assignment = r.source(
            (paths / "assignment.txt").read_bytes(), "assignment.txt", "2025-03-21"
        )
        confirm(r, assignment)
        assert names(r) == ["IMAC Holdings, Inc."]
        assert (
            r.view("2024-05-14", DATE)["rows"][0]["value"]
            == "Theralink Technologies, Inc."
        )
        assert r.view(DATE, DATE)["rows"][1]["requests"]
        assert verify(io.BytesIO(bundle(r, DATE, DATE)))["citations"] >= 6


def test_preview_is_read_only_and_scope_checked(tmp_path):
    room, rev = new(tmp_path)
    with room() as r:
        view = r.view(DATE, DATE)
        doc, _ = r.document(view["docs"][1]["id"])
        claim = proposal(doc, "assignment", right=view["rows"][0]["right"])
        preview = r.preview(claim, DATE, DATE)
        assert preview["reopens"] == 2 and preview["unchanged"] == 4
        assert preview["changes"][0]["before"] == "Arbor Health"
        assert preview["changes"][0]["after"] == "Meridian Pharma"
        assert preview["changes"][1]["warnings"]
        assert r.preview(claim, "2026-05-14", DATE)["changes"] == []
        with pytest.raises(ValueError, match="section"):
            r.preview(
                claim.model_copy(update={"right": view["rows"][-1]["right"]}),
                DATE,
                DATE,
            )
        assert len(r.events) == rev and r.view(DATE, DATE) == view


def test_privacy_and_atomic_upload(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from dealtrace.desk.api import router

    root = tmp_path / "files"
    monkeypatch.setenv("DEALTRACE_DESK_ROOT", str(root))
    app = FastAPI()
    app.include_router(router)
    app.state.graph_receipt = {"store": "ship"}
    client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 8000))
    path = "/api/desk/local"
    query = f"?asof={DATE}&cutoff={DATE}"
    assert client.get(path + query).status_code == 403
    app.state.graph_receipt = {"store": "local"}
    remote = TestClient(app, base_url="http://localhost", client=("192.0.2.1", 8000))
    assert remote.get(path + query).status_code == 403
    assert not root.exists()
    upload = path + "/sources?name=test.htm&rev=0&arrival=" + DATE
    headers = {"X-DealTrace": "desk"}
    assert client.post(upload, content=TRANSFER).status_code == 403
    assert client.post(upload, headers=headers, content=b"\0X").status_code == 422
    assert (
        client.post(upload, headers=headers, content=b"x" * (MAX_BYTES + 1)).status_code
        == 413
    )
    assert client.get(path + query).json()["rev"] == 0
    assert client.post(upload, headers=headers, content=TRANSFER).is_success
    assert client.post(upload, headers=headers, content=TRANSFER).status_code == 409
    assert client.get(path + query).json()["rev"] == 1
    assert client.get(path.replace("local", "practice") + query).json()["docs"] == []
    assert client.get(path + "/handoff.zip" + query + "&rev=0").status_code == 409


def test_rebuild_missing_dependencies(tmp_path):
    room, rev = new(tmp_path)
    with room(rev) as r:
        old_ns = r.ns
        r.ns = "desk5empty" + os.urandom(8).hex()
        doc, _ = r.document(r.events[-1]["data"]["id"])
        confirm(r, doc)
        impact = r.events[-1]["impact"]
        assert impact["rebuilt"] and len(impact["reopened"]) == 2
        assert r.ns != old_ns
        new_ns = r.ns
    with room() as r:
        assert new_ns == r.ns and names(r)[0] == "Meridian Pharma"


def test_withdrawal_recovers_missing_graph(tmp_path):
    room = rooms(tmp_path)
    with room(0) as r:
        doc = r.source(
            b"4.2 Northland hereby grants to Ortega an exclusive license effective May 2, 2026.",
            "sample.txt",
            DATE,
        )
        f = run(r.confirm(proposal(doc, "grant", label="=SUM(1,1) <em>West</em>")))
        run(
            r.review(
                Review(key=f["right"] + ":holder", action="approved", reviewer="Maya"),
                DATE,
                DATE,
            )
        )
        with zipfile.ZipFile(io.BytesIO(bundle(r, DATE, DATE))) as z:
            assert b"'=SUM" in z.read("schedule.csv")
            assert b"&lt;em&gt;" in z.read("index.html") and b"<em>" not in z.read(
                "index.html"
            )
        r.ns = "desk5empty" + os.urandom(8).hex()
        run(
            r.withdraw(
                Withdrawal(target=f["id"], reviewer="Pat", note="Incorrect grant")
            )
        )
        impact = r.events[-1]["impact"]
        assert impact["rebuilt"] and len(impact["reopened"]) == 1
        assert names(r) == []
