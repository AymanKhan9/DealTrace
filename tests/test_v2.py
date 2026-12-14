import asyncio
from types import SimpleNamespace

import numpy as np

from dealtrace.graph import digest, passages
from dealtrace.v2.data import identity, split
from dealtrace.v2.evaluate import comparison, official_queries
from dealtrace.v2.features import GraphSignals, Sample
from dealtrace.v2.legal import ContractExtractor, read_graph
from dealtrace.v2.model import folds
from dealtrace.v2.ranking import threshold
from dealtrace.v2.spans import pieces, special

DOC = (
    '1.1 "Product" means the device.\n'
    "2.1 Delivery. Subject to Clauses 1.1 and 3.1, Product must be returned within 30 days after termination.\n"
    "3.1 Notice. Upon termination the parties shall notify counsel.\n"
    "4.1 Conditions. Notwithstanding Section 2.1, returns may be waived."
)


def test_splits_are_disjoint():
    base, rank, cal, dev = split()
    assert [len(g) for g in (base, rank, cal, dev)] == [215, 80, 32, 80]
    assert len({identity(d) for d in base + rank + cal + dev}) == 407
    held_ids = []
    for fit, held in folds(base, rank):
        ids = [identity(d) for d in held]
        assert set(ids).isdisjoint(identity(d) for d in fit)
        held_ids.extend(ids)
    assert sorted(held_ids) == sorted(map(identity, rank))


def test_roundtrip_and_quote_offsets():
    ex = ContractExtractor()
    response = asyncio.run(
        ex.extract(SimpleNamespace(text=DOC, metadata={"document": "contract"}))
    )
    for r in response.relations:
        item = r.evidence[0]
        assert DOC[item.start_offset : item.end_offset] == item.quote
    rows = asyncio.run(read_graph(DOC, "verify" + digest(DOC)[:20]))
    assert len(rows) == len(response.relations)
    by_kind = [r["kind"] for r in rows]
    assert by_kind.count("SUBJECT_TO") == 2
    assert {"USES_DEFINITION", "OVERRIDES", "HAS_DEADLINE", "CREATES"} <= set(by_kind)
    for r in rows:
        if r["kind"] == "SUBJECT_TO":
            assert (
                DOC[slice(*r["evidence"])].strip() == "Subject to Clauses 1.1 and 3.1"
            )
    links = GraphSignals(passages(DOC), rows).links
    assert any(
        j == 2 and kind == "SHARED_EVENT" and len(path) == 2
        for j, kind, _, path in links[1]
    )


def test_control_keeps_degree_and_removes_position_edges():
    ps = passages(DOC)
    rows = [
        {"src": ps[0].id, "kind": k, "dst": ps[1].id}
        for k in ("CONTINUES", "SECTION_HEAD")
    ]
    assert not GraphSignals(ps, rows).links
    rows.extend(
        {"src": ps[i].id, "kind": "REFERENCES", "dst": ps[i + 1].id} for i in range(3)
    )
    graph = GraphSignals(ps, rows)
    ids = list(range(len(ps)))
    sig = np.linspace(0.1, 0.8, len(ps))
    real, _ = graph.encode(ids, sig)
    fake, _ = graph.encode(ids, sig, shuffled=True)
    np.testing.assert_array_equal(real[:, -5], fake[:, -5])
    assert not np.array_equal(real, fake)
    sample = Sample(ids, ids, real[:, :2], real[:, 2:4], fake, real, {})
    for arm in ("shuffled", "graph"):
        np.testing.assert_array_equal(
            sample.matrix(arm)[:, :4], sample.matrix("neighbors")
        )


def test_special_and_sentence_offsets():
    text = "1.1 Terms.\n2.1 New York office. The laws of New York, without regard to conflicts, apply.\n"
    p = passages(text)[-1]
    law = special(p, "Governing Law")[0]
    assert law.start == text.rindex("New York")
    assert law.text == "New York"
    assert all(text[a.start : a.start + len(a.text)] == a.text for a in pieces(p))


def test_calibration_has_no_unsupported_midpoint():
    rows = [("x", 0, True), ("x", 1, False), ("x", 1.5, True), ("x", -1, False)]
    cut = threshold(rows)
    assert sum((v >= cut) == y for _, v, y in rows) == 3


def test_official_answers_preserved():
    q = {"id": "contract__Parties", "answers": [{"text": "A", "answer_start": 0}] * 2}
    assert official_queries({"paragraphs": [{"qas": [q]}]}) == [("Parties", q)]


def test_paired_by_contract_is_reproducible():
    def row(doc, a, b):
        return {
            "contract": doc,
            "gold": [{"answer_start": 0, "text": "aa"}],
            "arms": {
                name: {"hits": [{"start": 0, "end": end}]}
                for name, end in (("graph", a), ("neighbors", b))
            },
        }

    rows = [row("A", 2, 1), row("A", 2, 1), row("B", 1, 2)]
    result = comparison(rows, "graph", "neighbors")
    assert (result["wins"], result["losses"], result["delta"]) == (2, 1, 1 / 3)
    assert result["interval95"] == [-1.0, 1.0]
    assert result == comparison(rows, "graph", "neighbors")


def test_generative_sample_does_not_depend_on_labels_or_order():
    from dealtrace.generate_v2 import sample_ids

    rows = [
        {"category": k, "id": k + str(i), "gold": []}
        for k in ("a", "b")
        for i in range(8)
    ]
    ids = sample_ids(rows, 2)
    assert len(ids) == 4
    assert ids == sample_ids([{**r, "gold": ["modified"]} for r in reversed(rows)], 2)
    assert len(sample_ids(rows, 0)) == len(rows)


def test_generative_mask_indexes_passages_not_snippets(monkeypatch):
    from dealtrace import generate_v2

    run = {
        "ms": 3,
        "passages": [{"start": 0, "end": 4}, {"start": 5, "end": 7}],
        "hits": [{"start": 5}, {"start": 0}, {"start": 0}],
    }

    def fake(client, question, text, data):
        assert data["hits"] == run["passages"]
        return {
            "hits": [{"start": 0, "probability": 1}, {"start": 5, "probability": 0}]
        }

    monkeypatch.setattr(generate_v2, "decide", fake)
    answer = generate_v2.generate(None, "What?", "abcd ef", run)
    assert [h["probability"] for h in answer["hits"]] == [0, 1, 1]


def test_torn_generation_line(tmp_path):
    from dealtrace.generate_v2 import recover

    path = tmp_path / "traces"
    path.write_bytes(b'{"id":"one"}\n{"id":"two')
    assert recover(path, ["one", "two"]) == [{"id": "one"}]
    assert path.read_bytes() == b'{"id":"one"}\n'


def test_five_arm_pipeline(monkeypatch):
    from dealtrace.v2 import features
    from dealtrace.v2.data import chunks
    from dealtrace.v2.evaluate import evaluate_one
    from dealtrace.v2.ranking import calibrate, fit_rankers
    from dealtrace.v2.spans import pieces

    text = DOC + "".join(
        f"\n{i}. Notice of return within 30 days. More terms apply."
        for i in range(5, 36)
    )
    ps = chunks(text)

    async def links(text, run):
        return [
            {
                "src": ps[1].id,
                "dst": ps[0].id,
                "kind": "USES_DEFINITION",
                "evidence": [0, 1],
            }
        ]

    monkeypatch.setattr(features, "contract_graph", links)

    def encode(items):
        return np.array([[len(s) / 100, 1.0] for s in items])

    def transform(ps):
        parts = [pieces(p) for p in ps]
        return (
            np.linspace(1, -1, len(ps))[:, None],
            parts,
            [np.zeros((len(part), 1)) for part in parts],
        )

    doc = asyncio.run(
        features.build(text, SimpleNamespace(transform=transform), encode, run="fresh")
    )
    cat, q = "Governing Law", "Which law?"
    sample = features.sample(doc, cat, q, 0, encode(["Which law?"])[0])
    y = features.targets(
        ps, sample.pool, [{"answer_start": ps[1].start, "text": "2.1"}]
    )
    train = [(cat, sample, y, True), (cat, sample, np.zeros_like(y), False)]
    rankers = fit_rankers(train)
    thresholds = calibrate(rankers, train)
    arms, pool = evaluate_one(doc, cat, q, 0, rankers, thresholds, encode, 2)
    assert set(arms) == set(features.ARM_NAMES)
    assert len(set(pool)) == 24
    for name, data in arms.items():
        assert data["characters"] <= 4000
        assert len(data["passages"]) == 5
        for h in data["hits"]:
            assert h["start"] in pool
            if name != "graph":
                assert not h["path"]
            offset = h["answer_start"]
            assert h["text"] == text[offset : offset + len(h["text"])]
