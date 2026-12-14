"""Training-only negative controls for date matching and the no-proximity ablation."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from sklearn.model_selection import GroupKFold

from dealtrace.graph import digest
from dealtrace.v4.encode import key
from dealtrace.v4.metrics import interval, save
from dealtrace.v4.rank import Article, labels, offsets
from dealtrace.v4.run import article_key, fit_groups
from dealtrace.v4.timeline import extract, projection
from scripts.v4_ablate import OUT, score


def rewire(article, salt):
    """Directed, within-type swaps keep each node's out- and in-degree."""

    rng = np.random.default_rng(article.seed ^ salt)
    pairs = defaultdict(list)
    for i, kinds in article.route.items():
        for kind, dests in kinds.items():
            for j in dests:
                pairs[kind].append((i, j))
    new = defaultdict(lambda: defaultdict(list))
    changed = total = 0
    for kind, edges in sorted(pairs.items()):
        edges.sort()
        start = set(edges)
        current = start.copy()
        total += len(edges)
        if len(edges) > 1:
            for i, j in rng.integers(0, len(edges), size=(8 * len(edges), 2)):
                a, b = edges[i]
                c, d = edges[j]
                if a == d or b == c or (a, d) in current or (c, b) in current:
                    continue
                current.remove((a, b))
                current.remove((c, d))
                edges[i], edges[j] = (a, d), (c, b)
                current.update((edges[i], edges[j]))
        assert len(start) == len(current) == len(edges)
        for col in (0, 1):
            assert Counter(p[col] for p in start) == Counter(p[col] for p in current)
        changed += len(start - current)
        for a, b in sorted(current):
            assert a != b
            new[a][kind].append(b)
    return new, changed, total


def main():
    prev = json.loads(OUT.read_text())["fit_grouped_oof"]
    variants = ("rewire_1", "rewire_2", "rewire_3")
    changed = Counter()
    total = 0

    matrices = defaultdict(list)
    q, y = [], []
    seen = set()
    for text, batch in fit_groups():
        ident = article_key(text)
        assert ident not in seen
        seen.add(ident)
        article = Article(text, projection(extract(text)[1]))
        with np.load(key(text, [r["question"] for _, r in batch])) as z:
            dense, cross = z["dense"], z["cross"]
        truth = article.route
        alternative = {}
        for i, name in enumerate(variants, 1):
            alternative[name], count, size = rewire(article, i)
            changed[name] += count
        total += size
        for i, (_, r) in enumerate(batch):
            start = len(y)
            y.extend(labels(article.spans, r))
            q.append((digest(text), False, bool(offsets(r)), start, len(y)))
            args = r["question"], dense[i], cross[i]
            article.route = truth
            real = article.matrix(*args, "graph").astype("f")
            matrices["date"].append(real[:, :23])
            matrices["hybrid"].append(real[:, :14])
            # Keep the source-side date count and range flags, remove query-to-date match and rank.
            tags = np.array(
                [
                    [
                        len(p),
                        *(
                            int(any(t[2] == kind for t in p))
                            for kind in ("RANGE", "OPEN_END", "SINCE")
                        ),
                    ]
                    for p in article.periods
                ],
                dtype="f",
            )
            matrices["date_tags"].append(np.column_stack([real[:, :14], tags]))
            matrices["no_nearby_block"].append(
                np.column_stack([real[:, :23], real[:, 29:]])
            )
            for name, route in alternative.items():
                article.route = route
                alt = article.matrix(*args, "graph").astype("f")
                assert np.array_equal(real[:, :29], alt[:, :29])
                matrices[name].append(np.column_stack([alt[:, :23], alt[:, 29:]]))
    assert len(seen) == 252 and len(q) == 932
    ids = [r[0] for r in q if r[2]]
    folds = list(GroupKFold(5).split(q, groups=[r[0] for r in q]))
    hits = {}
    for name, parts in matrices.items():
        hits[name] = score(np.vstack(parts), np.asarray(y), q, folds)
        n = int(hits[name].sum())
        if name in prev["hits"]:
            assert n == prev["hits"][name]
        print(name, n, len(ids), flush=True)
    truth = hits["no_nearby_block"]
    mean = np.stack([hits[name] for name in variants]).mean(axis=0)
    result = {
        "articles": len(seen),
        "answerable": len(ids),
        "changed_edges": dict(changed),
        "routed_edges": total,
        "hits": {k: int(v.sum()) for k, v in hits.items()},
        "date_minus_tags": interval(hits["date"] - hits["date_tags"], ids),
        "date_minus_hybrid": interval(hits["date"] - hits["hybrid"], ids),
        "links_without_nearby_minus_date": interval(truth - hits["date"], ids),
        "links_without_nearby_minus_rewire_mean": interval(truth - mean, ids),
    }
    save(Path("results/v4-controls.json"), result)


if __name__ == "__main__":
    main()
