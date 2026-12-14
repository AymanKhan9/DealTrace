"""Loopback-only screening through the same capped, exclusive worker as evaluation."""

import asyncio
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from ..desk.api import protect
from ..desk.source import MAX_BYTES, Document

router = APIRouter(prefix="/api/nda", dependencies=[Depends(protect)])
ROOT = Path(__file__).resolve().parents[2]


async def work(data, extension):
    process = await asyncio.create_subprocess_exec(
        "bash",
        "scripts/v6-bench.sh",
        "screen",
        extension,
        cwd=ROOT,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(data), timeout=240)
    except (TimeoutError, asyncio.CancelledError) as exc:
        if process.returncode is None:
            process.terminate()
            await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise HTTPException(
            504,
            "Screening took too long. Check the local database and try a shorter document.",
        ) from None
    if process.returncode == 75:
        raise HTTPException(
            503,
            "The local worker is busy or low on memory. Retry after evaluation finishes.",
        )
    if process.returncode == 65:
        raise HTTPException(
            422,
            "Check the document length and format, and ensure make v6-validation has completed.",
        )
    if process.returncode != 0:
        raise HTTPException(
            503,
            "The reader could not finish. Check the local HydraDB node and model setup.",
        )
    return json.loads(out)


@router.post("/screen")
async def analyze(request: Request, kind: Literal["txt", "html", "example"]):
    if kind == "example":
        data = Path(__file__).with_name("example.txt").read_bytes()
        kind = "txt"
    else:
        data = bytearray()
        async for piece in request.stream():
            if len(piece) + len(data) > MAX_BYTES:
                raise HTTPException(413, "Select a file of at most 5 MiB.")
            data.extend(piece)
        data = bytes(data)
    Document(data, "source." + kind)
    return JSONResponse(await work(data, kind), headers={"Cache-Control": "no-store"})
