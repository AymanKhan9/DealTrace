"""Static print view of one review date. No scripts or external assets."""

from html import escape

HEADER = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>DealTrace · Rights review</title>
<style>
*{box-sizing:border-box}html{color:#193a34;background:#f5f6f2;font:15px/1.55 system-ui,sans-serif}
body{max-width:920px;padding:5%;margin:0 auto;background:white;overflow-wrap:anywhere}
h1,h2,h3{font:normal 36px/1.2 Georgia,serif;margin:12px 0}h2{font-size:25px;border-top:1px solid #9fb5aa;padding-top:18px;margin-top:30px}h3{font-size:21px}
header{border-top:5px solid #195d4a;padding-top:16px}header b,article b{font-size:12px;text-transform:uppercase;letter-spacing:.09em;color:#11634f}
p{margin:8px 0}article{margin-top:13px;padding:17px;border:1px solid #d0dad3;border-radius:6px}
small,code{display:block;margin-top:6px;color:#546b62}code{font:12px/1.5 monospace}
summary{cursor:pointer;color:#11634f}details{margin-top:10px}blockquote{margin:8px 0;padding:12px 16px;border-left:3px solid #bd974e;background:#fbf8f1;white-space:pre-wrap;font:16px/1.5 Georgia,serif}
aside{background:#fff2d9;color:#704918;padding:10px 12px;margin:8px 0}
a{color:#11634f}table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;vertical-align:top;border-bottom:1px solid #d0dad3;padding:9px 5px}
@media print{html{background:white;font-size:11pt}body{padding:0}article,tr,blockquote{break-inside:avoid}h2,h3{break-after:avoid}a{text-decoration:none}summary{list-style:none}}
</style></head><body>"""


def render(state, scope, entries):
    esc = escape
    rows = state["rows"]
    docs = {d["id"]: d for d in state["docs"]}
    topics = {
        "holder": "Recorded holder",
        "consent": "Consent evidence",
        "scope": "Original grant",
    }
    approval = sum(r["status"] == "approved" for r in rows)
    opened = sum(r["status"] == "reopened" for r in rows)
    out = [
        HEADER,
        f"<header><b>DealTrace · {esc(scope)}</b><h1>Rights review</h1><p>Effective on {esc(state['asof'])} · Evidence through {esc(state['cutoff'])}</p></header>",
        f"<p><strong>{approval} of {len(rows)} findings approved</strong> · {opened} reopened · Revision {state['rev']}</p>",
        "<small>Right labels and reviewer names are supplied by the analyst. Recorded transfers and consent evidence are reviewed separately. Confirm scope and authority with counsel. This summary covers confirmed excerpts at the selected dates.</small>",
        "<h2>Review schedule</h2><table><thead><tr><th>Right</th><th>Finding</th><th>Result</th><th>Review</th></tr></thead><tbody>",
    ]
    for i, row in enumerate(rows):
        out.append(
            f'<tr><td><a href="#finding-{i}">§{esc(row["section"])} · {esc(row["label"])}</a></td><td>{topics[row["topic"]]}</td><td>{esc(row["value"])}</td><td>{esc(row["status"].title())}</td></tr>'
        )
    out.append("</tbody></table><h2>Document requests</h2>")
    requests = 0
    for i, row in enumerate(rows):
        for request in row["requests"] + (
            [row["review"]["note"]] if row["status"] == "requested" else []
        ):
            requests += 1
            out.append(
                f'<aside><a href="#finding-{i}">{esc(row["label"])} · {topics[row["topic"]]}</a><br>{esc(request)}</aside>'
            )
    if not requests:
        out.append("<p>No open document requests at these dates.</p>")
    out.append("<h2>Evidence by finding</h2>")
    for i, row in enumerate(rows):
        out.append(
            f'<article id="finding-{i}"><b>{topics[row["topic"]]} · {esc(row["status"])}</b><h3>{esc(row["value"])}</h3><p>§{esc(row["section"])} · {esc(row["label"])}</p>'
        )
        if last := row["review"]:
            qualifier = " · Self-reviewed" if last["self_reviewed"] else ""
            out.append(
                f"<p>Last review by {esc(last['reviewer'])}{qualifier} · {esc(last['value'])}</p><small>{esc(last['note'])}</small>"
            )
        out.extend("<aside>" + esc(w) + "</aside>" for w in row["flags"])
        for ref in row["path"]:
            f = entries[ref]
            d = docs[f["source"]]
            action = (
                f["sender"] + " → " + f["recipient"]
                if f["sender"]
                else f.get("consenter", "")
            )
            out.append(
                f"<details open><summary>{esc(f['role'].title())} · {esc(f['effective'] or 'Undated')} · {esc(d['name'])}</summary><p>{esc(action)}</p>"
            )
            for cite in f["evidence"]:
                out.append(
                    f"<blockquote>{esc(cite['quote'])}</blockquote><small>Characters {int(cite['start'])}–{int(cite['end'])} · Original bytes {int(cite['raw_start'])}–{int(cite['raw_end'])}</small>"
                )
            out.append(
                f"<small>Confirmed by {esc(f['analyst'])} · Arrived {esc(d['arrival'])}</small><code>sources/{esc(d['id'])}</code></details>"
            )
        out.append("</article>")
    out.append(
        "<h2>Audit &amp; verification</h2><p>The ZIP contains the complete room history, including withdrawn evidence and documents received after this cutoff. Run the offline verifier and compare the final audit hash through a trusted channel. This checks internal consistency. It does not authenticate the reviewer.</p>"
    )
    if state["history"]:
        out.append("<code>" + esc(state["history"][0]["hash"]) + "</code>")
    return ("\n".join(out) + "</body></html>").encode()
