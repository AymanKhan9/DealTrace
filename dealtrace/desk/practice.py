"""Illustrative data, never mixed with a live room."""

from .ledger import Claim, Review
from .source import suggest

DATE = "2026-06-30"
LICENSE = b"""<html><body><h1>Northwind Bio / Product license</h1>
<p>Illustrative agreement for DealTrace practice.</p>
<p>2.1 Northwind Bio hereby grants to Arbor Health an exclusive US commercialization right for Atlas effective January 1, 2025.</p>
<p>2.2 Northwind Bio hereby grants to Cedar Labs an exclusive European distribution right for Atlas effective January 1, 2025.</p>
<p>8.4 Assignment requires prior written consent of Northwind Bio.</p></body></html>"""
TRANSFER = b"""<html><body><h1>Exhibit 12 / Assignment</h1><p>Illustrative exhibit for DealTrace practice.</p>
<p>Arbor Health hereby assigns to Meridian Pharma all rights under section 2.1 of the Northwind Bio license effective May 15, 2026.</p>
<p>Northwind Bio hereby consents to the assignment by Arbor Health to Meridian Pharma effective May 15, 2026.</p></body></html>"""


async def seed(room):
    if room.events or room.name != "practice":
        raise ValueError("Practice data can only be loaded in an empty practice room.")
    doc = room.source(LICENSE, "01 · Atlas license.htm", "2025-01-10")
    grants = [s for s in suggest(doc.text) if s["role"] == "grant"]
    for label, s in zip(
        ("US commercialization", "European distribution"), grants, strict=True
    ):
        grant = await room.confirm(
            Claim(source=doc.id, label=label, analyst="Jamie Chen", **s)
        )
        clause = next(c for c in suggest(doc.text) if c["role"] == "restriction")
        await room.confirm(
            Claim(
                source=doc.id,
                right=grant["right"],
                analyst="Jamie Chen",
                **{**clause, "effective": None},
            )
        )
    for row in room.view(DATE, DATE)["rows"]:
        await room.review(
            Review(
                key=row["key"],
                reviewer="Jamie Chen",
                action="approved",
                note="Illustrative sign-off on the original license.",
            ),
            DATE,
            DATE,
        )
    room.source(TRANSFER, "02 · New assignment.htm", "2026-06-25")
