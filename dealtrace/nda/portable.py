"""Export a data-only browser reader and a private build-time parity fixture."""

import gzip
import json
import struct

import numpy as np

from ..bench5.common import ROOT, order, sha
from ..bench5.contract import CHOICES, relationships
from ..bench6.reader import CUES, SCOPE, vector
from ..bench6.screen import TITLES, models, segment
from ..desk.source import NORMALIZER, Document

OUT = ROOT / ".cache/portable"


def example(fit, model, raw):
    doc = Document(raw, "template.txt")
    spans = [doc.cite(*bound) for bound in segment(doc.text)]
    text = [span["quote"] for span in spans]
    links = relationships(text)
    scores = fit.text.run(text)
    ranking = fit.score(scores, links, "graph", doc.id)
    hits = [sorted(order(col)[:3].tolist()) for col in ranking.T]
    x = np.stack(
        [vector(scores[h], [text[i] for i in h], j) for j, h in enumerate(hits)]
    )
    probs = model.head.predict(x[None])[0]
    return {
        "raw": raw.decode("utf-8"),
        "spans": spans,
        "provisions": links,
        "hits": hits,
        "probabilities": probs.tolist(),
    }


def main():
    fit, model, flan = models()
    if flan:
        raise ValueError("The browser reader requires the validated non-FLAN head")
    OUT.mkdir(parents=True, exist_ok=True)
    tree = model.head.tree
    trees = [
        [
            [
                [float(n["value"])]
                if n["is_leaf"]
                else [
                    int(n["feature_idx"]),
                    float(n["num_threshold"]),
                    int(n["left"]),
                    int(n["right"]),
                ]
                for n in branch.nodes
            ]
            for branch in step
        ]
        for step in tree._predictors
    ]
    text = fit.text
    weights = np.column_stack((text.vec.idf_, text.weights)).astype("<f4").tobytes()
    meta = {
        "reader": model.model_hash(),
        "threshold": float(model.threshold),
        "titles": TITLES,
        "claims": model.questions,
        "choices": CHOICES,
        "terms": text.vec.get_feature_names_out().tolist(),
        "bias": text.bias.tolist(),
        "rank": fit.rank["graph"].tolist(),
        "normalizer": NORMALIZER,
        "cues": CUES,
        "scope": {j: [s.pattern for s in group] for j, group in SCOPE.items()},
        "intercept": tree._baseline_prediction.ravel().tolist(),
        "trees": trees,
        "tasks": [
            {
                "classes": t.classes_.tolist(),
                "coef": t.coef_.tolist(),
                "bias": t.intercept_.tolist(),
            }
            for t in model.head.tasks
        ],
    }
    header = json.dumps(meta, allow_nan=False, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    data = gzip.compress(
        struct.pack("<I", len(header)) + header + weights, compresslevel=5, mtime=0
    )
    (OUT / "reader.gz").write_bytes(data)
    original = (ROOT / "dealtrace/nda/example.txt").read_bytes()
    fixtures = [
        original,
        b"\xef\xbb\xbf"
        + original.replace(b"\n", b"\r\n").replace(b"Birch", "Birch 🍃 René".encode()),
        b"1. Agreement.\nExcept for the following:\n(a) public information; (b) disclosures mandated by law.\nSection 4. The parties agree to provide notice.\nUnless permitted by Section 4, no copies may be made.",
        b"All prices are confidential. The contract expires Friday. There is no extension.",
    ]
    (OUT / "examples.json").write_text(
        json.dumps([example(fit, model, x) for x in fixtures])
    )
    print("Browser inference payload", len(data), "bytes", sha(data))


if __name__ == "__main__":
    main()
