from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sklearn.metrics import f1_score

from dealtrace.bench5.contract import Source, relationships
from dealtrace.bench6 import corpus
from dealtrace.bench6.crossfit import group
from dealtrace.bench6.prompts import selected
from dealtrace.bench6.reader import Correction, centered, vector
from dealtrace.bench6.run import validate_hits
from dealtrace.bench6.score import Pairs, macro, matched, require_complete
from dealtrace.bench6.screen import segment
from dealtrace.bench6.train import split_indices
from dealtrace.desk.source import Document
from dealtrace.nda import api


def test_split_excludes_pilot_smoke_and_exact_overlap(monkeypatch):
    def source(i):
        return Source(i, "Contract " + str(i), [])

    docs = [source(i) for i in range(61)]
    monkeypatch.setattr(
        corpus, "read", lambda _: (list(range(17)), docs, list(range(61)))
    )
    monkeypatch.setattr(
        corpus, "text_keys", lambda s: {0: docs[19 if s == "train" else 27].key}
    )
    _, held, ids, clean = corpus.released("validation")
    assert ids == clean == [d.id for d in held]
    assert set(ids).isdisjoint(
        {0, 1, 19, 27} | {d.id for d in sorted(docs, key=lambda d: d.key)[:8]}
    )


def test_nested_folds_and_calibration_preserve_duplicates():
    docs = [Source(i, "Contract " + str(i % 56), []) for i in range(100)]
    visited = []
    for left, right in split_indices(docs):
        assert len({group(docs[i]) for i in [*left, *right]}) == 1
        assert {docs[i].key for i in left}.isdisjoint({docs[i].key for i in right})
        visited.extend(right)
    assert sorted(visited) == list(range(100))
    assert len({docs[i].key for i in selected(docs)}) == len(selected(docs))


def test_budget_and_cue_scope():
    raw = np.zeros((3, 17, 3))
    snippets = [
        "All copies must be returned.",
        "The Recipient may retain one archival copy.",
        "Survival.",
    ]
    assert not np.array_equal(
        vector(raw, snippets, 11), vector(raw, ["All copies must be returned."] * 3, 11)
    )
    with pytest.raises(ValueError):
        vector(raw[:2], snippets[:2], 11)


def test_mislinked_evidence_is_rejected():
    d = Source(1, "A: b; c.", [[0, 2], [3, 5], [6, 8]])
    run = {
        "doc": 1,
        "namespace": "deskclauses1",
        "source": d.key,
        "graph": relationships(d.spans),
        "rows": [{a: {"hits": [0, 1, 2]} for a in api_arms()} for _ in range(17)],
    }
    validate_hits(d, run)
    run["graph"] = []
    with pytest.raises(ValueError, match="edges"):
        validate_hits(d, run)
    run["graph"] = relationships(d.spans)
    run["rows"][0]["graph"]["hits"] = [1, 1, 2]
    with pytest.raises(ValueError, match="Invalid evidence"):
        validate_hits(d, run)


def api_arms():
    from dealtrace.bench6.protocol import ARMS

    return ARMS


def test_matrices_agree_with_sklearn_and_document_bootstrap():
    labels = np.array([0, 1, 2, 1, 1, 2])
    pred = np.array([0, 0, 2, 1, 1, 1])
    pairs = Pairs(["a", "a", "a", "b", "b", "b"], labels)
    cm, accuracy, f1 = pairs.stats(pred)
    assert macro(cm) == pytest.approx(f1_score(labels, pred, average="macro"))
    assert set(accuracy) == {2 / 3}
    assert len(f1) == 5000
    assert pairs.compare(pred, pred)["macro_f1_ci"] == [0, 0]
    assert pairs.compare(labels, pred)["wins"] == 2


def test_incomplete_run_not_scored(tmp_path):
    with pytest.raises(ValueError, match="Incomplete"):
        require_complete(tmp_path, [SimpleNamespace(id=7)])


def test_decision_budget_compares_equal_counts():
    probs = np.array([[0.9, 0.1, 0], [0.15, 0.8, 0.05], [0.6, 0.3, 0.1]])
    labels = np.array([0, 2, 2])
    r = matched(probs, labels, 2)
    assert (r["accepted"], r["errors"], r["missed_contradictions"]) == (2, 1, 1)
    assert matched(probs, labels, 0)["error_rate"] is None


def test_logits_invariant_to_shared_shift():
    rng = np.random.default_rng(6)
    logits = rng.normal(size=(7, 17, 3))
    p = np.full_like(logits, 1 / 3)
    y = logits.argmax(axis=-1)
    residual = Correction(p, logits, y)
    np.testing.assert_allclose(centered(logits), centered(logits + 7))
    result = residual.predict(p, logits)
    np.testing.assert_allclose(result, residual.predict(p, logits + 4))
    np.testing.assert_allclose(result.sum(axis=-1), 1)


def test_segment_round_trip_html_unicode_and_numbered_exceptions():
    raw = b"<p>1. Terms.</p><p>Except as provided:</p><p>(a) &amp; matters;</p><p>(b) terms.</p>"
    doc = Document(raw, "input.htm")
    bounds = segment(doc.text)
    assert [doc.cite(*x)["quote"] for x in bounds] == [
        "1. Terms.",
        "Except as provided:",
        "(a) & matters;",
        "(b) terms.",
    ]
    s = "Renée.\nA😀 test.\nLast. " + "Y" * 4000
    assert "".join(s[a:b] for a, b in segment(s)).replace(" ", "") == s.replace(
        " ", ""
    ).replace("\n", "")
    with pytest.raises(ValueError, match="3 to 600"):
        segment("Only one claim.")
    with pytest.raises(ValueError, match="180,000"):
        segment("X" * 180001)


def test_loopback_nda_rejects_ship_and_untrusted_clients(monkeypatch):
    app = FastAPI()
    app.state.graph_receipt = {"store": "local"}
    app.include_router(api.router)

    async def fake(data, extension):
        assert extension == "txt" and b"Fictional" in data
        return {"ok": True}

    monkeypatch.setattr(api, "work", fake)
    url = "/api/nda/screen?kind=example"
    headers = {"X-DealTrace": "desk"}
    client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 8812))
    assert client.post(url).status_code == 403
    reply = client.post(url, headers=headers)
    assert reply.json() == {"ok": True}
    assert reply.headers["Cache-Control"] == "no-store"
    invalid = client.post("/api/nda/screen?kind=txt", headers=headers, content=b"\xff")
    assert invalid.status_code == 422 and "UTF-8" in invalid.json()["detail"]
    oversized = client.post(
        "/api/nda/screen?kind=txt", headers=headers, content=b"a" * (5 * 1024**2 + 1)
    )
    assert oversized.status_code == 413
    remote = TestClient(app, base_url="http://localhost", client=("203.0.113.1", 8812))
    assert remote.post(url, headers=headers).status_code == 403
    app.state.graph_receipt = {"store": "ship"}
    assert client.post(url, headers=headers).status_code == 403


def test_offline_reference_verification_rejects_a_changed_quote(monkeypatch):
    from dealtrace.bench6.screen import TITLES
    from dealtrace.desk.source import NORMALIZER
    from dealtrace.nda import verify as verifier

    doc = Document(b"Terms. Governed by law. Last statement.", "agreement.txt")
    bounds = segment(doc.text)
    report = {
        "source_sha256": doc.id,
        "text_sha256": doc.hash,
        "normalizer": NORMALIZER,
        "text": doc.text,
        "spans": [doc.cite(a, b) for a, b in bounds],
        "links": 0,
        "provisions": [],
        "rows": [
            {
                "index": j,
                "title": t,
                "claim": "A statement about " + t,
                "verdict": "NotMentioned",
                "hits": [0, 1, 2],
                "links": [],
            }
            for j, t in enumerate(TITLES)
        ],
    }
    monkeypatch.setattr(verifier, "CLAIMS_HASH", verifier.claims_hash(report["rows"]))
    exported = {"report": report, "reviews": {}}
    assert verifier.verify(doc, exported)["references_checked"] == 51
    report["provisions"].append([1, "EXCEPTION", 2])
    with pytest.raises(ValueError, match="Provision links"):
        verifier.verify(doc, exported)
    report["provisions"].clear()
    exported["reviews"]["0"] = {
        "decision": "Escalate",
        "at": "2026-12-14T21:04:05.000Z",
        "note": "Ask for the amendment",
    }
    assert verifier.verify(doc, exported)["review_entries"] == 1
    exported["reviews"]["0"]["note"] = " "
    with pytest.raises(ValueError, match="note"):
        verifier.verify(doc, exported)
    exported["reviews"].clear()
    report["rows"].reverse()
    with pytest.raises(ValueError, match="wording"):
        verifier.verify(doc, exported)
    report["rows"].reverse()
    report["spans"][0]["quote"] = "Other terms"
    with pytest.raises(ValueError, match="offsets"):
        verifier.verify(doc, exported)
