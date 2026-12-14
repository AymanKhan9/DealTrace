"""Two-fold out-of-fold supervision and efficient multiscale clause classification."""

import json
import os
from time import perf_counter

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier

from dealtrace.graph import digest
from dealtrace.reader import features, grouped

from .data import ROOT, chunks, paragraph, split
from .provenance import fingerprint
from .spans import pieces


def key_for(docs):
    return digest(fingerprint() + json.dumps([d["title"] for d in docs]))


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    joblib.dump(obj, tmp)
    tmp.replace(path)


class LocalReader:
    def __init__(self, docs):
        examples = []
        self.cats = sorted(grouped(paragraph(docs[0])))
        labels = []
        for doc in docs:
            para = paragraph(doc)
            qs = grouped(para)
            ps = chunks(para["context"])
            starts = np.array([p.start for p in ps])
            ends = np.array([p.end for p in ps])
            label = np.zeros((len(ps), len(self.cats)), dtype=np.uint8)
            span_labels = {}
            for j, cat in enumerate(self.cats):
                for a in qs[cat]["answers"]:
                    s = a["answer_start"]
                    e = s + len(a["text"])
                    label[(starts < e) & (ends > s), j] = 1
                    # Training-only gold snippets teach the same model short answers.
                    span_labels.setdefault(
                        (s, e), np.zeros(len(self.cats), dtype=np.uint8)
                    )[j] = 1
            examples.extend(features(p) for p in ps)
            labels.extend(label)
            for (s, e), target in span_labels.items():
                examples.append(para["context"][s:e])
                labels.append(target)
        self.vec = TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=3,
            max_features=70000,
            sublinear_tf=True,
            dtype=np.float32,
        )
        X = self.vec.fit_transform(examples)
        y = np.asarray(labels)
        weights = []
        bias = []
        for j in range(len(self.cats)):
            if not y[:, j].any():
                weights.append(np.zeros(X.shape[1], dtype=np.float32))
                bias.append(-12)
                continue
            clf = SGDClassifier(
                loss="log_loss",
                random_state=19,
                alpha=0.000015,
                max_iter=24,
                tol=0.0001,
                class_weight={0: 1, 1: 8},
            ).fit(X, y[:, j])
            weights.append(clf.coef_[0])
            bias.append(clf.intercept_[0])
        self.weights = np.ascontiguousarray(np.array(weights, dtype=np.float32).T)
        self.bias = np.array(bias, dtype=np.float32)

    def transform(self, ps):
        parts = [pieces(p) for p in ps]
        matrix = self.vec.transform(
            [features(p) for p in ps] + [s.text for group in parts for s in group]
        )
        logits = matrix @ self.weights + self.bias
        passage = logits[: len(ps)]
        scores = np.split(
            logits[len(ps) :], np.cumsum([len(row) for row in parts])[:-1]
        )
        return passage, parts, scores


def folds(base, rank):
    for i in range(2):
        yield base + rank[1 - i :: 2], rank[i::2]
    yield base + rank, []


def reader(docs):
    path = ROOT / "readers" / (key_for(docs) + ".joblib")
    if not path.exists():
        model = LocalReader(docs)
        save(path, vars(model))
        return model
    model = LocalReader.__new__(LocalReader)
    vars(model).update(joblib.load(path))
    return model


if __name__ == "__main__":
    base, rank, cal, dev = split()
    print(
        "base, rank, calibration, validation", len(base), len(rank), len(cal), len(dev)
    )
    for i, (docs, _) in enumerate(folds(base, rank)):
        t = perf_counter()
        model = reader(docs)
        print(
            "reader", i, model.weights.shape, round(perf_counter() - t, 1), flush=True
        )
