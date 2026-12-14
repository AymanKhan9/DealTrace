"""Position-aware shared candidate policy. Feature order is fixed by the V2 scorer."""

import numpy as np
from scipy.special import expit

from dealtrace.retrieve import ranks, top, words
from dealtrace.v2.data import query
from dealtrace.v2.features import BUDGET, CLAUSE_SIGNALS, POOL, Sample, norm
from dealtrace.v2.spans import META, special


def shortlist(prefix, direct, fusion, order):
    # Reserve room for nearby continuations around the first three reader hits.
    protected = list(dict.fromkeys(prefix + direct + fusion[:9] + order))[:18]
    adjacent = [
        i + d
        for distance in (1, 2)
        for i in order[:3]
        for d in (distance, -distance)
        if 0 <= i + d < len(order)
    ]
    return list(dict.fromkeys(protected + adjacent + order))[:POOL]


def sample(doc, cat, q, j, vec):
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
    pool = shortlist(prefix, direct, top(fusion), order)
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
    return Sample(direct, pool, common, nearby, None, None, {})
