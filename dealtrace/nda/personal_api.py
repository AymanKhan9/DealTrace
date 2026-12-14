"""Serve personal controls only from the local workspace on its own origin."""

import asyncio
import fcntl
import http.client
import json
import secrets
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from scripts import personal

from .ship_reader import workspace_engine

router = APIRouter()
ROOT = Path(__file__).resolve().parents[2]
TOKEN = secrets.token_hex(32)
LOCK = threading.Lock()
HEADERS = {
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
}


def allowed(request):
    return (
        request.app.state.graph_receipt.get("store") == "local"
        and request.client
        and request.client.host in ("127.0.0.1", "::1")
        and request.url.hostname == "127.0.0.1"
        and request.url.scheme == "http"
    )


@router.get("/browser/", include_in_schema=False)
def browser(request: Request):
    path = ROOT / "web" / "dist" / "browser" / "index.html"
    if not path.is_file():
        raise HTTPException(404, "Build the browser package first.")
    page = path.read_bytes()
    if allowed(request):
        page = personal.local_page(page, TOKEN, True)
    return HTMLResponse(page, headers=HEADERS)


def full(raw, fmt, transfer):
    with (ROOT / ".cache" / "benchmark.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise personal.Problem(
                "The local worker is busy. Try again after evaluation."
            ) from None
        available = int(
            Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]
        )
        if available < 3584 * 1024:
            raise personal.Problem(
                "Free at least 3.5 GiB of available memory to run V6."
            )
        return workspace_engine(raw, fmt, transfer)


def run(packet):
    with LOCK:
        return personal.dispatch(packet, personal.ship, personal.vault_path(), full)


@router.post("/personal", include_in_schema=False)
async def operate(request: Request):
    if not (
        allowed(request)
        and request.headers.get("origin") == "http://" + request.headers["host"]
        and request.headers.get("content-type") == "application/json"
        and secrets.compare_digest(
            request.headers.get("x-local-session", "").encode(), TOKEN.encode()
        )
    ):
        raise HTTPException(403, "Reopen the local browser edition.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 7000000:
            raise HTTPException(413, "Request too large.")
        body.extend(chunk)
    try:
        result = await asyncio.to_thread(run, json.loads(body))
        return JSONResponse(result, headers=HEADERS)
    except personal.Problem as exc:
        return JSONResponse({"message": str(exc)}, status_code=422, headers=HEADERS)
    except (
        ValueError,
        TypeError,
        OSError,
        AttributeError,
        RuntimeError,
        KeyError,
        http.client.HTTPException,
    ):
        return JSONResponse(
            {
                "message": "Could not complete this action. Verify the source and connection. Check Ship before retrying a write."
            },
            status_code=502,
            headers=HEADERS,
        )
