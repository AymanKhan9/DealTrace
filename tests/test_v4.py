import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from dealtrace.v4 import run
from dealtrace.v4.metrics import interval
from dealtrace.v4.rank import ARMS, Article, labels, train
from dealtrace.v4.source import passages
from dealtrace.v4.timeline import (
    TimelineExtractor,
    dates,
    extract,
    projection,
    query_time,
)

TEXT = "The firm's senior partners are listed here . - 1970–82 : Alex Green - 1982-1991 : Morgan Berry - 1991–present : Sam Chen . Morgan Berry joined the board in 2001 . This was announced in a statement ."


def test_calendar_resolution():
    assert next(iter(dates("1960–61")))[:2] == (1960 * 12, 1961 * 12 + 11)
    assert query_time("Who was chair between Jan 1990 and May 1991?") == (
        1990 * 12,
        1991 * 12 + 4,
    )
    assert query_time("Who led before Mar 1811?") == (1811 * 12 + 1,) * 2
    assert query_time("Who took office?") is None
    assert next(iter(dates("?-1827")))[2] == "OPEN_END"


def test_temporal_quotes():
    doc = SimpleNamespace(text=TEXT, metadata={"document": "sample"})
    item = asyncio.run(TimelineExtractor().extract(doc))
    assert {"RANGE", "NEXT_DATED", "PREVIOUS_DATED", "LIST_HEADER", "SINCE"} <= {
        r.type for r in item.relations
    }
    for edge in item.relations:
        ev = edge.evidence[0]
        assert TEXT[ev.start_offset : ev.end_offset] == ev.quote
    spans = passages(TEXT)
    assert "".join(TEXT[i:j] for i, j in spans) == TEXT


def test_exact_position_and_identical_budget():
    a = Article(TEXT, projection(extract(TEXT)[1]))
    x = TEXT.index("Morgan Berry")
    r = {
        "from": [x],
        "end": [x + 12],
        "targets": ["Morgan Berry"],
        "question": "Who was partner in 1985?",
    }
    y = labels(a.spans, r)
    assert sum(y) == 1 and TEXT.count("Morgan Berry") == 2
    n = len(y)
    d = np.linspace(0, 1, n)
    enc = {"dense": [d], "cross": [d]}
    models = train([(a, [(0, r)], enc)] * 16)
    results = a.retrieve(r["question"], d, d, [10, 20], models)
    assert tuple(results) == ARMS
    for arm, row in results.items():
        assert len(row["hits"]) == 3
        assert all(j - i <= 320 for i, j in [h["span"] for h in row["hits"]])
        if arm != "graph":
            assert not any(h["paths"] for h in row["hits"])
    assert (
        a.matrix(r["question"], d, d, "graph").shape
        == a.matrix(r["question"], d, d, "shuffled").shape
    )


def test_bootstrap_clusters():
    result = interval(np.array([1, 1, -1]), ["a", "a", "b"])
    assert result["ci95"] == [-1, 1] and result["wins"] == 2


def test_no_test_before_validation(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="validation freeze"):
        run.prepare("test")
    assert not list(tmp_path.iterdir())


def test_inferred_bounds_use_chronology():
    from dealtrace.v4.rank import bounds

    previous = [(1990 * 12, 1990 * 12 + 11, "AT")]
    following = [(2007 * 12, 2007 * 12 + 11, "AT"), (2010 * 12, 2010 * 12 + 11, "AT")]
    assert bounds([(2003 * 12, 2003 * 12 + 11, "AT")], previous, following) == [
        (2003 * 12, 2007 * 12 - 1, "INFERRED")
    ]
    assert bounds([], previous, following) == [(1990 * 12, 2007 * 12 - 1, "BRACKET")]
    assert bounds([], following, previous) == []
    assert next(dates("Mayor 2007"))[0] == 2007 * 12
    assert not list(dates("747 passengers"))


def test_feature_prefixes_and_control():
    from dealtrace.v4.rank import WIDTH

    article = Article(TEXT, projection(extract(TEXT)[1]))
    n = len(article.parts)
    args = ("Who served in Apr 1983?", np.arange(n), np.arange(n))
    graph = article.matrix(*args, "graph")
    for arm, width in WIDTH.items():
        np.testing.assert_array_equal(article.matrix(*args, arm), graph[:, :width])
    fake = article.matrix(*args, "shuffled")
    np.testing.assert_array_equal(
        fake[:, : WIDTH["nearby"]], graph[:, : WIDTH["nearby"]]
    )
    assert not np.array_equal(fake, graph)


def test_local_qa_payload_and_abstention():
    class Local:
        def post(self, endpoint, json):
            assert endpoint == "/v1/chat/completions"
            assert json["temperature"] == 0 and not json["cache_prompt"]
            assert (
                json["messages"][1]["content"]
                == "Excerpts\nExample\nQuestion\nWhen?\nAnswer"
            )
            return SimpleNamespace(
                raise_for_status=lambda: None,
                json=lambda: {
                    "choices": [{"message": {"content": "UNKNOWN."}}],
                    "usage": {"total_tokens": 11},
                },
            )

    result = run.ask(Local(), "When?", "Example")
    assert result["answer"] == "" and result["tokens"] == 11


def test_exclude_shared_sources(monkeypatch):
    from dealtrace.graph import digest

    monkeypatch.setattr(run, "OVERLAP", {digest("shared article")})
    monkeypatch.setattr(
        run, "groups", lambda _: [("Shared  article", []), ("Second", [])]
    )
    assert list(run.fit_groups()) == [("Second", [])]


def test_official_report_and_offset_sanity(monkeypatch, tmp_path):
    import json

    from dealtrace.graph import digest
    from dealtrace.v4 import metrics

    # Keep unit tests independent of the network.
    scorer = tmp_path / "score.py"
    scorer.write_text("""def compute_exact(s,p): return int(s==p)
compute_f1=compute_exact
def get_raw_scores(results,refs):
    assert len(results)==len(refs)==2
    return {'total':2,'exact':100.,'f1':100.}
""")
    monkeypatch.setattr(metrics, "asset", lambda _: scorer)
    text = "Red Green Red"
    rows = [
        (0, dict(question="Who?", targets=["Red"], **{"from": [10], "end": [13]})),
        (1, dict(question="When?", targets=[""], **{"from": [0], "end": [0]})),
    ]
    monkeypatch.setattr(metrics, "groups", lambda _: [(text, rows)])
    folder = tmp_path / "v4-test"
    (folder / "retrieved").mkdir(parents=True)
    (folder / "answers").mkdir()
    (tmp_path / "v4-dev").mkdir()
    items = []
    for i, q in rows:
        arms = {a: {"ms": 1.0, "hits": [{"span": [0, 3]}]} for a in ARMS}
        items.append({"id": i, "question": q["question"], "arms": arms})
        answers = {
            a: {"ms": 5.0, "tokens": 2, "answer": q["targets"][0]}
            for a in (*ARMS, "closed")
        }
        (folder / "answers" / f"{i}.json").write_text(json.dumps(answers))
    (folder / "retrieved" / (digest(text) + ".json")).write_text(
        json.dumps({"items": items})
    )
    (folder / "run.json").write_text(
        json.dumps({"index_ms": 0, "graph_ms": 0, "archive": "test"})
    )
    dev = metrics.score(folder, "dev")
    (tmp_path / "v4-dev" / "retrieval.json").write_text(json.dumps(dev))
    s = metrics.score(folder, "test", True)
    assert s["systems"]["graph"]["coverage"] == 0
    assert s["systems"]["graph"]["exact"] == 1
    assert s["systems"]["graph"]["mean_ms"] == 6
    assert not s["decisive"]
    assert (tmp_path / "v4-report.md").is_file()


def test_timeqa_evaluation_adapter(tmp_path):
    from dealtrace.timeqa_score import occurrences, save_summary

    raw = {"context": "Red red Red", "targets": ["Red"]}
    assert occurrences(raw) == [(0, 3), (8, 11)]
    assert occurrences({**raw, "from": [8], "end": [11]}) == [(8, 11)]
    assert occurrences({**raw, "targets": [""]}) == []
    with pytest.raises(ValueError, match="Unaligned"):
        occurrences({**raw, "targets": ["Green"]})
    summary = {"split": "test"}
    save_summary(tmp_path / "retrieval.json", summary)
    assert summary["coverage_kind"] == "literal_answer_presence"
