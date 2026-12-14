"""Quick selection diagnostics confined to the first 20 validation contracts."""

import asyncio
from collections import Counter

from dealtrace.language import Encoder
from dealtrace.score import complete, metrics
from dealtrace.v2.data import paragraph, query, split
from dealtrace.v2.features import build
from dealtrace.v2.model import reader
from dealtrace.v2.ranking import queries, question_vector

from .bundles import ARMS, PairIndex, context, decode, selection, vocabulary
from .candidates import sample
from .training import models


async def pilot():
    base, rank, cal, dev = split()
    enc = Encoder("embed")
    anchor, thresholds, joint, _ = await models(base, rank, cal, enc)
    model = reader(base + rank)
    rows = []
    differences = Counter()
    for d, item in enumerate(dev[:20]):
        doc = await build(paragraph(item)["context"], model, enc)
        index = PairIndex(doc.graph)
        bits = vocabulary(doc.ps)
        for j, (cat, q) in enumerate(queries(item)):
            vec = question_vector(enc, query(cat, q["question"]))
            x = sample(doc, cat, q["question"], j, vec)
            logits = anchor.decision_function(x.common)
            ctx = context(doc.ps, doc.dense, bits, index, x.pool)
            outputs = {}
            for arm in ARMS:
                chosen = selection(arm, x, ctx, logits, joint.get(arm))
                threshold = thresholds["dense" if arm == "dense" else "hybrid"][cat]
                outputs[arm] = decode(doc, cat, j, arm, x, chosen, logits, threshold)
                outputs[arm]["ms"] = 0
            gold = q["answers"]
            rows.append({"arms": outputs, "id": q["id"], "gold": gold})
            if gold:
                graph = complete(gold, outputs["graph"]["hits"])
                for key in ("hybrid", "neighbors", "shuffled"):
                    other = complete(gold, outputs[key]["hits"])
                    if graph != other:
                        differences[(key, "win" if graph else "loss")] += 1
        print("pilot", d + 1, flush=True)
    print(differences)
    for arm in ARMS:
        scores = metrics(rows, arm)
        print(
            arm,
            {k: round(scores[k], 5) for k in ("complete", "multi", "aupr", "accuracy")},
        )


if __name__ == "__main__":
    asyncio.run(pilot())
