"""All methods see the same exact sentence/list-item boundaries supplied by ContractNLI."""

import re
import time

import numpy as np
from rank_bm25 import BM25Okapi

from ..language import Encoder
from .common import elapsed, order, rr
from .contract import relationships, stored
from .learn import LEARNED

ARMS = ("dense", "bm25", "hybrid", "reranked", "trained", *LEARNED)
K = 3


def words(text):
    return re.findall("[a-z0-9]+", text.lower())


def by_length(model, texts):
    idx = sorted(
        range(len(texts)),
        key=lambda i: (
            len(texts[i]) if isinstance(texts[i], str) else sum(map(len, texts[i]))
        ),
    )
    return model([texts[i] for i in idx])[np.argsort(idx)]


class Retrieval:
    def __init__(self, fit, questions):
        self.fit = fit
        self.questions = questions
        self.dense = Encoder("embed")
        self.rerank = Encoder("rerank")
        start = time.perf_counter()
        self.qv = self.dense(questions)
        self.query_ms = elapsed(start) / len(questions)

    async def infer(self, d, run, live=True):
        start = time.perf_counter()
        texts = d.spans
        bm = BM25Okapi([words(s) for s in texts])
        bm_build = elapsed(start)
        start = time.perf_counter()
        emb = by_length(self.dense, texts)
        embed_build = elapsed(start)
        start = time.perf_counter()
        raw = self.fit.text.run(texts)
        domain_build = elapsed(start)
        start = time.perf_counter()
        if live:
            links, ns = await stored(d, run)
        else:
            links, ns = relationships(texts), "local-dev"
        graph_build = elapsed(start)
        timings = {}
        start = time.perf_counter()
        dense = self.qv @ emb.T
        timings["dense"] = elapsed(start) / len(self.questions) + self.query_ms
        start = time.perf_counter()
        bm25 = np.array([bm.get_scores(words(q)) for q in self.questions])
        timings["bm25"] = elapsed(start) / len(self.questions)
        start = time.perf_counter()
        fusion = np.array([rr(v) + rr(b) for v, b in zip(dense, bm25, strict=True)])
        timings["hybrid"] = (
            timings["dense"] + timings["bm25"] + elapsed(start) / len(self.questions)
        )
        start = time.perf_counter()
        pairs = [(j, i) for j, row in enumerate(fusion) for i in order(row)[:8]]
        scores = by_length(
            self.rerank, [(self.questions[j], texts[i]) for j, i in pairs]
        )
        ce = np.full_like(fusion, -np.inf)
        for (j, i), s in zip(pairs, scores, strict=True):
            ce[j, i] = s
        mixed = np.asarray([2 * rr(r) + f for r, f in zip(ce, fusion, strict=True)])
        mixed[~np.isfinite(ce)] = -np.inf
        timings["reranked"] = timings["hybrid"] + elapsed(start) / len(self.questions)
        results = {"dense": dense, "bm25": bm25, "hybrid": fusion, "reranked": mixed}
        for arm in LEARNED:
            start = time.perf_counter()
            results[arm] = self.fit.score(raw, links, arm, d.key).T
            timings[arm] = elapsed(start) / len(self.questions)
        # Every structure ablation shares precisely the same sparse, dense and CE prior.
        prior = 4.0 * np.where(np.isfinite(mixed), mixed, fusion)
        results["trained"] = results["text"].copy()
        timings["trained"] = timings["text"]
        for arm in ("trained", "nearby", "shuffled", "graph"):
            results[arm] += prior
            timings[arm] += timings["reranked"]
        rows = []
        for j in range(len(self.questions)):
            record = {}
            for arm, rank in results.items():
                start = time.perf_counter()
                hits = order(rank[j])[:K].tolist()
                # The same secondary reader, without link or rank features.
                guess = self.fit.classify(raw[hits, j], j)
                record[arm] = {
                    "hits": hits,
                    "pred": guess,
                    "ms": elapsed(start) + timings[arm],
                    "retrieval_ms": timings[arm],
                }
            rows.append(record)
        return {
            "doc": d.id,
            "source": d.key,
            "rows": rows,
            "graph": links,
            "namespace": ns,
            "build_ms": {
                "bm25": bm_build,
                "dense": embed_build,
                "graph": graph_build,
                "text": domain_build,
            },
        }
