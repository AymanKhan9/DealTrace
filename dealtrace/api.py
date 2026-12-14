import json
import os
import re
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import date
from functools import lru_cache
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .case import build_case, snapshot
from .desk.api import router as desk_router
from .graph import digest, passages
from .inbox import Snapshot, index_snapshot
from .nda.api import router as nda_router
from .nda.personal_api import router as personal_router
from .v2.legal import read_graph
from .v2.provenance import fingerprint


@asynccontextmanager
async def lifespan(app):
    mode = os.environ.get("DEALTRACE_GRAPH", "local")
    if mode == "ship":
        from .ship_graph import run

        app.state.case, app.state.graph_receipt = await run("read")
    elif mode == "local":
        app.state.case = await build_case()
        app.state.graph_receipt = {"store": "local"}
    else:
        raise RuntimeError("DEALTRACE_GRAPH must be local or ship")
    yield


app = FastAPI(title="DealTrace", lifespan=lifespan)
app.include_router(desk_router)
app.include_router(nda_router)
app.include_router(personal_router)


@app.middleware("http")
async def protect_preview(request, call_next):
    if (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        and app.state.graph_receipt["store"] == "ship"
    ):
        return JSONResponse(
            {
                "detail": "The Ship preview is read-only. Use the local workspace for graph writes."
            },
            status_code=403,
        )
    return await call_next(request)


@app.get("/api/case")
async def case(effective: date = date(2021, 12, 31), cutoff: date = date(2022, 1, 7)):
    data = app.state.case
    return {
        **{k: v for k, v in data.items() if k != "events"},
        "graph_store": app.state.graph_receipt,
        "inbox_store": app.state.graph_receipt["store"] == "local"
        and not Path(".cache/v4/demo-paused").exists(),
        **snapshot(data["events"], effective.isoformat(), cutoff.isoformat()),
    }


SPLITS = ("v3-test", "v3-dev", "v2-test", "v2-dev", "test", "dev")
counts = {}
counter_lock = Lock()
example_lock = Lock()


def progress(path):
    if not path.exists():
        return 0
    with counter_lock, path.open("rb") as f:
        stat = path.stat()
        inode, offset, count = counts.get(path, (None, 0, 0))
        if inode != stat.st_ino or stat.st_size < offset:
            offset = count = 0
        f.seek(offset)
        while chunk := f.read(1024 * 1024):
            count += chunk.count(b"\n")
        counts[path] = (stat.st_ino, f.tell(), count)
        return count


def summary_data(file):
    if file.exists():
        try:
            return json.loads(file.read_text())
        except json.JSONDecodeError:
            pass
    return {}


def training_status():
    log = Path(".cache/v2-night.log")
    if not log.is_file():
        return None
    with log.open("rb") as f:
        f.seek(max(0, log.stat().st_size - 16000))
        lines = f.read().decode(errors="replace").splitlines()
    for line in reversed(lines):
        if line.endswith(" validation"):
            return 0
        if match := re.fullmatch(r"rank fold [01] (\d+)", line):
            return int(match[1])
        if match := re.fullmatch(r"calibration (\d+)", line):
            return 80 + int(match[1])
    return None


@app.get("/api/results")
def results():
    output = {}
    stage_path = Path(".cache/v2-stage")
    stage = stage_path.read_text().strip() if stage_path.exists() else ""
    for split in SPLITS:
        if split.startswith("v3-"):
            v3stage = Path(".cache/v3-stage")
            current = v3stage.read_text().strip() if v3stage.exists() else ""
        else:
            current = stage
        directory = Path("results") / split
        manifest = summary_data(directory / "run.json")
        if not manifest:
            if split == "v2-dev" and stage:
                output[split] = {
                    "run": {"contracts": 80, "arms": []},
                    "questions": 0,
                    "stage": stage,
                }
            continue
        compact = {
            k: manifest[k]
            for k in ("id", "contracts", "arms", "cached_index", "train_text_overlap")
            if k in manifest
        }
        report = (
            summary_data(directory / "summary.json") if manifest.get("finished") else {}
        )
        if report.get("run") == manifest and (
            not split.startswith(("v2-", "v3-")) or "paired" in report
        ):
            output[split] = {**report, "run": compact}
        else:
            output[split] = {
                "run": compact,
                "questions": progress(directory / "traces.jsonl"),
            }
        if split.startswith(("v2-", "v3-")):
            output[split]["stage"] = current
        if (
            split == "v2-dev"
            and stage == "validation"
            and not output[split]["questions"]
        ):
            output[split]["training"] = training_status()
        if split == "v2-test":
            for suffix in ("all", "2"):
                out = Path("results") / ("v2-test-llm-" + suffix)
                meta = summary_data(out / "run.json")
                if meta.get("source_id") != manifest["id"]:
                    continue
                summary = summary_data(out / "summary.json")
                trace = out / Path(meta["trace"]).name
                output[split]["llm"] = {
                    "target": meta["requested"],
                    "questions": progress(trace),
                    "systems": summary.get("systems")
                    if summary.get("stamp") == meta["stamp"]
                    else None,
                }
                break
    return output


@app.get("/api/timeqa")
def temporal_results():
    cache = Path(".cache/v4")
    current = cache / "stage"
    folder = Path("results/v4-test")
    count = summary_data(folder / "progress.json").get("questions", 0)
    return {
        "stage": current.read_text().strip() if current.exists() else "",
        "encoded": sum(1 for _ in (cache / "features").glob("*.npz")),
        "retrieved": count,
        "answered": sum(1 for _ in (folder / "answers").glob("*.json")),
        "validation": summary_data(Path("results/v4-dev/retrieval.json")) or None,
        "test": summary_data(folder / "summary.json")
        or summary_data(folder / "retrieval.json")
        or None,
    }


index_lock = Lock()


@app.post("/api/inbox/index")
async def index_inbox(snapshot: Snapshot):
    if Path(".cache/v4/demo-paused").exists():
        raise HTTPException(503, "Graph indexing paused during evaluation.")
    if not index_lock.acquire(blocking=False):
        raise HTTPException(409, "An inbox snapshot is already being indexed.")
    try:
        return await index_snapshot(snapshot)
    except Exception as exc:
        raise HTTPException(
            503, "Unable to verify the graph. The browser copy is intact."
        ) from exc
    finally:
        index_lock.release()


class Query(BaseModel):
    text: str = Field(min_length=5, max_length=250000)
    section: str = Field(pattern=r"^[0-9]{1,3}(\.[0-9]{1,3}){0,3}$")


@app.post("/api/trace")
async def trace(q: Query):
    text = q.text.replace("\r\n", "\n").replace("\r", "\n").removeprefix("\ufeff")
    ps = passages(text)
    seeds = [p.id for p in ps if p.section == q.section]
    if not seeds:
        raise HTTPException(
            404, "No heading matched. Use a section number such as 14.6."
        )
    if len(ps) > 1000:
        raise HTTPException(
            422, "Choose a smaller excerpt with fewer than 1,000 passages."
        )
    if Path(".cache/v4/demo-paused").exists():
        raise HTTPException(
            503,
            "New uploads are paused during the local benchmark. The case and reports remain available.",
        )
    ns = "public3" + digest(fingerprint() + text)[:24]
    lookup = {p.id: p.section for p in ps}
    refs = defaultdict(list)
    facts = defaultdict(list)
    for edge in await read_graph(text, ns, demo=True):
        start, end = edge["evidence"]
        edge["quote"] = text[start:end].strip()
        if edge["dst"] in lookup:
            refs[edge["src"]].append(edge)
        else:
            facts[edge["src"]].append(
                {"quote": edge["quote"], "kind": edge["kind"], "start": start}
            )
    paths = {seed: [] for seed in seeds}
    frontier = seeds
    for _ in range(2):
        following = []
        for src in frontier:
            for edge in refs[src]:
                dst = edge["dst"]
                if dst not in paths:
                    paths[dst] = paths[src] + [edge]
                    following.append(dst)
        frontier = following
    return [
        {
            "section": p.section,
            "start": p.start,
            "text": p.text,
            "facts": facts[p.id],
            "path": [
                {
                    "start": lookup[r["src"]],
                    "end": lookup[r["dst"]],
                    "kind": r["kind"],
                    "quote": r["quote"],
                }
                for r in paths[p.id]
            ],
        }
        for p in ps
        if p.id in paths
    ]


@app.get("/api/examples/{split}")
def examples(split: str):
    """First win and loss in file order, including source text for each hit."""
    if split not in SPLITS:
        raise HTTPException(404)
    folder = Path("results") / split
    manifest = summary_data(folder / "run.json")
    if (
        not manifest.get("finished")
        or summary_data(folder / "summary.json").get("run") != manifest
    ):
        raise HTTPException(409, "Run incomplete")
    # An uncached comparison decodes a whole CUAD split. Serialize browser fan-out.
    with example_lock:
        return completed_examples(split, manifest.get("id", manifest["started"]))


@lru_cache(maxsize=8)
def completed_examples(split, run_id):
    from .corpus import contracts
    from .score import complete

    folder = Path("results") / split
    control = "neighbors" if split.startswith(("v2-", "v3-")) else "dense"
    found = {}
    with (folder / "traces.jsonl").open() as log:
        for line in log:
            row = json.loads(line)
            if not row["gold"]:
                continue
            covered = {
                k: complete(row["gold"], v["hits"]) for k, v in row["arms"].items()
            }
            if covered["graph"] == covered[control]:
                continue
            key = "graph" if covered["graph"] else control
            found.setdefault(key, row)
            if len(found) == 2:
                break
    texts = {
        d["title"]: d["paragraphs"][0]["context"]
        for d in contracts(split.endswith("test"))
        if d["title"] in {r["contract"] for r in found.values()}
    }
    for row in found.values():
        text = texts[row["contract"]]
        for arm in row["arms"].values():
            if "passages" in arm:
                arm["hits"] = [
                    {
                        **h,
                        "probability": h["score"],
                        "snippets": [
                            a for a in arm["hits"] if a["start"] == h["start"]
                        ],
                    }
                    for h in arm.pop("passages")
                ]
            for hit in arm["hits"]:
                hit["passage"] = text[hit["start"] : hit["end"]]
                for edge in hit["path"]:
                    if "evidence" in edge:
                        edge["quote"] = text[slice(*edge["evidence"])].strip()
    return found


if Path("web/dist").exists():
    app.mount("/", StaticFiles(directory="web/dist", html=True), name="web")
