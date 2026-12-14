"""Fit a clause classifier exclusively on CUAD training passages."""

import re
from collections import defaultdict

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier

from .graph import passages


def grouped(para):
    rows = {}
    for qa in para["qas"]:
        cat = re.sub(r"_\d+$", "", qa["id"].rsplit("__", 1)[1])
        row = rows.setdefault(
            cat, {"id": qa["id"], "question": qa["question"], "answers": []}
        )
        row["answers"].extend(a for a in qa["answers"] if a not in row["answers"])
    return rows


def features(p):
    return ("prefixstart " * 3 if p.start < 1200 else "") + p.text


class Reader:
    def __init__(self, training):
        examples = []
        labels = defaultdict(list)
        for doc in training:
            para = doc["paragraphs"][0]
            ps = passages(para["context"])
            examples.extend(map(features, ps))
            for cat, q in grouped(para).items():
                locs = [
                    (a["answer_start"], a["answer_start"] + len(a["text"]))
                    for a in q["answers"]
                ]
                labels[cat].extend(
                    int(any(p.start < j and i < p.end for i, j in locs)) for p in ps
                )
        self.vec = TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=4,
            max_features=65000,
            sublinear_tf=True,
            dtype=np.float32,
        )
        x = self.vec.fit_transform(examples)
        self.weights = {}
        for cat, y in labels.items():
            model = SGDClassifier(
                loss="log_loss",
                random_state=19,
                alpha=0.000015,
                max_iter=30,
                tol=0.0001,
                class_weight={0: 1, 1: 8},
            ).fit(x, y)
            self.weights[cat] = (model.coef_[0], model.intercept_[0])

    def logits(self, ps, cat):
        w, b = self.weights[cat]
        return self.vec.transform(list(map(features, ps))) @ w + b


def extract(p, cat):
    # Verbatim excerpts. Metadata tends to be much shorter than a clause.
    patterns = {
        "Document Name": r"(?im)^[^\n]{0,72}\b(?:agreement|contract|lease|amendment)\b[ \t]*$",
        "Agreement Date": r"(?i)\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}",
        "Governing Law": r"(?i)laws? of (?:the )?(?:state of )?([a-z ]{2,35}?)(?:[,.;]|\s+(?:without|applicable|excluding|and|as|irrespective|regardless)\b)",
    }
    if cat in patterns and (m := re.search(patterns[cat], p.text)):
        raw = m[1] if m.lastindex else m[0]
        return raw.strip(), p.start + m.start(1 if m.lastindex else 0) + len(raw) - len(
            raw.lstrip()
        )
    return p.text.strip(), p.start + len(p.text) - len(p.text.lstrip())
