"""Deterministic projection, shared by the room and offline handoff verifier."""

import json

from .source import canon, sha

TOPICS = ("holder", "consent", "scope")
GAPS = {
    "conditional": "Confirm whether the condition or restriction applies and obtain the operative instrument.",
    "recital": "Obtain the underlying assignment. A recital alone cannot move the right.",
    "partial": "Confirm the transferred scope. Register any distinct right separately.",
}


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha(encode(value))


def check_history(events):
    prev = ""
    for n, event in enumerate(events, 1):
        item = event.copy()
        key = item.pop("hash")
        if item["seq"] != n or item["prev"] != prev or digest(item) != key:
            raise ValueError("Audit history failed its integrity check.")
        prev = key


def active(events):
    removed = {e["data"]["target"] for e in events if e["kind"] == "withdraw"}
    return [
        e["data"]
        for e in events
        if e["kind"] == "fact" and e["data"]["id"] not in removed
    ]


def stale(events):
    return {
        r["review"] for e in events for r in (e.get("impact") or {}).get("reopened", [])
    }


def decisions(events):
    return {
        (e["data"]["key"], e["data"]["asof"]): e["data"]
        for e in events
        if e["kind"] == "review"
    }


def findings(facts, asof, cutoff):
    visible = [
        f
        for f in facts
        if f["arrival"] <= cutoff and (not f["effective"] or f["effective"] <= asof)
    ]
    out = {}
    for grant in visible:
        if grant["role"] != "grant":
            continue
        right = grant["right"]
        linked = sorted(
            (f for f in visible if f["right"] == right and f["id"] != grant["id"]),
            key=lambda f: (f["effective"] or "", f["id"]),
        )
        steps = [f for f in linked if f["role"] not in ("consent", "restriction")]
        holder = grant["recipient"]
        seen = {canon(holder)}
        issues = []
        missing = []
        transfers = []
        cites = [grant]
        conflict = False
        uncertainty = False
        for f in steps:
            cites.append(f)
            if f["role"] in GAPS:
                issues.append(GAPS[f["role"]])
                uncertainty = True
                continue
            transfers.append(f)
            if (
                f["effective"] < grant["effective"]
                or canon(f["sender"]) != canon(holder)
                or canon(f["recipient"]) in seen
                or any(t["effective"] == f["effective"] for t in transfers[:-1])
            ):
                conflict = True
            seen.add(canon(f["recipient"]))
            holder = f["recipient"]
        if conflict:
            issues.append(
                "Resolve the competing, disconnected or out-of-order transfers before identifying a holder."
            )
        consent_path = [grant] + [f for f in linked if f["role"] == "restriction"]
        for f in transfers:
            consent_path.append(f)
            docs = [
                c for c in linked if c["role"] == "consent" and c["target"] == f["id"]
            ]
            consent_path.extend(docs)
            if not docs:
                missing.append(
                    f"Obtain consent evidence or confirm whether consent was required for {f['sender']} → {f['recipient']}."
                )

        def add(topic, value, path, requests, grant=grant, right=right):
            key = right + ":" + topic
            ids = [e["id"] for e in path]
            flags = [
                f"Retroactive effect · {f['effective']} precedes execution on {f['executed']}"
                for f in path
                if f["executed"] and f["effective"] and f["effective"] < f["executed"]
            ]
            data = {
                "key": key,
                "right": right,
                "topic": topic,
                "label": grant["label"],
                "section": grant["section"],
                "value": value,
                "path": ids,
                "requests": list(dict.fromkeys(requests)),
                "flags": flags,
            }
            out[key] = {**data, "fingerprint": digest(data)}

        add(
            "holder",
            "Unresolved"
            if conflict
            else ("Last supported · " if uncertainty else "") + holder,
            cites,
            issues,
        )
        add(
            "consent",
            f"{len(transfers) - len(missing)} of {len(transfers)} evidenced"
            if transfers
            else "No transfer recorded",
            consent_path,
            missing,
        )
        add("scope", f"§{grant['section']} · {grant['label']}", [grant], [])
    return out


def snapshot(events, asof, cutoff):
    docs = [e["data"] for e in events if e["kind"] == "source"]
    facts = active(events)
    reviewed = decisions(events)
    invalid = stale(events)
    rows = findings(facts, asof, cutoff)
    for key, row in rows.items():
        last = reviewed.get((key, asof))
        row["review"] = last
        if (
            last
            and last["id"] not in invalid
            and last["fingerprint"] == row["fingerprint"]
        ):
            row["status"] = last["action"]
        elif last and last["action"] == "approved":
            row["status"] = "reopened"
        else:
            row["status"] = "open"
    return {
        "rev": len(events),
        "docs": docs,
        "facts": facts,
        "rows": list(rows.values()),
        "asof": asof,
        "cutoff": cutoff,
        "history": [
            {
                "kind": e["kind"],
                "seq": e["seq"],
                "at": e["at"],
                "summary": e["summary"],
                "impact": e.get("impact"),
                "hash": e["hash"],
                "note": e["data"].get("note", ""),
            }
            for e in reversed(events)
        ],
    }


def assess(events, after, candidates):
    before = active(events)
    previous = {}
    updated = {}
    reopened = []
    oracle = set()
    total = 0
    invalid = stale(events)
    for (key, asof), approval in decisions(events).items():
        if approval["action"] != "approved" or approval["id"] in invalid:
            continue
        if asof not in previous:
            previous[asof] = findings(before, asof, "9999-12-31")
            updated[asof] = findings(after, asof, "9999-12-31")
        old = previous[asof].get(key)
        new = updated[asof].get(key)
        if not old or old["fingerprint"] != approval["fingerprint"]:
            continue
        total += 1
        if not new or new["fingerprint"] != old["fingerprint"]:
            oracle.add(approval["id"])
            if approval["id"] in candidates:
                reopened.append(
                    {
                        "key": key,
                        "label": old["label"],
                        "asof": asof,
                        "before": old["value"],
                        "after": new["value"] if new else "Removed",
                        "review": approval["id"],
                        "prior": old["path"],
                        "current": new["path"] if new else [],
                    }
                )
    if {r["review"] for r in reopened} != oracle:
        raise ValueError(
            "Graph dependencies differ from the audit history. The change was not saved."
        )
    return {
        "reopened": reopened,
        "unchanged": total - len(reopened),
        "checked": len(candidates),
        "parity": True,
    }
