import json
import os
import re
import secrets
import sqlite3
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from selfgraph import NotFoundError

from .graph import index
from .projection import (
    active,
    assess,
    check_history,
    decisions,
    digest,
    encode,
    findings,
    snapshot,
)
from .source import NORMALIZER, Document, anchors, canon, validate_consent


class Form(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, str_max_length=180
    )


class Claim(Form):
    source: str
    start: int
    end: int
    role: Literal[
        "grant",
        "assignment",
        "consent",
        "recital",
        "partial",
        "conditional",
        "restriction",
    ]
    effective: date | None = None
    executed: date | None = None
    filed: date | None = None
    sender: str = ""
    recipient: str = ""
    section: str = ""
    label: str = ""
    right: str = ""
    target: str = ""
    analyst: str = Field(min_length=2)


class Review(Form):
    key: str
    reviewer: str = Field(min_length=2)
    action: Literal["approved", "requested"]
    note: str = ""


class Withdrawal(Form):
    target: str
    reviewer: str = Field(min_length=2)
    note: str = Field(min_length=3)


class Busy(ValueError):
    pass


class Room:
    def __init__(self, root, name, rev=None, project=index):
        if name not in {"local", "practice"}:
            raise ValueError("Unknown room.")
        self.root = root
        self.name = name
        self.rev = rev
        self.project = project

    def __enter__(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.root / (self.name + ".sqlite")
        self.db = sqlite3.connect(path, timeout=0.1, isolation_level=None)
        try:
            os.chmod(path, 0o600)
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, entry TEXT NOT NULL)"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, raw BLOB NOT NULL)"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS meta(id INTEGER PRIMARY KEY, ns TEXT NOT NULL)"
            )
            if not self.db.execute("SELECT 1 FROM meta").fetchone():
                self.db.execute(
                    "INSERT OR IGNORE INTO meta VALUES(1,?)",
                    ("desk5" + secrets.token_hex(12),),
                )
            self.ns = self.db.execute("SELECT ns FROM meta").fetchone()[0]
            self.db.execute("BEGIN IMMEDIATE" if self.rev is not None else "BEGIN")
            self.events = [
                json.loads(x)
                for (x,) in self.db.execute("SELECT entry FROM events ORDER BY seq")
            ]
            check_history(self.events)
            if self.rev is not None and self.rev != len(self.events):
                raise Busy(
                    "The room changed in another window. Refresh to see the latest evidence."
                )
            return self
        except BaseException:
            self.db.close()
            raise

    def __exit__(self, exc, *args):
        try:
            if exc is None:
                self.db.commit()
        finally:
            self.db.close()

    def append(self, kind, data, summary, impact=None):
        if self.rev is None:
            raise ValueError("Open a revision for writing.")
        entry = {
            "seq": len(self.events) + 1,
            "prev": self.events[-1]["hash"] if self.events else "",
            "at": datetime.now(UTC).isoformat(),
            "kind": kind,
            "data": data,
            "summary": summary,
            "impact": impact,
        }
        entry["hash"] = digest(entry)
        self.db.execute("INSERT INTO events VALUES(?,?)", (entry["seq"], encode(entry)))
        self.events.append(entry)

    def view(self, asof, cutoff):
        return {
            **snapshot(self.events, asof, cutoff),
            "room": self.name,
            "namespace": self.ns,
        }

    def source(self, raw, name, arrival):
        if not name.strip() or len(name) > 180 or any(c in name for c in "\r\n/\\\x00"):
            raise ValueError("Use a short file name without a path.")
        doc = Document(raw, name)
        if self.db.execute("SELECT 1 FROM sources WHERE id=?", (doc.id,)).fetchone():
            raise ValueError("This exact source is already in the room.")
        data = {
            "id": doc.id,
            "name": name,
            "arrival": arrival,
            "bytes": len(raw),
            "text_hash": doc.hash,
            "normalizer": NORMALIZER,
        }
        self.db.execute("INSERT INTO sources VALUES (?,?)", (doc.id, raw))
        self.append("source", data, "Imported " + name)
        return doc

    def raw(self, key):
        row = self.db.execute("SELECT raw FROM sources WHERE id=?", (key,)).fetchone()
        if not row:
            raise ValueError("Unknown document.")
        return row[0]

    def document(self, key):
        meta = next(
            (
                e["data"]
                for e in self.events
                if e["kind"] == "source" and e["data"]["id"] == key
            ),
            None,
        )
        if not meta:
            raise ValueError("Select a source in this room.")
        doc = Document(self.raw(key), meta["name"])
        if (
            doc.id != key
            or doc.hash != meta["text_hash"]
            or meta["normalizer"] != NORMALIZER
        ):
            raise ValueError("Source integrity check failed.")
        return doc, meta

    async def trace(self, item, after, withdraw=False):
        try:
            candidates = await self.project(self.ns, item, withdraw=withdraw)
            return assess(self.events, after, candidates)
        except (ValueError, NotFoundError):
            repaired = "desk5" + secrets.token_hex(12)
            for e in self.events:
                if e["kind"] in ("fact", "review"):
                    await self.project(repaired, e["data"])
            candidates = await self.project(repaired, item, withdraw=withdraw)
            impact = assess(self.events, after, candidates)
            self.db.execute("UPDATE meta SET ns=? WHERE id=1", (repaired,))
            self.ns = repaired
            return {**impact, "rebuilt": True}

    def prepare_fact(self, claim):
        doc, meta = self.document(claim.source)
        evidence = anchors(doc, claim)
        items = active(self.events)
        data = claim.model_dump(mode="json")
        if claim.role == "grant":
            if not claim.label or not claim.section:
                raise ValueError("Give this right a section and scope.")
            data["right"] = digest(
                [doc.id, canon(claim.label), claim.section.casefold()]
            )
            if any(f["right"] == data["right"] for f in items):
                raise ValueError("This right already exists.")
        elif not any(f["role"] == "grant" and f["right"] == claim.right for f in items):
            raise ValueError("Link the evidence to a registered right.")
        if claim.role == "assignment":
            grant = next(
                f for f in items if f["role"] == "grant" and f["right"] == claim.right
            )
            references = set(
                re.findall(
                    r"(?:§|under (?:the )?section)\s*(\d+(?:\.\d+)*)",
                    evidence[0]["quote"],
                    re.IGNORECASE,
                )
            )
            if references and grant["section"] not in references:
                raise ValueError(
                    "The referenced section differs from this grant. Check the right or flag the transfer as disputed."
                )
        if claim.role == "consent":
            if not any(
                f["id"] == claim.target
                and f["right"] == claim.right
                and f["role"] == "assignment"
                for f in items
            ):
                raise ValueError(
                    "Choose the specific assignment supported by this consent."
                )
        elif claim.target:
            raise ValueError("Only consent evidence can refer to a transfer.")
        if any(
            (
                f["right"] == data["right"]
                or claim.role == f["role"] == "grant"
                or claim.role == f["role"] == "assignment"
            )
            and f["source"] == doc.id
            and f["start"] < claim.end
            and f["end"] > claim.start
            for f in items
        ):
            raise ValueError(
                "Overlapping evidence is already confirmed for this right."
            )
        if claim.role not in ("assignment", "grant"):
            data["sender"] = data["recipient"] = ""
        if claim.role == "consent":
            grant = next(
                f for f in items if f["role"] == "grant" and f["right"] == claim.right
            )
            transfer = next(f for f in items if f["id"] == claim.target)
            data["consenter"] = validate_consent(evidence[0]["quote"], grant, transfer)
        data.update(
            id=secrets.token_hex(16), arrival=meta["arrival"], evidence=evidence
        )
        return data, meta

    def preview(self, claim, asof, cutoff):
        data, meta = self.prepare_fact(claim)
        items = active(self.events)
        after = items + [data]
        before = findings(items, asof, cutoff)
        simulated = findings(after, asof, cutoff)
        signed = {d["id"] for d in decisions(self.events).values()}
        impact = assess(self.events, after, signed)
        changes = []
        for key, row in simulated.items():
            old = before.get(key)
            if not old or old["fingerprint"] != row["fingerprint"]:
                changes.append(
                    {
                        "topic": row["topic"],
                        "label": row["label"],
                        "before": old["value"] if old else "New finding",
                        "after": row["value"],
                        "warnings": row["requests"] + row["flags"],
                    }
                )
        return {
            "source": meta["name"],
            "role": data["role"],
            "quote": data["evidence"][0]["quote"],
            "changes": changes,
            "reopens": len(impact["reopened"]),
            "unchanged": impact["unchanged"],
            "dates": sorted({i["asof"] for i in impact["reopened"]}),
        }

    async def confirm(self, claim):
        data, meta = self.prepare_fact(claim)
        impact = await self.trace(data, active(self.events) + [data])
        self.append(
            "fact",
            data,
            f"{claim.analyst} confirmed {claim.role} · {meta['name']}",
            impact,
        )
        return data

    async def review(self, review, asof, cutoff):
        state = self.view(asof, cutoff)
        if any(d["arrival"] > cutoff for d in state["docs"]):
            raise ValueError("Review with all room evidence visible.")
        row = next((r for r in state["rows"] if r["key"] == review.key), None)
        if not row:
            raise ValueError("Select a current finding.")
        if review.action == "approved" and row["requests"]:
            raise ValueError("Resolve the evidence requests before approving.")
        if review.action == "requested" and not review.note:
            raise ValueError("Describe what you need from the other party.")
        data = {
            **review.model_dump(),
            "id": secrets.token_hex(16),
            "asof": asof,
            "cutoff": cutoff,
            "fingerprint": row["fingerprint"],
            "self_reviewed": any(
                canon(review.reviewer) == canon(f["analyst"])
                for f in state["facts"]
                if f["id"] in row["path"]
            ),
            "value": row["value"],
            "path": row["path"],
        }
        await self.project(self.ns, data)
        self.append(
            "review",
            data,
            f"{review.reviewer} {review.action} · {row['label']} / {row['topic']} · {asof}",
        )

    async def withdraw(self, withdrawal):
        items = active(self.events)
        item = next((f for f in items if f["id"] == withdrawal.target), None)
        if not item or any(
            f["target"] == item["id"]
            or (item["role"] == "grant" and f["right"] == item["right"] and f != item)
            for f in items
        ):
            raise ValueError("Withdraw linked evidence first or choose an active fact.")
        impact = await self.trace(item, [f for f in items if f != item], withdraw=True)
        self.append(
            "withdraw",
            withdrawal.model_dump(),
            f"{withdrawal.reviewer} withdrew {item['role']} · {item['label'] or item['sender'] or item['id'][:8]}",
            impact,
        )
