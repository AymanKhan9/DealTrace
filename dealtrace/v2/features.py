"""One text index and one matched shortlist. Only R2 reads graph features."""

import re
from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter

import numpy as np
from rank_bm25 import BM25Okapi
from scipy.special import expit

from dealtrace.retrieve import ranks, top, words

from .data import cached_vectors, chunks, query
from .legal import FACTS, contract_graph
from .spans import ALIAS, META, special

POOL = 24
BUDGET = 5
ARM_NAMES = ("dense", "hybrid", "neighbors", "shuffled", "graph")
RELATIONS = (
    "REFERENCES",
    "USES_DEFINITION",
    "EXCEPTION",
    "SHARED_EVENT",
    "SHARED_DATE",
)
CLAUSE_SIGNALS = {
    "CREATES": ("Commitment", "Obligation", "Services"),
    "GRANTS": ("License", "Rights", "Termination"),
    "HAS_DEADLINE": ("Period", "Duration", "Renewal", "Termination", "Notice"),
    "QUALIFIED_BY": (
        "Exception",
        "Control",
        "Assignment",
        "Restriction",
        "License",
        "Exclusivity",
    ),
    "STATES_LIMIT": ("Liability",),
    "MENTIONS_DATE": ("Date",),
    "INTRODUCES_ALIAS": ("Parties",),
    "TRIGGERED_BY": ("Termination", "Control", "Assignment", "Renewal", "Expiration"),
}


@dataclass
class Document:
    ps: list
    parts: list
    values: list
    logits: np.ndarray
    peaks: np.ndarray
    dense: np.ndarray
    lexical: object
    sections: np.ndarray
    headings: list
    tags: list
    graph: object
    build_ms: float
    graph_ms: float


@dataclass
class Sample:
    dense: list
    pool: list
    common: np.ndarray
    nearby: np.ndarray
    shuffled: np.ndarray | None
    relations: np.ndarray | None
    paths: dict

    def matrix(self, arm):
        if arm in ("dense", "hybrid"):
            return self.common
        if arm == "neighbors":
            return np.hstack((self.common, self.nearby))
        if arm == "shuffled":
            return np.hstack((self.common, self.nearby, self.shuffled))
        if arm == "graph":
            return np.hstack((self.common, self.nearby, self.relations))
        raise ValueError(arm)


def norm(v):
    return (v - v.mean()) / (v.std() + 1e-6)


class GraphSignals:
    """Build a read-only projection from the current HydraDB edges for a document."""

    def __init__(self, ps, rows):
        lookup = {p.id: i for i, p in enumerate(ps)}
        self.links = defaultdict(list)
        self.permutation = np.random.default_rng(19).permutation(len(ps))
        hubs = defaultdict(list)
        for edge in rows:
            if edge["src"] not in lookup:
                continue
            i = lookup[edge["src"]]
            typ = edge["kind"]
            if typ == "CONTINUES":
                continue
            if edge["dst"] not in lookup:
                if typ in ("TRIGGERED_BY", "MENTIONS_DATE"):
                    hubs[edge["dst"]].append((i, edge))
                continue
            j = lookup[edge["dst"]]
            if typ in ("SUBJECT_TO", "OVERRIDES", "EXCEPTION_TO"):
                typ = "EXCEPTION"
            if typ not in RELATIONS:
                continue
            self.links[i].append((j, typ, 0, [edge]))
            self.links[j].append((i, typ, 1, [edge]))
        for hub, items in hubs.items():
            if not 2 <= len(items) <= 8:
                continue
            kind = "SHARED_EVENT" if hub.startswith("event:") else "SHARED_DATE"
            for i, a in items:
                for j, b in items:
                    if i != j:
                        self.links[i].append((j, kind, 0, [a, b]))

    def encode(self, pool, signal, shuffled=False):
        neighbor = signal[self.permutation] if shuffled else signal
        mat = np.zeros((len(pool), len(RELATIONS) * 2 + 5), dtype=np.float32)
        paths = {}
        for k, i in enumerate(pool):
            links = self.links[i]
            best = -1
            for j, kind, rev, path in links:
                col = 2 * RELATIONS.index(kind) + rev
                score = neighbor[j]
                mat[k, col] = max(mat[k, col], score)
                if score > best:
                    best = score
                    paths[i] = path
            strengths = [neighbor[j] for j, _, _, _ in links]
            mat[k, -5:] = [
                np.log1p(len(links)),
                max(strengths, default=0),
                sum(strengths) / max(len(links), 1),
                signal[i] * max(strengths, default=0),
                sum(1 for v in strengths if v > 0.5),
            ]
        return mat, paths


async def build(text, reader, enc, run=None):
    start = perf_counter()
    ps = chunks(text)
    dense = cached_vectors(enc, [p.text for p in ps], fresh=bool(run))
    logits, parts, values = reader.transform(ps)
    peaks = np.stack([v.max(axis=0) for v in values])
    lexical = BM25Okapi([words(p.text) or ["_"] for p in ps])
    # Heading context is shared across all rerankers.
    by_section = {}
    for p in ps:
        if p.section:
            heading = re.split(
                r"[.:\n]", p.text[len(p.section) :].lstrip(". \t"), maxsplit=1
            )[0][:75]
            by_section.setdefault(p.section, set(words(heading)))
    groups = defaultdict(list)
    for i, p in enumerate(ps):
        groups[p.section or p.id].append(i)
    sections = np.zeros((len(ps), 3), dtype=int)
    for group in groups.values():
        for offset, i in enumerate(group):
            sections[i] = (group[0], offset, len(group))
    headings = [by_section.get(p.section, set()) for p in ps]
    tags = [
        {tag for _, tag, pattern in FACTS if pattern.search(p.text)}
        | ({"INTRODUCES_ALIAS"} if p.start < 1800 and ALIAS.search(p.text) else set())
        for p in ps
    ]
    mid = perf_counter()
    graph = GraphSignals(ps, await contract_graph(text, run))
    return Document(
        ps,
        parts,
        values,
        logits,
        peaks,
        dense,
        lexical,
        sections,
        headings,
        tags,
        graph,
        1000 * (mid - start),
        1000 * (perf_counter() - mid),
    )


def sample(doc, cat, q, j, vec, graph="train"):
    sem = doc.dense @ vec
    lexical = doc.lexical.get_scores(words(query(cat, q)))
    dr, lr = ranks(sem), ranks(lexical)
    fusion = 1 / (dr + 10) + 1 / (lr + 10)
    scores = doc.logits[:, j]
    peak = doc.peaks[:, j]
    n = len(sem)
    # Every learned arm gets the identical 24 ids. Include dense top five
    # so the same text-only reader can also score pure vector retrieval.
    direct = top(sem)[:BUDGET]
    prefix = list(range(min(n, 2))) if cat in META else []
    order = top(scores + 0.35 * peak + 12 * fusion)
    pool = list(dict.fromkeys(prefix + direct + top(fusion)[:9] + order))[:POOL]
    specials = np.array([bool(special(doc.ps[i], cat)) for i in pool])
    indices = np.array(pool)
    cat_words = set(words(cat))
    head = [len(doc.headings[i] & cat_words) / len(cat_words) for i in pool]
    lengths = [len(doc.ps[i].text) / 800 for i in pool]
    meta = cat in META
    common = np.column_stack(
        [
            scores[indices],
            peak[indices],
            norm(scores)[indices],
            norm(peak)[indices],
            1 / ranks(scores)[indices],
            1 / ranks(peak)[indices],
            sem[indices],
            norm(sem)[indices],
            1 / dr[indices],
            norm(lexical)[indices],
            1 / lr[indices],
            fusion[indices],
            head,
            lengths,
            indices / n,
            indices == 0,
            meta * (indices < 2),
            meta * (indices == 0),
            [
                sum(
                    any(term in cat for term in CLAUSE_SIGNALS[tag])
                    for tag in doc.tags[i]
                )
                for i in pool
            ],
            specials,
            specials * (indices < 2),
            np.full(len(pool), meta),
            np.full(len(pool), scores.max()),
        ]
    ).astype("f")
    signal = expit(0.7 * scores + 0.3 * peak + 1.5)
    padded = np.pad(signal, 2)
    near = np.column_stack([padded[indices + d] for d in (0, 1, 3, 4)])
    first, position, size = doc.sections[indices].T
    nearby = np.column_stack(
        [
            near,
            near.max(1),
            near.mean(1),
            near.max(1) * signal[indices],
            signal[first],
            np.log1p(position),
            np.log1p(size),
        ]
    )
    relations, shuffled, paths = None, None, {}
    if graph in ("train", "graph"):
        relations, paths = doc.graph.encode(pool, signal)
    if graph in ("train", "shuffled"):
        shuffled, _ = doc.graph.encode(pool, signal, shuffled=True)
    return Sample(direct, pool, common, nearby, shuffled, relations, paths)


def targets(ps, pool, gold):
    intervals = [(a["answer_start"], a["answer_start"] + len(a["text"])) for a in gold]
    return np.array(
        [
            int(any(ps[i].start < b and a < ps[i].end for a, b in intervals))
            for i in pool
        ]
    )
