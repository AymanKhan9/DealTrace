"""Diagnostics confined to the training documents. No scoring or model selection on test data."""

import numpy as np

from .crossfit import oof
from .reader import cases
from .train import cross_scores, measures

if __name__ == "__main__":
    q, docs, truth, raw = oof()
    x, y = cases(docs, truth, raw)
    s = cross_scores(docs, x, y)
    for k, p in s.items():
        print(k, measures(p, y))
    for j, question in enumerate(q):
        print(
            j,
            question[:18],
            *[
                round(measures(p[:, j], y[:, j])["accuracy"] * 100, 1)
                for p in s.values()
            ],
        )
    print("Cue and lexical joint head ablation")
    short = x.copy()
    short[:, :, 16:45] = 0
    short[:, :, 62:] = 0
    ablated = cross_scores(docs, short, y)
    print(measures(ablated["reader"], y))
    permuted = np.random.default_rng(6091).permutation(y, axis=0)
    control = cross_scores(docs, x, permuted)
    print("Shuffled verdict sanity check", measures(control["reader"], permuted))
