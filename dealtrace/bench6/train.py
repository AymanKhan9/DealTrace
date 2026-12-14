"""Training and grouped diagnostics. Never loads development or test records."""

import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score

from ..bench5.common import save, sha
from .crossfit import CACHE, group, key, oof
from .prompts import calibration, signature
from .reader import Correction, Head, cases, centered, normalized


def base(x, y, train, hold):
    p = np.zeros((*y[hold].shape, 3))
    for j in range(17):
        m = LogisticRegression(alpha=1, max_iter=400).fit(x[train, j, :6], y[train, j])
        p[:, j, m.classes_] = m.predict_proba(x[hold, j, :6])
    return normalized(p)


def split_indices(docs):
    # Evaluate a second-stage head inside one held word fold at a time.
    # Neither side uses a word model fit to any of that fold's contracts.
    for fold in range(3):
        part = np.array([i for i, d in enumerate(docs) if group(d) == fold])
        for k in range(2):
            left = np.array(
                [int(sha("inner6" + docs[i].key)[:8], 16) % 2 == k for i in part]
            )
            yield part[~left], part[left]


def measures(probs, labels):
    p = probs.reshape(-1, 3)
    y = labels.ravel()
    target = p.argmax(axis=1)
    return {
        "accuracy": float(accuracy_score(y, target)),
        "macro_f1": float(
            f1_score(y, target, average="macro", labels=[0, 1, 2], zero_division=0)
        ),
        "log_loss": float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1)).mean()),
    }


def cross_scores(docs, x, y):
    outputs = {
        k: np.zeros((*y.shape, 3)) for k in ["linear", "local", "pooled", "reader"]
    }
    for train, hold in split_indices(docs):
        clf = Head(x[train], y[train])
        a, b = clf.components(x[hold])
        outputs["linear"][hold] = base(x, y, train, hold)
        outputs["local"][hold] = a
        outputs["pooled"][hold] = b
        outputs["reader"][hold] = clf.predict(x[hold])
    return outputs


def stamp():
    return sha(
        key()
        + signature()
        + sha(Path(__file__).read_bytes())
        + sha(Path(__file__).with_name("reader.py").read_bytes())
    )


class Reader:
    def __init__(self):
        start = time.perf_counter()
        q, docs, truth, raw = oof()
        self.questions = q
        x, y = cases(docs, truth, raw)
        outputs = cross_scores(docs, x, y)
        self.scores = {k: measures(v, y) for k, v in outputs.items()}
        print("Training-only scores", self.scores, flush=True)
        cal = calibration(q, docs, raw)
        ix = list(cal)
        logits = np.asarray(list(cal.values()))
        self.flan = LogisticRegression(alpha=1, max_iter=400).fit(
            centered(logits).reshape(-1, 3), y[ix].ravel()
        )
        self.head = Head(x, y)
        self.correction = Correction(outputs["reader"][ix], logits, y[ix])
        self.threshold = float(np.quantile(outputs["reader"].max(axis=-1), 0.25))
        self.stats = {
            "contracts": len(docs),
            "calibration_contracts": len(ix),
            "word_groups": len({d.key for d in docs}),
            "risk_threshold": self.threshold,
            "source": stamp(),
            "diagnostics": self.scores,
            "fit_seconds": time.perf_counter() - start,
        }

    def predict(self, x, logits):
        p = self.head.predict(x)
        return {
            "reader": p,
            "combined": self.correction.predict(p, logits),
            "calibrated": self.flan.predict_proba(
                centered(logits).reshape(-1, 3)
            ).reshape(-1, 17, 3),
        }

    def model_hash(self):
        import hashlib

        h = hashlib.sha256()
        h.update(stamp().encode())
        for obj in [*self.head.tasks, self.flan]:
            for v in (obj.coef_, obj.intercept_, obj.classes_):
                h.update(np.ascontiguousarray(v).tobytes())
        for v in [self.correction.w, self.correction.mu, np.array([self.threshold])]:
            h.update(v.tobytes())
        for iteration in self.head.tree._predictors:
            for tree in iteration:
                for col in tree.nodes.dtype.names:
                    h.update(tree.nodes[col].tobytes())
        h.update(self.head.tree._baseline_prediction.tobytes())
        return h.hexdigest()


def trained():
    path = CACHE / f"reader-{stamp()[:18]}.joblib"
    if not path.exists():
        clf = Reader()
        joblib.dump(clf, path.with_suffix(".part"))
        path.with_suffix(".part").replace(path)
        save(path.with_suffix(".json"), {**clf.stats, "model_hash": clf.model_hash()})
    return joblib.load(path)


if __name__ == "__main__":
    from .train import trained as fit_reader

    model = fit_reader()
    print("Trained", model.model_hash(), model.stats)
