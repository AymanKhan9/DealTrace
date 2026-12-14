"""Conditional passage selection with auditable, contract-local pair evidence."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import permutations

import numpy as np
from scipy.special import expit

from dealtrace.graph import digest
from dealtrace.retrieve import top, words
from dealtrace.v2.features import BUDGET, RELATIONS
from dealtrace.v2.spans import select

JOINT = ("bundle", "neighbors", "shuffled", "graph")
ARMS = ("dense", "hybrid", *JOINT)
PAIR_TYPES = (*RELATIONS, "COMMON_DEFINITION", "COMMON_REFERENCE")


class PairIndex:
    """Project current SelfGraph paths. Suppress high fan-out co-citation hubs."""

    def __init__(self, graph):
        self.routes = defaultdict(dict)
        targets = defaultdict(list)
        for i, links in graph.links.items():
            for j, kind, reverse, path in links:
                self.routes[i].setdefault(j, {})[kind] = path
                if not reverse and kind in ("USES_DEFINITION", "REFERENCES"):
                    targets[kind, j].append((i, path[0]))
        for (kind, _), entries in targets.items():
            if not 2 <= len(entries) <= 12:
                continue
            name = (
                "COMMON_DEFINITION" if kind == "USES_DEFINITION" else "COMMON_REFERENCE"
            )
            for (i, a), (j, b) in permutations(entries, 2):
                if i != j:
                    self.routes[i].setdefault(j, {})[name] = [a, b]

    def project(self, pool, shuffled):
        flags = np.zeros((len(pool), len(pool), len(PAIR_TYPES)), dtype=np.float32)
        paths = {}
        cols = {v: i for i, v in enumerate(pool)}
        for row, i in enumerate(pool):
            for j, routes in self.routes.get(i, {}).items():
                col = cols.get(j)
                if col is None or col == row:
                    continue
                for kind, path in routes.items():
                    flags[row, col, PAIR_TYPES.index(kind)] = 1
                    if not shuffled:
                        paths.setdefault((row, col), path)
        if shuffled:
            # Keep every candidate's outgoing count by type and exclude self-pairs.
            rng = np.random.default_rng(
                int(digest("pair-shuffle-19:" + str(pool))[:16], 16)
            )
            for i in range(len(pool)):
                others = np.delete(np.arange(len(pool)), i)
                flags[i, others] = flags[i, rng.permutation(others)]
        return flags, paths


@dataclass
class Context:
    semantic: np.ndarray
    lexical: np.ndarray
    nearby: np.ndarray
    graph: np.ndarray | None
    shuffled: np.ndarray | None
    paths: dict

    def matrix(self, x, chosen, arm):
        """Each row measures the next candidate against the entire current set."""
        sim = self.semantic[:, chosen]
        lex = self.lexical[:, chosen]
        distances = self.nearby[:, chosen, :]
        position = np.column_stack(
            [x.nearby, distances[:, 0, :], distances.max(axis=1)]
        )
        if arm == "bundle":
            position.fill(0)
        conditional = np.zeros((len(x.pool), len(PAIR_TYPES) + 2))
        if arm in ("graph", "shuffled"):
            links = self.graph if arm == "graph" else self.shuffled
            pairs = links[:, chosen, :]
            conditional = np.column_stack(
                [pairs.max(axis=1), pairs[:, 0].max(axis=1), pairs.sum(axis=(1, 2))]
            )
        fields = [
            x.common,
            sim[:, 0],
            sim.max(axis=1),
            sim.mean(axis=1),
            lex[:, 0],
            lex.max(axis=1),
            lex.mean(axis=1),
            position,
            conditional,
        ]
        return np.column_stack(fields).astype(np.float32)


def vocabulary(ps):
    mapping = {}
    bits = []
    for p in ps:
        mask = 0
        for token in words(p.text):
            mask |= 1 << mapping.setdefault(token, len(mapping))
        bits.append(mask)
    return bits


def context(ps, dense, bits, index, pool, arm="train"):
    ids = np.asarray(pool)
    vectors = dense[ids]
    distance = ids[:, None] - ids[None, :]
    sections = np.asarray([ps[i].section for i in ids])
    same = (sections[:, None] == sections[None, :]) & (sections[:, None] != "")
    positional = np.stack(
        [
            distance == 1,
            distance == -1,
            abs(distance) == 2,
            1 / (1 + abs(distance)),
            same,
        ],
        axis=-1,
    )
    real = fake = None
    paths = {}
    if arm in ("train", "graph"):
        real, paths = index.project(pool, False)
    if arm in ("train", "shuffled"):
        fake, _ = index.project(pool, True)
    terms = [bits[i] for i in pool]
    lexical = np.array(
        [
            [(v & w).bit_count() / max((v | w).bit_count(), 1) for w in terms]
            for v in terms
        ]
    )
    return Context(vectors @ vectors.T, lexical, positional, real, fake, paths)


def linear(model, features):
    return features @ model["weight"] + model["bias"]


def selection(arm, x, ctx, logits, model=None):
    """Always retain the strongest direct candidate in the learned systems."""
    if arm == "dense":
        return [(x.pool.index(i), None, []) for i in x.dense]
    best = top(logits)
    if arm == "hybrid":
        return [(i, None, []) for i in best[:BUDGET]]
    chosen = [best[0]]
    selected = [(chosen[0], None, [])]
    while len(chosen) < min(BUDGET, len(x.pool)):
        scores = linear(model, ctx.matrix(x, chosen, arm))
        scores[chosen] = -np.inf
        i = int(np.argmax(scores))
        links = []
        if arm == "graph":
            for j in chosen:
                if (i, j) in ctx.paths:
                    links = ctx.paths[i, j]
                    break
        selected.append((i, float(scores[i]), links))
        chosen.append(i)
    return selected


def decode(doc, cat, j, arm, x, selected, logits, threshold):
    """Freeze V2's hybrid confidence for every shared passage across retrievers."""
    hits = []
    passages = []
    for slot, utility, path in selected:
        i = x.pool[slot]
        p = doc.ps[i]
        logit = float(logits[slot]) - threshold
        passages.append(
            {
                "start": p.start,
                "end": p.end,
                "path": path,
                "score": float(expit(logit)),
                "selection_logit": utility,
            }
        )
        for k, piece in enumerate(select(p, cat, doc.parts[i], doc.values[i][:, j])):
            offset = piece.start - p.start
            if (
                not piece.text
                or offset < 0
                or p.text[offset : offset + len(piece.text)] != piece.text
            ):
                raise ValueError("Unverifiable span")
            hits.append(
                {
                    "start": p.start,
                    "end": p.end,
                    "answer_start": piece.start,
                    "text": piece.text,
                    "path": path,
                    "probability": float(expit(logit - 1.4 * k)),
                }
            )
    chars = sum(p["end"] - p["start"] for p in passages)
    if (
        len({p["start"] for p in passages}) != min(BUDGET, len(x.pool))
        or chars > BUDGET * 800
    ):
        raise ValueError("Context budget violation")
    return {
        "hits": sorted(hits, key=lambda h: h["probability"]),
        "passages": passages,
        "characters": chars,
        "candidates": len(selected) if arm == "dense" else len(x.pool),
    }
