"""Paired changes to an analyst-confirmed ledger. No public test labels or customer files."""

import argparse
import asyncio
import random
import re
import resource
import sqlite3
import tempfile
import time
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from ..desk.graph import index
from ..desk.ledger import Claim, Review, Room
from ..desk.projection import active, assess, decisions, findings
from ..desk.source import suggest
from ..language import Encoder
from .common import (
    OUT,
    ROOT,
    elapsed,
    freeze,
    load,
    order,
    paired,
    rr,
    save,
    sha,
    times,
)

PLAN = {
    "version": 1,
    "task": "approval reopening after one independent intervention, analyst-confirmed fictional facts",
    "seed": 251214,
    "rooms": 16,
    "budgets": [1, 2, 4, 8, 18],
    "primary_k": 4,
    "success": "Perfect affected-set recall, no false reopens. Decisive against each hybrid only if exact-set delta >= .05 with positive 95% room bootstrap lower bound. Expect SQL parity.",
    "controls": [
        "dense",
        "hybrid",
        "reranked",
        "filtered",
        "shuffled",
        "sql",
        "graph",
        "all",
    ],
    "reader": "same deterministic V5 fingerprint comparison, shared eligibility rules. All ignores k. Filtered uses exact right and dates. SQL joins the role mapping.",
}
ASOFS = ["2025-06-30", "2025-12-31"]
CUTOFF = "2026-01-31"
TOPICS = {
    "holder": "recorded holder licensee owner after assignments",
    "scope": "original grant and licensed territory",
    "consent": "consent and transfer approval evidence",
}
REL = {
    "assignment": ["holder", "consent"],
    "recital": ["holder"],
    "partial": ["holder"],
    "conditional": ["holder"],
    "consent": ["consent"],
    "restriction": ["consent"],
}


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def changes(grants, prior, consent, other, room):
    actor = grants[0]["recipient"]
    root = grants[0]["sender"]
    buyer = prior["recipient"]
    sec = grants[1]["section"]
    verb = ["transfers", "hereby assigns", "assigns", "hereby transfers"][room % 4]

    def event(name, i, role, text, when, expected, arrival="2026-01-15"):
        return (name, i, role, text, when, expected, arrival)

    return [
        event(
            "new",
            1,
            "assignment",
            f"{actor} {verb} to {other} all rights under section {sec} effective 2025-09-03.",
            "2025-09-03",
            ["holder", "consent"],
        ),
        event(
            "backdated",
            2,
            "assignment",
            f"{actor} {verb} all rights to {other} effective 2025-03-01. Executed 2025-10-17.",
            "2025-03-01",
            ["holder", "consent"],
        ),
        event(
            "recital",
            1,
            "recital",
            f"WHEREAS {actor} previously assigned all rights to {other} effective 2025-02-15.",
            "2025-02-15",
            ["holder"],
        ),
        event(
            "partial",
            2,
            "partial",
            f"{actor} assigns a portion of its rights to {other} effective 2025-07-01.",
            "2025-07-01",
            ["holder"],
        ),
        event(
            "conditional",
            1,
            "conditional",
            f"{actor} assigns to {other} all rights effective 2025-04-16 upon closing.",
            "2025-04-16",
            ["holder"],
        ),
        event(
            "conflict",
            0,
            "assignment",
            f"{actor} assigns to {other} all rights effective 2025-05-01.",
            "2025-05-01",
            ["holder", "consent"],
        ),
        event(
            "return",
            0,
            "assignment",
            f"{buyer} transfers all rights to {actor} effective 2025-10-01.",
            "2025-10-01",
            ["holder", "consent"],
        ),
        event(
            "same_day",
            0,
            "assignment",
            f"{actor} assigns all rights to {other} effective 2025-02-01.",
            "2025-02-01",
            ["holder", "consent"],
        ),
        event(
            "consent_clause",
            2,
            "restriction",
            f"The assignment of this license requires the prior written consent of {root}.",
            None,
            ["consent"],
        ),
        event(
            "late",
            2,
            "assignment",
            f"{actor} assigns all rights to {buyer} effective 2025-03-01.",
            "2025-03-01",
            [],
            "2026-02-02",
        ),
        event(
            "future",
            1,
            "assignment",
            f"{actor} transfers to {buyer} all rights effective 2026-01-01.",
            "2026-01-01",
            [],
        ),
        event(
            "withdraw",
            0,
            "consent",
            consent["evidence"][0]["quote"],
            consent["effective"],
            ["consent"],
        ),
    ]


def names(n):
    words = [
        "Aster",
        "Vale",
        "Orion",
        "Cedar",
        "Lotus",
        "Coast",
        "Nimbus",
        "Flint",
        "Fern",
        "Ion",
        "Quartz",
        "Grove",
        "Sage",
        "Dune",
        "Juniper",
        "Corvus",
    ]
    fields = [
        "diagnostic",
        "imaging",
        "respiratory",
        "cardiac",
        "oncology",
        "surgical",
        "vascular",
        "cellular",
    ]
    rng = random.Random(PLAN["seed"] + n)
    a, b, c, d = rng.sample(words, 4)
    areas = rng.sample(["US", "EU", "Canadian", "UK", "Japan", "Australian"], 3)
    field = rng.choice(fields)
    return (
        a + " Labs",
        b + " Health",
        c + " Pharma",
        d + " Group",
        [f"{area} {field} commercialization" for area in areas],
    )


def add(r, text, when, role, label="", right="", target="", executed=None):
    doc = r.source(text.encode(), sha(text)[:10] + ".txt", when)
    p = next(s for s in suggest(text) if s["role"] == role)
    return Claim(
        **{
            **p,
            "effective": p["effective"] or None,
            "executed": executed,
            "source": doc.id,
            "label": label,
            "right": right,
            "target": target,
            "analyst": "Benchmark",
        }
    )


def check(eligible, updated):
    cache = {}
    result = set()
    for d in eligible:
        asof = d["asof"]
        if asof not in cache:
            cache[asof] = findings(updated, asof, CUTOFF)
        new = cache[asof].get(d["key"])
        if new is None or new["fingerprint"] != d["fingerprint"]:
            result.add(d["id"])
    return result


def ordered(pool, allowed):
    return [int(i) for i in pool if i in allowed]


def rank_text(scores, dense, lexical, cross):
    scores["dense"] = order(dense)
    fusion = rr(dense) + rr(lexical)
    scores["hybrid"] = order(fusion)
    scores["reranked"] = order(rr(cross) * 2 + rr(dense) + rr(lexical))


async def run_room(n, embed, ce):
    start = time.perf_counter()
    with (
        tempfile.TemporaryDirectory() as tmp,
        Room(Path(tmp), "local", 0) as r,
        sqlite3.connect(":memory:") as db,
    ):
        root, actor, buyer, other, labels = names(n)
        gs = []
        for i, label in enumerate(labels, 1):
            text = f"{n + 1}.{i} {root} hereby grants to {actor} an exclusive {label} license effective 2024-01-01."
            gs.append(await r.confirm(add(r, text, "2024-02-01", "grant", label)))
        prior = await r.confirm(
            add(
                r,
                f"{actor} assigns to {buyer} all rights effective 2025-02-01.",
                "2025-02-10",
                "assignment",
                right=gs[0]["right"],
            )
        )
        consent = await r.confirm(
            add(
                r,
                f"{root} consents to the assignment by {actor} to {buyer} effective 2025-02-01.",
                "2025-02-10",
                "consent",
                right=gs[0]["right"],
                target=prior["id"],
            )
        )
        for date in ASOFS:
            for row in r.view(date, CUTOFF)["rows"]:
                await r.review(
                    Review(key=row["key"], reviewer="Approval desk", action="approved"),
                    date,
                    CUTOFF,
                )
        past = list(r.events)
        original = active(past)
        approvals = list(decisions(past).values())
        rng = random.Random(PLAN["seed"] + n)
        rng.shuffle(approvals)
        mapping = {x["id"]: x for x in original}
        keys = [d["key"].split(":") for d in approvals]
        identifiers = [d["id"] for d in approvals]
        titles = {g["right"]: g["label"] + " section " + g["section"] for g in gs}
        corpus = [
            f"{titles[right]} {TOPICS[t]} {d['value']} as of {d['asof']}. "
            + " ".join(mapping[x]["evidence"][0]["quote"] for x in d["path"])
            for (right, t), d in zip(keys, approvals, strict=True)
        ]
        store_ms = elapsed(start)
        start = time.perf_counter()
        db.execute(
            "CREATE TABLE approvals (i integer, right_id text, topic text, asof text)"
        )
        db.executemany(
            "INSERT INTO approvals VALUES(?,?,?,?)",
            [
                (i, right, t, d["asof"])
                for i, ((right, t), d) in enumerate(zip(keys, approvals, strict=True))
            ],
        )
        db.execute("CREATE TABLE routes (role text, topic text)")
        db.executemany(
            "INSERT INTO routes VALUES(?,?)",
            [(k, x) for k, rows in REL.items() for x in rows],
        )
        sql_ms = elapsed(start)
        start = time.perf_counter()
        bm = BM25Okapi(list(map(tokens, corpus)))
        vectors = embed(corpus)
        embed_ms = elapsed(start)
        output = []
        for name, g, role, text, when, expected, arrival in changes(
            gs, prior, consent, other, n
        ):
            withdrawal = name == "withdraw"
            right = gs[g]["right"]
            if withdrawal:
                change = consent
            else:
                claim = add(
                    r,
                    text,
                    arrival,
                    role,
                    right=right,
                    executed="2025-10-17" if name == "backdated" else None,
                )
                change, _ = r.prepare_fact(claim)
            assert change["effective"] == when
            doc, _ = r.document(change["source"])
            for c in change["evidence"]:
                if doc.cite(c["start"], c["end"]) != c:
                    raise ValueError("Citation drift")
            updated = (
                [x for x in original if x != consent]
                if withdrawal
                else original + [change]
            )
            ok = {
                i
                for i, d in enumerate(approvals)
                if arrival <= CUTOFF and (not when or when <= d["asof"])
            }
            gold = {
                i
                for i, (k, t) in enumerate(keys)
                if k == right and t in expected and i in ok
            }
            if name in ("same_day", "return", "conflict") and (
                findings(updated, ASOFS[-1], CUTOFF)[right + ":holder"]["value"]
                != "Unresolved"
            ):
                raise AssertionError("Unsafe resolution")
            wall = {}
            start = time.perf_counter()
            ids = await index(r.ns, change, withdraw=withdrawal)
            graph = [i for i, x in enumerate(identifiers) if x in ids and i in ok]
            wall["graph"] = elapsed(start)
            start = time.perf_counter()
            sql = [
                i
                for (i,) in db.execute(
                    "SELECT i FROM approvals JOIN routes USING(topic) WHERE right_id=? AND role=? AND asof>=? AND ?<=? ORDER BY i",
                    (right, role, when or "", arrival, CUTOFF),
                )
            ]
            wall["sql"] = elapsed(start)
            if graph != sql:
                raise ValueError("Graph/SQL dependencies differ")
            checked = 0
            if name != "late":
                for i in gold:
                    try:
                        assess(past, updated, ids - {identifiers[i]})
                    except ValueError:
                        checked += 1
                if checked != len(gold):
                    raise ValueError("Lost dependency undetected")
            start = time.perf_counter()
            query = f"Which approvals are affected by this {'withdrawn ' if withdrawal else ''}{role} for {titles[right]}? {text}"
            dv = vectors @ embed([query])[0]
            dense_ms = elapsed(start)
            lex = bm.get_scores(tokens(query))
            hybrid_ms = elapsed(start)
            cross = ce([(query, t) for t in corpus])
            ce_ms = elapsed(start)
            ranks = {}
            rank_text(ranks, dv, lex, cross)
            a = {arm: ordered(ix, ok) for arm, ix in ranks.items()}
            a["filtered"] = [i for i in a["reranked"] if keys[i][0] == right]
            a.update(
                graph=graph,
                sql=sql,
                shuffled=rng.sample(sorted(ok), len(graph)),
                all=sorted(ok),
            )
            wall.update(
                dense=dense_ms,
                hybrid=hybrid_ms,
                reranked=ce_ms,
                filtered=ce_ms,
                shuffled=wall["graph"],
                all=0.0,
            )
            record = {
                "room": n,
                "case": name,
                "expected": sorted(gold),
                "dropped": checked,
                "citations": len(change["evidence"]),
                "arms": {},
            }
            for arm, rank in a.items():
                assert set(rank) <= ok
                by_k = {}
                for k in PLAN["budgets"]:
                    picks = rank if arm == "all" else rank[:k]
                    tick = time.perf_counter()
                    found = check([approvals[i] for i in picks], updated)
                    ms = wall[arm] + elapsed(tick)
                    predicted = {identifiers.index(x) for x in found}
                    by_k[str(k)] = {
                        "pred": sorted(predicted),
                        "checks": len(picks),
                        "ms": ms,
                    }
                record["arms"][arm] = {"order": rank, "k": by_k}
            output.append(record)
        return {
            "room": n,
            "namespace": r.ns,
            "rows": output,
            "store_ms": store_ms,
            "sql_ms": sql_ms,
            "embed_ms": embed_ms,
        }


def score(rooms):
    rows = [x for r in rooms for x in r["rows"]]
    results = {}
    for k in PLAN["budgets"]:
        scores = {}
        for arm in PLAN["controls"]:
            hits = [r["arms"][arm]["k"][str(k)] for r in rows]
            gold = [set(r["expected"]) for r in rows]
            pred = [set(h["pred"]) for h in hits]
            exact = [int(g == p) for g, p in zip(gold, pred, strict=True)]
            tp = sum(len(g & p) for g, p in zip(gold, pred, strict=True))
            ng = sum(map(len, gold))
            scores[arm] = {
                "exact": float(np.mean(exact)),
                "correct": sum(exact),
                "missed": ng - tp,
                "false": sum(map(len, pred)) - tp,
                "true": ng,
                "recall": tp / ng,
                "checks": sum(h["checks"] for h in hits),
                "unnecessary": sum(h["checks"] for h in hits) - tp,
                **times([h["ms"] for h in hits]),
            }
            if arm != "graph":
                scores[arm]["graph_delta"] = paired(
                    [r["room"] for r in rows],
                    [
                        int(set(r["arms"]["graph"]["k"][str(k)]["pred"]) == g)
                        for r, g in zip(rows, gold, strict=True)
                    ],
                    exact,
                )
        results[str(k)] = scores
    head = results[str(PLAN["primary_k"])]
    wins = {
        a: head[a]["graph_delta"]["delta"] >= 0.05
        and head[a]["graph_delta"]["ci95"][0] > 0
        for a in ["hybrid", "reranked", "filtered"]
    }
    return {
        "rooms": len(rooms),
        "changes": len(rows),
        "k": results,
        "wins": wins,
        "decisive": all(wins.values()) and head["graph"]["exact"] == 1,
        "dropout_caught": sum(x["dropped"] for x in rows),
        "citation_checks": sum(x["citations"] for x in rows),
        "peak_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        **{t: sum(x[t] for x in rooms) for t in ["store_ms", "sql_ms", "embed_ms"]},
    }


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    args = p.parse_args()
    path = OUT / ("v5-impact-pilot" if args.smoke else "v5-impact")
    freeze(
        path / "run.json",
        PLAN,
        [
            Path(__file__).resolve(),
            ROOT / "dealtrace/graph.py",
            *sorted((ROOT / "dealtrace/desk").glob("*.py")),
        ],
    )
    embed, ce = Encoder("embed"), Encoder("rerank")
    rooms = []
    for i in [-1] if args.smoke else range(PLAN["rooms"]):
        fn = path / f"room-{i}.json"
        if not fn.exists():
            save(fn, await run_room(i, embed, ce))
        rooms.append(load(fn))
        print("Room", i, "complete", flush=True)
    summary = score(rooms)
    save(path / "summary.json", summary)
    print("complete", summary["changes"], "interventions", summary["wins"])


if __name__ == "__main__":
    asyncio.run(main())
