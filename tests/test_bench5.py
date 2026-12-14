"""Offline tests for budget parity, evidence accounting and checkpoint integrity."""

import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from dealtrace.bench5.check import pairs, provenance
from dealtrace.bench5.common import freeze, load, paired, save
from dealtrace.bench5.contract import Clauses, Source, relationships
from dealtrace.bench5.flan import Flan
from dealtrace.bench5.learn import features
from dealtrace.bench5.metrics import compute
from dealtrace.bench5.public import GENERATIVE, generate


def article():
    text = "1. Exclusions:\n(a) Filed;\n(b) Public.\nSee Section 1."
    spans = []
    offset = 0
    for line in text.splitlines():
        spans.append([offset, offset + len(line)])
        offset += len(line) + 1
    return Source(7, text, spans)


def test_provision_links_with_evidence():
    doc = article()
    links = relationships(doc.spans)
    assert (2, "EXCEPTION", 0) in links
    assert (2, "SIBLING", 1) in links
    assert (3, "REFERENCES", 0) in links
    payload = SimpleNamespace(text=doc.text, metadata={"document": "d"})
    extracted = asyncio.run(Clauses(doc).extract(payload))
    assert len(extracted.relations) == len(links)
    for relation, (i, kind, _) in zip(extracted.relations, links, strict=True):
        assert relation.type == kind
        (cite,) = relation.evidence
        assert (
            doc.text[cite.start_offset : cite.end_offset] == cite.quote == doc.spans[i]
        )
    payload.text += "!"
    with pytest.raises(ValueError, match="Altered"):
        asyncio.run(Clauses(doc).extract(payload))


def test_reference_requires_unique_destination():
    assert not any(
        t == "REFERENCES"
        for _, t, _ in relationships(["2. A", "2. B", "See clause 2."])
    )


def test_control_keeps_the_same_proximity_and_text_features():
    raw = np.arange(90, dtype=float).reshape(10, 3, 3) / 30
    links = [(i, "GOVERNED_BY", 0) for i in range(1, 10)]
    nearby, graph, shuffled = [
        features(raw, links, a, "key") for a in ("nearby", "graph", "shuffled")
    ]
    assert graph.shape == shuffled.shape
    for variant in (graph, shuffled):
        np.testing.assert_array_equal(nearby, variant[:, :, : nearby.shape[-1]])
    assert not np.array_equal(graph, shuffled)
    np.testing.assert_array_equal(shuffled, features(raw, links, "shuffled", "key"))
    np.testing.assert_array_equal(nearby, features(raw, [], "nearby", "key"))


def example():
    doc = article()

    def hit(hits, pred):
        return {"hits": hits, "pred": pred, "ms": 5}

    y = [[(0, []), (1, [0, 2]), (2, [3])]]
    rows = [
        {"graph": hit([0, 1, 2], 0), "hybrid": hit([1, 2, 3], 0)},
        {"graph": hit([0, 2, 3], 1), "hybrid": hit([1, 2, 3], 2)},
        {"graph": hit([2, 1, 0], 2), "hybrid": hit([2, 1, 3], 2)},
    ]
    return (
        [{"doc": doc.id, "source": doc.key, "rows": rows}],
        [doc],
        y,
        ("graph", "hybrid"),
    )


def test_non_mentions_are_scored_for_answers_only():
    result = compute(*example())
    assert (result["questions"], result["positive"], result["multi"]) == (3, 2, 1)
    assert result["arms"]["graph"]["accuracy"] == 1
    assert result["arms"]["hybrid"]["accuracy"] == 2 / 3
    assert (
        result["arms"]["graph"]["complete"]
        == result["arms"]["hybrid"]["complete"]
        == 0.5
    )
    assert result["arms"]["hybrid"]["span_recall"] == 0.75
    assert result["comparisons"]["hybrid"]["multi"]["delta"] == 1
    assert not result["clears"]["hybrid"]["complete"]


@pytest.mark.parametrize("hits", [[0, 0, 1], [1, 2, 4], [-1, 0, 1]])
def test_reject_bad_spans(hits):
    data = example()
    data[0][0]["rows"][0]["graph"]["hits"] = hits
    with pytest.raises(ValueError, match="Unknown span"):
        compute(*data)


def test_cluster_bootstrap_preserves_whole_contracts():
    result = paired(["A", "A", "B", "B"], [1, 0, 0, 1], [0, 1, 1, 0])
    assert result["groups"] == 2 and result["wins"] == result["losses"] == 2
    assert result["ci95"] == [0, 0]


def test_shared_reader_sees_source_order_and_identical_prompts_only_once():
    class Reader:
        prompt = Flan.prompt

        def __init__(self):
            self.calls = []

        def logits(self, question, spans):
            self.calls.append((question, spans))
            return np.array([0, 1, 0]), 32

    r = Reader()
    row = {arm: {"hits": [2, 1, 0]} for arm in GENERATIVE}
    row["graph"]["hits"] = [0, 1, 2]
    row["nearby"]["hits"] = [2, 1, 3]
    sample = generate({"rows": [row]}, article(), ["q"], r)
    assert r.calls == [("q", article().spans[:3]), ("q", article().spans[1:])]
    assert row["graph"]["prompt_hash"] == row["hybrid"]["prompt_hash"]
    assert row["graph"]["prompt_hash"] != row["nearby"]["prompt_hash"]
    assert all(t["flan"] == 1 for t in row.values())
    row["graph"]["flan"] = 0
    with pytest.raises(ValueError, match="Inconsistent prompt"):
        pairs([sample], [[(1, [0])]], ["q"])


def test_manifest_rejects_drift(tmp_path):
    path = tmp_path / "run.json"
    key = freeze(path, {"k": 3}, [])
    assert key == freeze(path, {"k": 3}, [])
    with pytest.raises(ValueError, match="frozen"):
        freeze(path, {"k": 4}, [])
    metadata = load(path)
    metadata["spec"]["sha256"]["uv.lock"] = "wrong"
    save(path, metadata)
    with pytest.raises(ValueError, match="dependency changed"):
        provenance(tmp_path)


def test_budget_and_label_diagnostics():
    from dealtrace.bench5.check import diagnostic

    rows = [
        {arm: {"flan": 1, "hits": [0, 1, 2]} for arm in GENERATIVE} for _ in range(4)
    ]
    gold = [(1, [1]), (0, []), (2, [0, 1, 2]), (2, [0, 1, 2, 3])]
    result = diagnostic([{"rows": rows}], [gold])
    assert result["order"] == ["NotMentioned", "Entailment", "Contradiction"]
    g = result["arms"]["graph"]
    assert g["confusion"] == [[0, 1, 0], [0, 1, 0], [0, 2, 0]]
    assert g["evidence"]["single"]["correct_given_complete"] == 1
    assert g["evidence"]["multi"]["complete"] == 1
    assert g["evidence"]["over_budget"]["complete"] == 0


def test_scorecard_uses_only_json_without_embedded_tags():
    import json

    from dealtrace.bench5.report import scorecard

    public = {"note": "</script><script>bad()</script>"}
    page = scorecard(public, {"replay_matched": 192, "arms": {}})
    assert public["note"] not in page and "__BENCH5_DATA__" not in page
    data = page.split('id="data">')[1].split("</script>")[0]
    assert json.loads(data)["n"] == public


def test_archive_reproducible_and_scoped(tmp_path):
    import zipfile

    from dealtrace.bench5.pack import archive, read_verified, sources

    zip1, zip2 = tmp_path / "a.zip", tmp_path / "b.zip"
    for path in (zip1, zip2):
        archive(path, sources())
    assert zip1.read_bytes() == zip2.read_bytes()
    with zipfile.ZipFile(zip1) as z:
        assert set(z.namelist()) == sources() | {"GNUmakefile", "SHA256SUMS"}
        assert z.read("GNUmakefile").startswith(b"VERSION ?= v5")
        assert not any(
            p.startswith((".cache", ".env", "results", "var/")) for p in z.namelist()
        )
    (tmp_path / "other").symlink_to(zip1)
    with pytest.raises(ValueError, match="regular workspace"):
        read_verified(tmp_path, "other")
