"""Verify the binding of exported citations to the original NDA, without a model or DB."""

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

from ..bench5.contract import CHOICES, relationships
from ..bench6.screen import TITLES, segment
from ..desk.source import NORMALIZER, Document

# Compact JSON array of the 17 ordered ContractNLI training hypotheses.
CLAIMS_HASH = "4c19d7c9b455c3cf756ad7dfaa66b8cb4335567206894f3725f5e1a449785c9c"


def claims_hash(rows):
    questions = json.dumps([r["claim"] for r in rows], separators=(",", ":"))
    return hashlib.sha256(questions.encode()).hexdigest()


def verify(doc, export):
    rep = export["report"]
    if (doc.id, doc.hash, doc.text, NORMALIZER) != (
        rep["source_sha256"],
        rep["text_sha256"],
        rep["text"],
        rep["normalizer"],
    ):
        raise ValueError("Original or normalized text changed")
    cites = [doc.cite(a, b) for a, b in segment(doc.text)]
    if rep["spans"] != cites:
        raise ValueError("Source offsets or text changed")
    edges = relationships([c["quote"] for c in cites])
    if (
        len(edges) != rep["links"]
        or [list(edge) for edge in edges] != rep["provisions"]
    ):
        raise ValueError("Provision links changed")
    if claims_hash(rep["rows"]) != CLAIMS_HASH:
        raise ValueError("Claim wording or order changed")
    for j, (item, title) in enumerate(zip(rep["rows"], TITLES, strict=True)):
        hits = item["hits"]
        if (
            type(item["index"]) is not int
            or j != item["index"]
            or item["title"] != title
            or item["verdict"] not in CHOICES
            or len(set(hits)) != 3
            or len(hits) != 3
            or any(type(i) is not int or not 0 <= i < len(cites) for i in hits)
            or sorted(hits) != hits
        ):
            raise ValueError("Malformed finding")
        if item["links"] != [list(t) for t in edges if t[0] in hits and t[2] in hits]:
            raise ValueError("Broken provision link")
    if not isinstance(export["reviews"], dict):
        raise TypeError("Missing review entries")
    for i, review in export["reviews"].items():
        if i not in {str(n) for n in range(len(TITLES))} or review["decision"] not in [
            *CHOICES,
            "Escalate",
        ]:
            raise ValueError("Invalid review")
        note = review["note"]
        if (
            not isinstance(note, str)
            or len(note.encode("utf-16-le")) > 3000
            or (
                review["decision"] != rep["rows"][int(i)]["verdict"]
                and not note.strip()
            )
            or datetime.fromisoformat(review["at"]).tzinfo is None
        ):
            raise ValueError("Review requires a timestamp and a note for changes")
    return {
        "source": doc.id,
        "source_spans": len(cites),
        "provision_links_checked": len(edges),
        "references_checked": len(TITLES) * 3,
        "review_entries": len(export["reviews"]),
        "scope": "Checked claim wording, citations, links and review structure. Verdicts and reviewer identity are not authenticated.",
    }


def main():
    source, bundle = map(Path, sys.argv[1:])
    result = verify(
        Document(source.read_bytes(), source.name),
        json.loads(bundle.read_text()),
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, TypeError, OSError) as exc:
        raise SystemExit(f"Cannot verify this export. {exc}") from None
