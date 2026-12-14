import numpy as np
import pytest

from dealtrace.graph import passages
from dealtrace.v2.features import GraphSignals, Sample
from dealtrace.v3.bundles import JOINT, PairIndex, context, selection, vocabulary
from dealtrace.v3.candidates import shortlist
from dealtrace.v3.evaluate import check_frozen, manifest
from dealtrace.v3.training import inner_folds


def pair_fixture():
    ps = passages(
        "".join(
            f"{i}. Section about equipment and supplier {i}.\n" for i in range(1, 12)
        )
    )

    def edge(i, j, kind):
        return {
            "src": ps[i].id,
            "dst": ps[j].id,
            "kind": kind,
            "evidence": [ps[i].start, ps[i].start + 1],
        }

    rows = [
        edge(0, 8, "USES_DEFINITION"),
        edge(3, 8, "USES_DEFINITION"),
        edge(7, 0, "EXCEPTION_TO"),
        edge(1, 4, "REFERENCES"),
    ]
    index = PairIndex(GraphSignals(ps, rows))
    return ps, index


def test_rewire_preserves_each_sources_typed_counts():
    ps, index = pair_fixture()
    pool = list(range(len(ps)))
    real, paths = index.project(pool, False)
    fake, hidden = index.project(pool, True)
    assert len(paths[0, 3]) == 2
    assert paths[0, 3][0]["dst"] == paths[0, 3][1]["dst"] == ps[8].id
    np.testing.assert_array_equal(fake.sum(1), real.sum(1))
    assert not fake.diagonal(axis1=0, axis2=1).any()
    assert not hidden and not np.array_equal(fake, real)
    np.testing.assert_array_equal(fake, index.project(pool, True)[0])


def test_selection_is_conditional_and_auditable():
    ps, index = pair_fixture()
    n = len(ps)
    pool = list(range(n))
    x = Sample(pool[:5], pool, np.zeros((n, 23)), np.zeros((n, 10)), None, None, {})
    ctx = context(ps, np.eye(n), vocabulary(ps), index, pool)
    matrices = [ctx.matrix(x, [0], arm) for arm in JOINT]
    assert len({mat.shape for mat in matrices}) == 1
    np.testing.assert_array_equal(matrices[1][:, :-9], matrices[3][:, :-9])
    assert not matrices[1][:, -9:].any()
    logits = -np.arange(n, dtype=float)
    weights = np.zeros(matrices[0].shape[1])
    weights[-7] = 10
    for arm in JOINT:
        chosen = selection(arm, x, ctx, logits, {"weight": weights, "bias": 0})
        assert len({r[0] for r in chosen}) == 5
        assert chosen[0] == (0, None, [])
        if arm == "graph":
            assert chosen[1][0] == 7 and chosen[1][2][0]["kind"] == "EXCEPTION_TO"
        else:
            assert not any(route for _, _, route in chosen)


def test_control_and_graph_splits():
    for train, val in inner_folds(list(range(40))):
        assert len(train) == len(val) == 20
        assert set(train).isdisjoint(val)
    groups = [[{"paragraphs": [{"context": str(i)}]} for i in range(80)]]
    info = manifest([[], [], [], groups[0]], "dev")
    assert len(info["split_hashes"]["dev"]) == info["contracts"] == 60
    assert set(info["split_hashes"]["dev"]).isdisjoint(info["split_hashes"]["pilot"])
    assert info["code"] == manifest([[], [], [], groups[0]], "test")["code"]


def test_shared_shortlist():
    for n in (1, 6, 23, 24, 50):
        order = list(range(n))
        direct = order[-5:]
        pool = shortlist([0], direct, order[::-1], order)
        assert len(set(pool)) == len(pool) == min(n, 24)
        assert set(direct) <= set(pool) <= set(order)
        assert set(order[::-1][:9]) <= set(pool)


@pytest.mark.parametrize("key", ["code", "model_hash", "finished"])
def test_frozen_parameters_required(key):
    frozen = {"code": "v3", "model_hash": "abc", "finished": 1}
    check_frozen(frozen, frozen)
    with pytest.raises(RuntimeError):
        check_frozen(frozen, {**frozen, key: None})


def test_shortlist_preserves_fusion_hits_in_distinct_slots():
    direct = list(range(2, 7))
    fusion = list(range(7, 16))
    order = list(range(49, -1, -1))
    pool = shortlist([0, 1], direct, fusion, order)
    assert set(range(16)) <= set(pool)
    assert len(pool) == len(set(pool)) == 24
