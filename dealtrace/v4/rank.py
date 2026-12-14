"""Article-local retrieval. Fit identical learners on progressively richer evidence."""

import re
import time
from collections import defaultdict

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.ensemble import HistGradientBoostingClassifier

from dealtrace.graph import digest

from .source import passages
from .timeline import dates, query_time

ARMS = ("dense", "hybrid", "date", "nearby", "shuffled", "graph")
TOP = 3


def tok(s):
    return re.findall(r"\w+", s.lower())


def ranks(x):
    return np.argsort(np.argsort(-x, kind="stable"), kind="stable") + 1


def local(periods, q):
    if not q or not periods:
        return [0, 0, 0, 0, 0, 0, 0, 0]
    a, b = q

    def values(p):
        lo, hi, k = p[:3]
        gap = max(a - hi, lo - b, 0)
        return [
            1 / (1 + gap / 12),
            int(lo <= a <= b <= hi),
            (a - lo) / 12,
            (b - hi) / 12,
            int(k == "RANGE"),
            int(k == "OPEN_END"),
            int(k == "SINCE"),
            len(periods),
        ]

    return max(map(values, periods))


def context_features(near, core, temporal):
    if not near:
        return [0.0] * 6
    return [
        max(core[j, 0] for j in near),
        max(core[j, 2] for j in near),
        max(core[j, 4] for j in near),
        max(temporal[j, 0] for j in near),
        max(temporal[j, 1] for j in near),
        len(near),
    ]


def bounds(own, previous, following):
    estimates = []
    for a, b, kind in own:
        next_start = min((x for x, _, _ in following if x > a), default=None)
        prior_end = max((y for _, y, _ in previous if y < b), default=None)
        if kind in ("AT", "OPEN_START") and next_start and next_start - a <= 1200:
            estimates.append((a, next_start - 1, "INFERRED"))
        if kind == "OPEN_END" and prior_end and b - prior_end <= 1200:
            estimates.append((prior_end + 1, b, "INFERRED"))
    if not own and previous and following:
        lo = max(x for x, _, _ in previous)
        hi = min(x for x, _, _ in following) - 1
        if lo <= hi and hi - lo <= 1200:
            estimates.append((lo, hi, "BRACKET"))
    return estimates


class Article:
    def __init__(self, text, rows):
        self.spans = passages(text)
        self.text = text
        self.parts = [text[a:b] for a, b in self.spans]
        self.bm = BM25Okapi([tok(p) for p in self.parts])
        self.periods = [list(dates(p)) for p in self.parts]
        self.route = defaultdict(lambda: defaultdict(list))
        self.anchors = defaultdict(list)
        self.rows = defaultdict(list)
        self.seed = int(digest(text)[:12], 16)
        for r in rows:
            i = int(r["src"].split(":e")[1])
            self.rows[i].append(r)
            if r["dst"].startswith("period:"):
                x, y = r["dst"].split(":t")[1].split("x")
                self.anchors[i].append((int(x), int(y), r["kind"]))
            else:
                j = int(r["dst"].split(":e")[1])
                self.route[i][r["kind"]].append(j)

    def links(self, core, temporal, q, shuffle):
        # Permute the chronology attached to graph nodes, preserving the local date baseline.
        n = len(self.parts)
        perm = np.arange(n)
        if shuffle:
            rng = np.random.default_rng(self.seed)
            dated = sorted(self.anchors)
            perm[dated] = rng.permutation(dated)
        traversed = [self.anchors.get(perm[i], []) for i in range(n)]
        clock = np.array([local(p, q) for p in traversed])
        features = []
        for i in range(n):
            items = []
            route = self.route[i]
            for kind in ("PREVIOUS_DATED", "NEXT_DATED", "LIST_HEADER", "SAME_NAME"):
                adjacent = route.get(kind, [])
                items.extend(context_features(adjacent, core, clock))
            # Bounds inferred from other dated events are hints, never asserted as facts.
            own = traversed[i]
            previous = [
                p for j in route.get("PREVIOUS_DATED", []) for p in traversed[j]
            ]
            following = [p for j in route.get("NEXT_DATED", []) for p in traversed[j]]
            inferred = bounds(own, previous, following)
            items.extend(local(inferred, q)[:4])
            items.append(int(not own and bool(inferred)))
            features.append(items)
        f = np.array(features)
        best = np.maximum(clock[:, 1], f[:, -4]) + np.maximum(clock[:, 0], f[:, -5])
        return np.column_stack([f, (best > 0) / ranks(best)])

    def matrix(self, q, d, c, arm):
        n = len(d)
        bm = self.bm.get_scores(tok(q))
        dr, br, cr = map(ranks, (d, bm, c))
        fusion = 1 / (10 + dr) + 1 / (10 + br)
        core = np.column_stack(
            [
                d,
                1 / dr,
                bm,
                1 / br,
                c,
                1 / cr,
                fusion,
                1 / ranks(fusion),
                c - c.max(),
                d - d.max(),
                bm - bm.max(),
                np.arange(n) / n,
                [len(p) for p in self.parts],
                [p.lstrip().startswith("-") for p in self.parts],
            ]
        )
        if arm == "hybrid":
            return core
        when = query_time(q)
        temporal = np.array([local(p, when) for p in self.periods])
        flat = np.column_stack(
            [core, temporal, (temporal[:, 0] > 0) / ranks(temporal[:, 0])]
        )
        if arm == "date":
            return flat
        near = np.array(
            [
                context_features(
                    [j for j in range(max(i - 2, 0), min(n, i + 3)) if j != i],
                    core,
                    temporal,
                )
                for i in range(n)
            ]
        )
        adjacent = np.column_stack([flat, near])
        if arm == "nearby":
            return adjacent
        return np.column_stack(
            [adjacent, self.links(core, temporal, when, arm == "shuffled")]
        )

    def trace(self, i):
        hops = []
        for r in self.rows[i]:
            path = [r]
            if r["dst"].startswith("event:"):
                j = int(r["dst"].split(":e")[1])
                path.extend(e for e in self.rows[j] if e["dst"].startswith("period:"))
            hops.append(path)
        return hops

    def retrieve(self, q, d, c, times, models):
        results = {}
        for arm in ARMS:
            t = time.perf_counter()
            if arm == "dense":
                score = d
            else:
                x = self.matrix(q, d, c, arm)
                score = models[arm].decision_function(x.astype("f"))
            selected = np.argsort(-score, kind="stable")[:TOP]
            hits = [
                {
                    "span": self.spans[i],
                    "score": float(score[i]),
                    "paths": self.trace(i) if arm == "graph" else [],
                }
                for i in selected
            ]
            results[arm] = {
                "hits": hits,
                "ms": (time.perf_counter() - t) * 1000
                + float(times[0])
                + (0 if arm == "dense" else float(times[1])),
            }
        return results


def offsets(row):
    return [
        (a, b)
        for a, b, s in zip(row["from"], row["end"], row["targets"], strict=True)
        if s and b > a
    ]


def labels(spans, row):
    return [any(i <= a < b <= j for a, b in offsets(row)) for i, j in spans]


WIDTH = {"hybrid": 14, "date": 23, "nearby": 29}


def train(items):
    real = []
    shuffled = []
    ys = []
    for article, rows, encoded in items:
        for n, (_, row) in enumerate(rows):
            ys.extend(labels(article.spans, row))
            args = (row["question"], encoded["dense"][n], encoded["cross"][n])
            real.append(article.matrix(*args, "graph").astype("f"))
            shuffled.append(
                article.matrix(*args, "shuffled")[:, WIDTH["nearby"] :].astype("f")
            )
    x = np.vstack(real)
    real.clear()
    models = {}
    for arm in ARMS[1:]:
        features = x[:, : WIDTH.get(arm)]
        if arm == "shuffled":
            features = np.column_stack([x[:, : WIDTH["nearby"]], np.vstack(shuffled)])
        models[arm] = HistGradientBoostingClassifier(
            max_iter=85,
            max_leaf_nodes=12,
            min_samples_leaf=30,
            learning_rate=0.08,
            l2_regularization=1,
            early_stopping=False,
            random_state=42,
        ).fit(features, ys)
    return models
