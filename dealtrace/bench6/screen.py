"""Local single-document inference. No benchmark labels are required by the worker."""

import asyncio
import contextlib
import json
import re
import sys

import joblib
import numpy as np

from ..bench5.common import OUT, load, sha
from ..bench5.contract import CHOICES, Source
from ..bench5.flan import Flan
from ..bench5.prep import model_key
from ..bench5.retrieval import Retrieval
from ..desk.source import MAX_BYTES, NORMALIZER, Document
from .crossfit import CACHE
from .reader import vector
from .train import stamp

TITLES = (
    "Marking confidential information",
    "Secrecy of negotiations",
    "Reverse engineering",
    "Independent development",
    "Third-party sources",
    "Intellectual property rights",
    "Return or destruction",
    "Permission to copy",
    "Non-solicitation",
    "Survival after termination",
    "Technical information only",
    "Retention after return",
    "Oral disclosures",
    "Permitted use",
    "Employee access",
    "External advisers",
    "Notice of compelled disclosure",
)

BREAK = re.compile(
    r"\n+|(?<=[.!?;])\s+(?=[A-Z(\d•])|(?<!\s)\s+(?=\([a-z0-9]{1,3}\)\s)", re.MULTILINE
)


def segment(text):
    if len(text) > 180000:
        raise ValueError("Choose an NDA with up to 180,000 readable characters.")
    bounds = []
    cursor = 0
    for stop in [*[match.start() for match in BREAK.finditer(text)], len(text)]:
        s = text[cursor:stop]
        a = cursor + len(s) - len(s.lstrip())
        b = cursor + len(s.rstrip())
        cursor = stop
        if a >= b:
            continue
        while b - a > 1500:
            end = text.rfind(" ", a + 600, a + 1501)
            if end < 0:
                end = a + 1500
            bounds.append([a, end])
            a = end
            while a < b and text[a].isspace():
                a += 1
        if a < b:
            if bounds and re.fullmatch(
                r"(?:section\s+)?\d+(?:\.\d+)*\.",
                text[slice(*bounds[-1])],
                re.IGNORECASE,
            ):
                bounds[-1][1] = b
            else:
                bounds.append([a, b])
    if not 3 <= len(bounds) <= 600:
        raise ValueError("Use an NDA with 3 to 600 sentences or list items.")
    return bounds


def models():
    path = CACHE / f"reader-{stamp()[:18]}.joblib"
    previous = CACHE.parent / "bench5" / f"models-{model_key()[:18]}.pkl"
    spec = OUT / "v6-validation/run.json"
    results = OUT / "v6-validation/summary.json"
    if not all(p.is_file() for p in (path, previous, spec, results)):
        raise ValueError(
            "The local reader is not ready. Finish make v6-validation first."
        )
    plan = load(spec)["spec"]
    report = load(results)
    if report["run"] != sha(json.dumps(plan, sort_keys=True)) or plan["plan"][
        "v5_fit"
    ] != sha(previous.read_bytes()):
        raise ValueError("The local retriever and validation receipt differ.")
    head = joblib.load(path)
    if head.model_hash() != plan["plan"]["reader_hash"]:
        raise ValueError("Reader weights do not match validation.")
    return joblib.load(previous), head, bool(report["flan_adds_value"])


async def screen(raw, name):
    doc = Document(raw, name)
    source = Source(0, doc.text, segment(doc.text))
    fit, head, add_llm = models()
    retriever = Retrieval(fit, head.questions)
    run = await retriever.infer(source, "local-screen-v6-" + doc.id, live=True)
    return findings(doc, source, run, fit, head, add_llm)


def findings(doc, source, run, fit, head, add_llm=False):
    s = source.spans
    m = fit.text.run(s)
    chosen = [sorted(row["graph"]["hits"]) for row in run["rows"]]
    quoted = [[s[i] for i in hits] for hits in chosen]
    x = np.asarray([vector(m[hits], quoted[j], j) for j, hits in enumerate(chosen)])
    probs = head.head.predict(x[None, :, :])[0]
    priority = probs.max(axis=1) < head.threshold
    if add_llm:
        flan = Flan()
        z = [
            flan.logits(q, spans)[0]
            for q, spans in zip(head.questions, quoted, strict=True)
        ]
        probs = head.correction.predict(probs, np.asarray(z))
    rows = []
    for j, (hits, p) in enumerate(zip(chosen, probs, strict=True)):
        result = CHOICES[int(p.argmax())]
        rows.append(
            {
                "index": j,
                "title": TITLES[j],
                "claim": head.questions[j],
                "verdict": result,
                "priority": bool(priority[j]),
                "confidence": float(p.max()),
                "hits": hits,
                "links": [
                    list(t) for t in run["graph"] if t[0] in hits and t[2] in hits
                ],
            }
        )
    return {
        "source_sha256": doc.id,
        "text_sha256": doc.hash,
        "normalizer": NORMALIZER,
        "model": head.model_hash(),
        "flan": add_llm,
        "text": doc.text,
        "spans": [doc.cite(a, b) for a, b in source.bounds],
        "rows": rows,
        "links": len(run["graph"]),
        "provisions": run["graph"],
        "threshold": head.threshold,
    }


if __name__ == "__main__":
    try:
        source_bytes = sys.stdin.buffer.read(MAX_BYTES + 1)
        with contextlib.redirect_stdout(sys.stderr):
            result = asyncio.run(screen(source_bytes, "source." + sys.argv[1]))
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
        raise SystemExit(65) from None
