"""Full V6 inference with SelfGraph extraction on device and verified Ship edges."""

import asyncio
import io
from pathlib import Path

import joblib
from selfgraph import SelfGraph
from selfgraph.stores.sqlite import SQLiteStore

from ..bench5.common import sha
from ..bench5.contract import Clauses, Source, node, relationships
from ..bench5.retrieval import Retrieval
from ..bench6.screen import findings, models, segment
from ..corpus import fetch
from ..desk.source import Document
from ..graph import ingest
from ..language import MODELS

PINNED = {
    "ranker": "9a4fc7751ab15868cbacffef093e51de531d4df64f88ff1499549450294e8a55",
    "reader": "c8ed145a8b5633e0938a88b2daa0da3e7bb316e7256792d8eaac5c2eb07a657f",
}


class Capture(Clauses):
    relations = None

    async def extract(self, document):
        data = await super().extract(document)
        self.relations = data.relations
        return data


async def extract(source):
    capture = Capture(source)
    async with SelfGraph(
        store=SQLiteStore(":memory:"),
        namespace="personal_nda",
        extractor=capture,
        redact=False,
    ) as g:
        await ingest(g, source.text, "local_nda")
    indices = {node(i): i for i in range(len(source.bounds))}
    links = []
    for r in capture.relations:
        a, b = indices[r.from_entity], indices[r.to_entity]
        cite = r.evidence[0]
        if (
            source.bounds[a] != [cite.start_offset, cite.end_offset]
            or cite.quote != source.text[cite.start_offset : cite.end_offset]
        ):
            raise ValueError("Source reference mismatch")
        links.append((a, r.type, b))
    if sorted(links) != relationships(source.spans):
        raise ValueError("Incomplete extraction")
    return sorted(links)


class VerifiedFit:
    """Supply read-back edges to the frozen ranker without editing the benchmark."""

    def __init__(self, model, links):
        self.model = model
        self.text = model.text
        self.classify = model.classify
        self.links = links

    def score(self, raw, expected, arm, key):
        if expected != self.links:
            raise ValueError("Retrieval and verified edges differ")
        return self.model.score(raw, self.links, arm, key)


def evaluate(raw, fmt, transfer, fit, head):
    doc = Document(raw, "local." + fmt)
    source = Source(0, doc.text, segment(doc.text))
    links = asyncio.run(extract(source))
    collection = None
    verified = []
    if links:
        verified, collection = transfer([list(e) for e in links])
        if verified != links:
            raise ValueError("Ship returned a different graph")
    retrieval = Retrieval(VerifiedFit(fit, verified), head.questions)
    result = asyncio.run(retrieval.infer(source, "personal", live=False))
    result["graph"] = verified
    report = findings(doc, source, result, fit, head)
    return {"report": report, "collection": collection}


def trusted_weights(path, name):
    data = path.read_bytes()
    if sha(data) != PINNED[name]:
        raise ValueError("Unrecognized V6 weights. Extract the original package again.")
    return joblib.load(io.BytesIO(data))


def packaged_engine():
    directory = Path(__file__).resolve().parents[2] / "models"
    fit = trusted_weights(directory / "ranker.bin", "ranker")
    head = trusted_weights(directory / "reader.bin", "reader")
    for key, (name, rev, weights, tok) in MODELS.items():
        url = f"https://huggingface.co/Xenova/{name}/resolve/{rev}/"
        fetch(key + "-tokenizer.json", url + "tokenizer.json", tok)
        fetch(key + "-model_quantized.onnx", url + "onnx/model_quantized.onnx", weights)

    def run(raw, fmt, transfer):
        return evaluate(raw, fmt, transfer, fit, head)

    return run


def workspace_engine(raw, fmt, transfer):
    fit, head, extra = models()
    if extra:
        raise ValueError("Incompatible reader")
    return evaluate(raw, fmt, transfer, fit, head)
