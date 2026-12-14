"""Render public metrics only. Do not publish benchmark inputs or model answers."""

import json
from pathlib import Path


def percent(x):
    return "—" if x is None else f"{100 * x:.2f}%"


def report(folder, s):
    run = json.loads((folder / "run.json").read_text())
    dev = json.loads((folder.parent / "v4-dev/retrieval.json").read_text())
    lines = [
        "# DealTrace V4 · TimeQA Human Hard",
        "",
        f"Official split · {s['questions']} questions on {s['articles']} Wikipedia articles. {s['answerable']} questions have at least one annotated answer. The remaining questions require abstention.",
        "",
        "Qwen2.5 0.5B Instruct read up to three excerpts of at most 320 source characters apiece. Exact match and token F1 use the pinned upstream scorer. Coverage counts any complete annotated answer at the original offsets among answerable questions. A matching string elsewhere does not count.",
        "",
        "| System | Exact | F1 | Answerable exact | Abstention accuracy | Coverage | Retrieval ms | Total mean ms | Total p95 ms | Mean tokens | API USD/query |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, m in s["systems"].items():
        values = [
            percent(m.get(k))
            for k in ("exact", "f1", "answerable_em", "unanswerable_em", "coverage")
        ]
        values += [
            f"{m[k]:.1f}" if k in m else "—"
            for k in ("retrieval_ms", "mean_ms", "p95_ms", "tokens")
        ]
        lines.append("| " + " | ".join([name, *values, "0.00"]) + " |")
    lines.extend(
        [
            "",
            f"Text indexing and local feature preparation took {run['index_ms'] / 1000:.1f} s. Graph ingestion and projection took {run['graph_ms'] / 1000:.1f} s. Query times exclude indexing and model startup. Identical prompts within a question reuse their measured generation time. CPU, hardware and electricity costs are excluded.",
            "",
        ]
    )
    for title, key in [
        ("Exact match", "exact_pairs"),
        ("Token F1", "f1_pairs"),
        ("Gold-offset coverage", "coverage_pairs"),
    ]:
        lines.extend(
            [
                f"## {title} · graph minus control",
                "",
                "| Control | Wins | Losses | Change in points | Paired 95% interval |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for name, row in s[key].items():
            lo, hi = row["ci95"]
            lines.append(
                f"| {name} | {row['wins']} | {row['losses']} | {100 * row['delta']:+.2f} | {100 * lo:+.2f} to {100 * hi:+.2f} |"
            )
        lines.append("")
    lines.extend(
        [
            "A decisive gain requires at least three points of exact match against every retrieval control with each lower paired bound above zero. The intervals use 2,000 article bootstrap draws and are individual intervals.",
            "",
            "This criterion was met."
            if s["decisive"]
            else "This criterion was missed.",
            "",
            "## Held-out training articles",
            "",
            f"{dev['questions']} questions across {dev['articles']} articles. Validation reports evidence retrieval only.",
            "",
            "| Method | Coverage |",
            "|---|---:|",
        ]
    )
    lines.extend(
        f"| {k} | {percent(v['coverage'])} |" for k, v in dev["systems"].items()
    )
    lines.extend(
        [
            "",
            "The timeline task evaluates retrieval and reading within a supplied article. It does not establish performance on legal documents or cross-document ownership chains. The CUAD experiments remain separate.",
            "",
            f"Source archive `{run['archive']}`. Rerun with `make eval VERSION=v4` in a clean checkout. Regenerate this report with `make v4-report`.",
        ]
    )
    path = Path(folder).parent / "v4-report.md"
    tmp = path.with_suffix(".part")
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(path)
