import asyncio

import pytest
from pydantic import ValidationError
from selfgraph import SelfGraph
from selfgraph.stores.sqlite import SQLiteStore

from dealtrace.graph import digest
from dealtrace.inbox import Snapshot, index_snapshot


def claim(to="Buyer LLC", scope="full"):
    quote = f"Regnum Corp. assigns its rights to {to} effective January 10, 2022."
    text = "Transfer exhibit 📄\n" + quote
    return {
        "id": "doc-" + digest(text),
        "title": "Transfer",
        "text": text,
        "quote": quote,
        "from": "Regnum Corp.",
        "to": to,
        "scope": scope,
        "effective": "2022-01-10",
        "available": "2022-01-14",
        "example": True,
    }


def test_confirmed_inbox(tmp_path):
    def factory(namespace, extractor):
        return SelfGraph(
            store=SQLiteStore(str(tmp_path / "inbox.sqlite")),
            namespace=namespace,
            extractor=extractor,
            redact=False,
        )

    a, b = claim(), claim("Another firm", "partial")

    def index(items):
        return asyncio.run(index_snapshot(Snapshot(claims=items), factory))

    receipt = index([a, b])
    assert receipt["verified"] == sorted([a["id"], b["id"]])
    assert index([b, a]) == receipt
    assert index([a])["namespace"] != receipt["namespace"]


def test_inbox_rejects_bad_evidence():
    for partial in [
        {"to": "Absent"},
        {"text": "New text"},
        {"effective": "2022-01-11"},
        {"quote": "Missing excerpt"},
    ]:
        with pytest.raises(ValidationError):
            Snapshot(claims=[claim() | partial])
    with pytest.raises(ValidationError):
        Snapshot(claims=[claim(), claim()])
