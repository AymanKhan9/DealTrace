"""Train on NDA evidence only. All predictions consumed by stacking models are out of fold."""

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC

from .common import order, sha
from .contract import relationships

LEARNED = ("text", "nearby", "shuffled", "graph")


def labels(src, gold):
    y = np.zeros((len(src.bounds), len(gold)), dtype=np.int8)
    for j, (c, ix) in enumerate(gold):
        y[ix, j] = c
    return y


class Text:
    def __init__(self, docs, ys):
        self.vec = TfidfVectorizer(
            strip_accents="unicode",
            ngram_range=(1, 2),
            min_df=2,
            sublinear_tf=True,
            max_features=60000,
            dtype=np.float64,
        )
        x = self.vec.fit_transform([t for d in docs for t in d.spans])
        y = np.vstack(ys)
        weights = []
        offset = []
        for col in y.T:
            for target in (col > 0, col == 1, col == 2):
                if target.sum() < 2:
                    weights.append(np.zeros(x.shape[1]))
                    offset.append(-2.0)
                else:
                    model = LinearSVC(
                        C=1.0,
                        class_weight={0: 1.0, 1: 8.0},
                        dual=True,
                        random_state=59,
                        max_iter=1700,
                    ).fit(x, target.astype(int))
                    weights.append(model.coef_[0])
                    offset.append(model.intercept_[0])
        self.weights = np.asarray(weights).T.copy()
        self.bias = np.asarray(offset)

    def run(self, spans):
        return (self.vec.transform(spans) @ self.weights + self.bias).reshape(
            len(spans), -1, 3
        )


def shifted(scores, delta):
    v = np.full_like(scores, -2.0)
    if delta > 0:
        v[delta:] = scores[:-delta]
    else:
        v[:delta] = scores[-delta:]
    return v


def features(raw, links, arm, key):
    a = raw[:, :, 0]
    block = [
        a,
        a * a.clip(-1, 1),
        a - a.max(axis=0),
        np.maximum(raw[:, :, 1], raw[:, :, 2]),
    ]
    if arm != "text":
        for step in (1, -1, 2, -2):
            block.append(shifted(a, step).clip(-1, 3))
    if arm in ("graph", "shuffled"):
        rng = np.random.default_rng(int(sha("graph-shuffle5" + key)[:8], 16))
        n = len(a)
        # Keep the source and edge type, reassign each destination to a non-self node.
        rels = [
            (i, k, (i + int(rng.integers(1, n))) % n if arm == "shuffled" else j)
            for i, k, j in links
        ]
        for kinds in (
            ("GOVERNED_BY", "EXCEPTION"),
            ("REFERENCES", "HEADING"),
            ("SIBLING",),
        ):
            parent = np.full_like(a, -2.0)
            child = np.full_like(a, -2.0)
            sib = np.full_like(a, -2.0)
            for i, k, j in rels:
                if k in kinds:
                    parent[i] = np.maximum(parent[i], a[j])
                    child[j] = np.maximum(child[j], a[i])
            for i, k, j in rels:
                if k in kinds:
                    sib[i] = np.maximum(sib[i], child[j])
            block.extend([parent.clip(-1, 3), child.clip(-1, 3), sib.clip(-1, 3)])
    return np.stack(block, axis=2)


def reader_features(raw):
    # Uses only the passages selected for this request, in no particular rank order.
    return np.r_[np.max(raw, axis=0), np.mean(raw, axis=0)]


class Models:
    def __init__(self, docs, truth):
        y = [labels(d, g) for d, g in zip(docs, truth, strict=True)]
        samples = [None] * len(docs)
        for fold in range(3):
            train = [i for i, d in enumerate(docs) if int(d.key[:8], 16) % 3 != fold]
            text = Text([docs[i] for i in train], [y[i] for i in train])
            for i, d in enumerate(docs):
                if i not in train:
                    samples[i] = text.run(d.spans)
            del text
            print("OOF", fold, flush=True)
        self.readers = []
        for j in range(y[0].shape[1]):
            inp = [reader_features(s[order(s[:, j, 0])[:3], j]) for s in samples]
            self.readers.append(
                LogisticRegression(C=1, max_iter=400).fit(inp, [t[j][0] for t in truth])
            )
        self.rank = {}
        target = np.vstack(y).ravel() > 0
        links = [relationships(d.spans) for d in docs]
        for arm in LEARNED:
            m = np.concatenate(
                [
                    features(r, l, arm, d.key)
                    for r, l, d in zip(samples, links, docs, strict=True)
                ]
            )
            x = m.reshape(len(target), -1)
            model = LogisticRegression(C=0.2, solver="lbfgs", max_iter=200).fit(
                x, target
            )
            self.rank[arm] = model.coef_[0]
            del m, x
        self.text = Text(docs, y)

    def classify(self, raw, j):
        return int(self.readers[j].predict([reader_features(raw)])[0])

    def score(self, raw, links, arm, key):
        return features(raw, links, arm, key) @ self.rank[arm]
