from collections import defaultdict
from types import SimpleNamespace

import pytest

from scripts.v4_audit import compare
from scripts.v4_controls import rewire


def test_prompt_pairing_counts_only_ordered_identical_text_as_shared():
    def arm(parts, hit):
        return {"parts": parts, "prompt": "\n".join(parts), "exact": hit, "coverage": 1}

    rows = [
        {"positive": True, "graph": arm(["a", "b"], 1), "date": arm(["a", "b"], 1)},
        {"positive": True, "graph": arm(["b", "a"], 1), "date": arm(["a", "b"], 0)},
        {"positive": False, "graph": arm(["a", "c"], 0), "date": arm(["a", "b"], 1)},
    ]
    result = compare(rows, "date")
    assert result["identical"] == {"n": 1, "wins": 0, "losses": 0}
    assert result["reordered"] == {"n": 1, "wins": 1, "losses": 0}
    assert (
        result["different"]
        == result["empty_reference"]
        == {"n": 1, "wins": 0, "losses": 1}
    )
    assert result["both"] == {"n": 2, "wins": 1, "losses": 0}


@pytest.mark.parametrize("n", [1, 2, 9])
def test_within_article_control_preserves_directed_degrees(n):
    route = defaultdict(lambda: defaultdict(list))
    for src in range(n):
        for dst in range(n):
            if src != dst:
                route[src]["all"].append(dst)
                if dst == (src + 1) % n:
                    route[src]["ring"].append(dst)
    article = SimpleNamespace(route=route, seed=17)
    actual, count, total = rewire(article, 1)
    assert (actual, count, total) == rewire(article, 1)
    for i in range(n):
        for kind in ["all", "ring"]:
            assert len(route[i][kind]) == len(set(actual[i][kind]))
            assert i not in actual[i][kind]
            assert sum(i in route[j][kind] for j in range(n)) == sum(
                i in actual[j][kind] for j in range(n)
            )
    if n == 9:
        assert 0 < count <= n
