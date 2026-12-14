"""Build and check self-contained, offline review bundles. Standard library only."""

import csv
import io
import json
import sys
import zipfile

from .handoff import render
from .projection import active, check_history, encode, snapshot
from .source import NORMALIZER, Document, sha


def lines(items):
    return "".join(encode(x) + "\n" for x in items).encode()


def table(rows):
    out = io.StringIO()
    writer = csv.writer(out)
    for row in rows:
        writer.writerow(
            [
                ("'" + v if v.lstrip().startswith(("=", "-", "+", "@")) else v)
                for v in row
            ]
        )
    return out.getvalue().encode("utf-8-sig")


def reports(events, room, asof, cutoff):
    state = snapshot(events, asof, cutoff)
    live = {f["id"] for f in active(events)}
    entries = [
        {**e["data"], "withdrawn": e["data"]["id"] not in live}
        for e in events
        if e["kind"] == "fact"
    ]
    titles = {f["id"]: f for f in entries}
    scope = "Practice · illustrative only" if room == "practice" else "Local review"
    schedule = [
        [
            "Room",
            "Effective through",
            "Evidence through",
            "Right (analyst label)",
            "Section",
            "Finding",
            "Value",
            "Status",
            "Last reviewer",
            "Self-reviewed",
            "Last note",
            "Evidence IDs",
            "Review flags",
        ]
    ]
    requests = [["Right", "Finding", "Request"]]
    memo = [
        "# DealTrace / " + scope,
        "",
        f"Effective through {asof} · Evidence through {cutoff}",
        "",
        "Right labels are supplied by the analyst. This schedule reflects analyst-confirmed excerpts. Check grant scope, authority and unresolved requests before relying on it. The audit and sources include the full room, including withdrawn facts and later arrivals.",
        "",
    ]
    for row in state["rows"]:
        last = row["review"] or {}
        schedule.append(
            [
                scope,
                asof,
                cutoff,
                row["label"],
                row["section"],
                row["topic"],
                row["value"],
                row["status"],
                last.get("reviewer", ""),
                "Yes" if last.get("self_reviewed") else "",
                last.get("note", ""),
                " ".join(row["path"]),
                " / ".join(row["flags"]),
            ]
        )
        memo.extend(
            [
                f"## {row['label']} / {row['topic']}",
                "",
                f"{row['value']} · {row['status']}",
                "",
            ]
        )
        for ref in row["path"]:
            item = titles[ref]
            proof = item["evidence"][0]
            memo.extend(
                [
                    f"- {item['role']} · {item['effective'] or 'undated'} · {ref} / source {item['source']} [{proof['start']}, {proof['end']})"
                ]
            )
        ask = row["requests"] + ([last["note"]] if row["status"] == "requested" else [])
        for problem in ask:
            requests.append([row["label"], row["topic"], problem])
        memo.extend(["- " + x for x in row["flags"] + ask] + [""])
    return {
        "index.html": render(state, scope, titles),
        "sources.csv": table(
            [
                [
                    "File name",
                    "Arrived",
                    "Original bytes",
                    "Source SHA-256",
                    "Text SHA-256",
                ]
            ]
            + [
                [d["name"], d["arrival"], str(d["bytes"]), d["id"], d["text_hash"]]
                for d in state["docs"]
            ]
        ),
        "changes.csv": table(
            [
                [
                    "Recorded UTC",
                    "Revision",
                    "Right",
                    "Finding",
                    "Approval as of",
                    "Previously",
                    "Now",
                    "Prior fact IDs",
                    "Current fact IDs",
                ]
            ]
            + [
                [
                    e["at"],
                    str(e["seq"]),
                    r["label"],
                    r["key"].split(":")[-1],
                    r["asof"],
                    r["before"],
                    r["after"],
                    " ".join(r["prior"]),
                    " ".join(r["current"]),
                ]
                for e in events
                for r in (e.get("impact") or {}).get("reopened", [])
            ]
        ),
        "schedule.csv": table(schedule),
        "requests.csv": table(requests),
        "memo.md": "\n".join(memo).encode(),
        "evidence.jsonl": lines(entries),
        "audit.jsonl": lines(events),
    }


def bundle(room, asof, cutoff):
    meta = {
        "version": 1,
        "room": room.name,
        "asof": asof,
        "cutoff": cutoff,
        "normalizer": NORMALIZER,
        "hashes": {},
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:

        def put(key, data):
            archive.writestr(key, data)
            meta["hashes"][key] = sha(data)

        for key, data in reports(room.events, room.name, asof, cutoff).items():
            put(key, data)
        for e in room.events:
            if e["kind"] == "source":
                key = e["data"]["id"]
                room.document(key)
                put("sources/" + key, room.raw(key))
        archive.writestr("manifest.json", encode(meta))
    return stream.getvalue()


def verify(path):
    with zipfile.ZipFile(path) as z:
        if len(z.namelist()) != len(set(z.namelist())) or any(
            i.file_size > 64 * 1024 * 1024 for i in z.infolist()
        ):
            raise ValueError("Repeated or oversized archive entries.")
        m = json.loads(z.read("manifest.json"))
        if (
            m["version"] != 1
            or m["normalizer"] != NORMALIZER
            or m["room"] not in {"local", "practice"}
        ):
            raise ValueError("Unknown bundle version.")
        events = [json.loads(row) for row in z.read("audit.jsonl").splitlines()]
        check_history(events)
        expected = reports(events, m["room"], m["asof"], m["cutoff"])
        docs = {e["data"]["id"]: e["data"] for e in events if e["kind"] == "source"}
        names = set(expected) | {"sources/" + k for k in docs}
        if set(m["hashes"]) != names or set(z.namelist()) != names | {"manifest.json"}:
            raise ValueError("Archive inventory differs from audit.")
        for name in names:
            raw = z.read(name)
            if sha(raw) != m["hashes"][name] or (
                name in expected and raw != expected[name]
            ):
                raise ValueError("Integrity check failed for " + name)
        count = 0
        facts = [e["data"] for e in events if e["kind"] == "fact"]
        if any(f["source"] not in docs for f in facts):
            raise ValueError("Missing evidence source.")
        for key, meta in docs.items():
            doc = Document(z.read("sources/" + key), meta["name"])
            if (
                doc.id != key
                or doc.hash != meta["text_hash"]
                or meta["normalizer"] != NORMALIZER
            ):
                raise ValueError("Source hash mismatch.")
            for f in facts:
                if f["source"] != key:
                    continue
                if (
                    not f["evidence"]
                    or doc.cite(f["start"], f["end"]) != f["evidence"][0]
                ):
                    raise ValueError("Broken main citation.")
                for c in f["evidence"]:
                    if doc.cite(c["start"], c["end"]) != c:
                        raise ValueError("Quote or byte offsets changed.")
                    count += 1
        return {
            "sources": len(docs),
            "citations": count,
            "events": len(events),
            "room": m["room"],
            "internally_consistent": True,
            "audit_head": events[-1]["hash"] if events else "",
        }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m dealtrace.desk.verify handoff.zip")
    try:
        print(encode(verify(sys.argv[1])))
    except (KeyError, ValueError, OSError, TypeError, zipfile.BadZipFile) as error:
        sys.exit("Verification failed: " + str(error))
