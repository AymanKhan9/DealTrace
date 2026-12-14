"""Training/validation smoke test. No official test file."""

import asyncio
import time

from .common import elapsed
from .contract import read
from .flan import Flan
from .prep import trained
from .retrieval import Retrieval


async def main():
    q, docs, _ = read("dev")
    fit, run = trained()
    r = Retrieval(fit, q)
    f = Flan()
    for doc in docs[:2]:
        start = time.perf_counter()
        result = await r.infer(doc, run)
        print(
            "Doc",
            doc.id,
            len(doc.bounds),
            "links",
            len(result["graph"]),
            result["build_ms"],
            "total",
            elapsed(start),
            flush=True,
        )
        start = time.perf_counter()
        for j, row in enumerate(result["rows"]):
            f.logits(q[j], [doc.spans[i] for i in row["graph"]["hits"]])
        print("FLAN ms/request", elapsed(start) / len(q), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
