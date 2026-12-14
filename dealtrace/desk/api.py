import os
import sqlite3
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .ledger import Busy, Claim, Review, Room, Withdrawal
from .practice import seed
from .source import MAX_BYTES, suggest
from .verify import bundle

RoomName = Literal["practice", "local"]


async def protect(request: Request):
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1"}
        or request.app.state.graph_receipt["store"] != "local"
        or request.url.hostname
        not in (
            "localhost",
            "127.0.0.1",
            "::1",
        )
    ):
        raise HTTPException(403, "The review room only runs locally.")
    if request.method != "GET" and request.headers.get("X-DealTrace") != "desk":
        raise HTTPException(403, "Open the review room to make changes.")
    try:
        yield
    except Busy as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except sqlite3.OperationalError:
        raise HTTPException(
            409, "The ledger is busy or unavailable. Refresh before retrying."
        ) from None


router = APIRouter(prefix="/api/desk/{room}", dependencies=[Depends(protect)])


def open_room(room, rev=None):
    return Room(Path(os.getenv("DEALTRACE_DESK_ROOT", "var/desk")), room, rev)


@router.get("")
def read(room: RoomName, asof: date, cutoff: date):
    with open_room(room) as ledger:
        return ledger.view(str(asof), str(cutoff))


@router.get("/sources/{key}")
def source(room: RoomName, key: str):
    with open_room(room) as ledger:
        doc, info = ledger.document(key)
        return {**info, "text": doc.text, "suggestions": suggest(doc.text)}


@router.post("/sources")
async def add_source(
    room: RoomName, rev: int, request: Request, name: str, arrival: date
):
    if room == "practice":
        raise HTTPException(403, "Use the local room for your own documents.")
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Select a document up to 5 MiB.")
        buf.extend(chunk)
    with open_room(room, rev) as ledger:
        return {"id": ledger.source(bytes(buf), name, str(arrival)).id}


@router.post("/preview")
def preview(room: RoomName, rev: int, asof: date, cutoff: date, claim: Claim):
    with open_room(room) as ledger:
        if len(ledger.events) != rev:
            raise Busy("The room has changed. Refresh to see the latest evidence.")
        return ledger.preview(claim, str(asof), str(cutoff))


@router.post("/facts")
async def add_fact(room: RoomName, rev: int, claim: Claim):
    with open_room(room, rev) as ledger:
        return await ledger.confirm(claim)


@router.post("/reviews")
async def review(room: RoomName, rev: int, asof: date, cutoff: date, review: Review):
    with open_room(room, rev) as ledger:
        await ledger.review(review, str(asof), str(cutoff))


@router.post("/withdrawals")
async def withdraw(room: RoomName, rev: int, withdrawal: Withdrawal):
    with open_room(room, rev) as ledger:
        await ledger.withdraw(withdrawal)


@router.post("/example")
async def example(room: RoomName, rev: int):
    with open_room(room, rev) as ledger:
        await seed(ledger)


@router.get("/handoff.zip")
def export(room: RoomName, asof: date, cutoff: date, rev: int):
    with open_room(room) as ledger:
        if len(ledger.events) != rev:
            raise Busy("Refresh before exporting.")
        data = bundle(ledger, str(asof), str(cutoff))
        return Response(
            data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="DealTrace-{room}-{asof}.zip"',
                "Cache-Control": "no-store",
            },
        )
