import re

import numpy as np
from rank_bm25 import BM25Okapi
from scipy.special import expit

from .graph import passages, walk
from .reader import extract

BUDGET = 5
ARMS = ("dense", "hybrid", "neighbors", "no_continuations", "graph")


def words(text):
    return re.findall(r"[a-z0-9]{2,}", text.lower())


def top(xs):
    return np.argsort(-np.asarray(xs), kind="stable").tolist()


def ranks(scores):
    return np.argsort(top(scores)) + 1


def candidates(arm, ps, order, routes):
    # Hybrid is the edge-off arm. Every reranker sees exactly the same
    # number of candidates. Backfill with direct hits when expansion is sparse.
    base = order[:16]
    seeds = base[:BUDGET]
    if arm == "neighbors":
        extra = [i for i in order[16:] if any(abs(i - j) <= 2 for j in seeds)]
    elif arm in ("graph", "no_continuations"):
        extra = [i for i in order[16:] if ps[i].id in routes]
        priority = {"REFERENCES": 0, "USES_DEFINITION": 1, "CONTINUES": 2}
        extra.sort(
            key=lambda i: (
                len(routes[ps[i].id]),
                priority[routes[ps[i].id][-1]["kind"]],
            )
        )
    else:
        extra = []
    return list(dict.fromkeys(base + extra[:8] + order))[:24]


class Index:
    def __init__(self, text, embed, reader, cross):
        self.ps = [p for p in passages(text) if p.text.strip()]
        self.embed, self.reader, self.cross = embed, reader, cross
        self.vectors = embed([p.text for p in self.ps])
        self.lexical = BM25Okapi([words(p.text) for p in self.ps])

    async def answer(self, arm, cat, question, g, ns):
        query = cat + ". " + question.split("Details: ")[-1]
        dense = self.vectors @ self.embed([query])[0]
        hits = top(dense)[:BUDGET]
        routes = {}
        if arm != "dense":
            lex = self.lexical.get_scores(words(query))
            fusion = 1 / (10 + ranks(lex)) + 1 / (10 + ranks(dense))
            order = top(fusion)
            if arm in ("graph", "no_continuations"):
                routes = await walk(
                    g,
                    ns,
                    [self.ps[i].id for i in order[:BUDGET]],
                    continuations=arm == "graph",
                )
            pool = candidates(arm, self.ps, order, routes)
            routes = {
                self.ps[i].id: routes[self.ps[i].id]
                for i in pool
                if i not in order[:16] and self.ps[i].id in routes
            }
            scores = (
                self.reader.logits([self.ps[i] for i in pool], cat) + fusion[pool] * 12
            )
            hits = [pool[i] for i in top(scores)[:BUDGET]]
        ps = [self.ps[i] for i in hits]
        cls = self.reader.logits(ps, cat)
        logits = self.cross([(query, p.text) for p in ps])
        probs = expit(cls + 0.18 * np.clip(logits, -9, 9) - 0.3)
        out = []
        for p, score in zip(ps, probs):
            span, offset = extract(p, cat)
            out.append(
                {
                    "text": span,
                    "probability": float(score),
                    "start": p.start,
                    "end": p.end,
                    "answer_start": offset,
                    "path": routes.get(p.id, []),
                }
            )
        return out, len(pool) if arm != "dense" else len(hits)
