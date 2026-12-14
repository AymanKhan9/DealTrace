"""Write one readable result sheet from matching completed split summaries."""

import argparse
import json
from pathlib import Path

LABELS = {
    "dense": "Dense",
    "hybrid": "Hybrid",
    "neighbors": "Proximity",
    "graph": "Graph",
    "shuffled": "Shuffled",
    "bundle": "Text bundle",
}


def read_run(path):
    manifest = json.loads((path / "run.json").read_text())
    summary = json.loads((path / "summary.json").read_text())
    if (
        not manifest.get("finished")
        or summary["run"] != manifest
        or manifest["contracts"] * 41 != summary["questions"]
    ):
        raise ValueError(f"Incomplete run in {path}")
    return summary


def numbers(metrics):
    return " | ".join(
        f"{metrics[k] * 100:.2f}%"
        for k in ("accuracy", "balanced_accuracy", "complete", "multi", "aupr", "p80")
    )


def render(root, version):
    test = read_run(root / (version + "-test"))
    dev = read_run(root / (version + "-dev"))
    for field in ("model_hash", "code"):
        if dev["run"][field] != test["run"][field]:
            raise ValueError("Validation and test do not match")
    if test["questions"] != 4182:
        raise ValueError("Official split incomplete")
    lines = [
        f"# DealTrace {version.upper()} · CUAD",
        "",
        "## Official test · extractive reader",
        "",
        f"Run `{test['run']['id']}` evaluated 4,182 questions across 102 contracts. Coverage is measured on {test['paired']['hybrid']['positive']:,} positive questions. Multi-span coverage uses only questions with several annotated spans.",
        "",
    ]
    if version == "v3":
        lines.extend(
            [
                "This follow-up uses the same official split after V2 aggregate scores were known. V3 fixes the best hybrid passage and the confidence assigned to each passage. All learned arms therefore share the same presence decision.",
                "",
            ]
        )
    lines += [
        "| Retriever | Accuracy | Balanced | Complete | Multi-span | AUPR | P@80 | Mean ms | p50 ms | p95 ms | API USD/query |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, m in test["systems"].items():
        lines.append(
            f"| {LABELS[arm]} | {numbers(m)} | {m['mean_ms']:.2f} | {m['p50_ms']:.2f} | {m['p95_ms']:.2f} | {m['api_usd_per_query']:.2f} |"
        )
    lines += [
        "",
        f"Local inference excludes hardware and electricity. Initial text indexing took {test['index_ms'] / 1000:.1f} seconds and graph ingestion and projection took {test['graph_ms'] / 1000:.1f} seconds. Query latency excludes both. Dense ranks by vectors and uses hybrid confidence.",
        "",
        "## Paired change in complete coverage",
        "",
        "Wins and losses count positive questions. Differences and 95% intervals are in percentage points. The bootstrap resamples whole contracts 2,000 times.",
        "",
        "| Graph versus | Wins | Losses | Difference | 95% interval |",
        "|---|---:|---:|---:|---:|",
    ]
    for k, p in test["paired"].items():
        lo, hi = p["interval95"]
        lines.append(
            f"| {LABELS[k]} | {p['wins']} | {p['losses']} | {100 * p['delta']:+.2f} | {100 * lo:+.2f} to {100 * hi:+.2f} |"
        )
    pair = test["paired"]
    passed = test["evidence_gate"] and all(
        pair[k]["delta"] >= target and pair[k]["interval95"][0] > 0
        for k, target in [("hybrid", 0.03), ("dense", 0.05)]
    )
    lines += [
        "",
        "The graph met the requested gain criteria."
        if passed
        else "The graph fell short of the requested gain criteria.",
        "",
        "## Training-split validation",
        "",
        f"{dev['questions']:,} questions on {dev['run']['contracts']} contracts. Validation timing can use cached indexes.",
        "",
        "| Retriever | Accuracy | Balanced | Complete | Multi-span | AUPR | P@80 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for k, m in dev["systems"].items():
        lines.append(f"| {LABELS[k]} | {numbers(m)} |")
    if version == "v2":
        lines += ["", "## Separate Qwen sample", ""]
        folder = root / "v2-test-llm-2"
        if (folder / "summary.json").exists():
            llm = json.loads((folder / "summary.json").read_text())
            meta = json.loads((folder / "run.json").read_text())
            if (
                llm["source_id"] != test["run"]["id"]
                or llm["questions"] != 82
                or llm["stamp"] != meta["stamp"]
            ):
                raise ValueError("Unmatched Qwen sample")
            lines += [
                "Qwen2.5 0.5B selected passages on two questions per category, 82 in total. This descriptive sample uses one shared prompt. Total time includes retrieval and generation. API cost is zero.",
                "",
                "| Retriever | Accuracy | Balanced | Mean input tokens | Mean output tokens | Mean total seconds |",
                "|---|---:|---:|---:|---:|---:|",
            ]
            for k, m in llm["systems"].items():
                lines.append(
                    f"| {LABELS[k]} | {m['accuracy'] * 100:.2f}% | {m['balanced_accuracy'] * 100:.2f}% | {m['mean_prompt_tokens']:.1f} | {m['mean_completion_tokens']:.1f} | {m['mean_ms'] / 1000:.2f} |"
                )
        else:
            lines.append(
                "The separate 82-question Qwen run has no completed summary yet."
            )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version", choices=["v2", "v3"])
    version = parser.parse_args().version
    root = Path("results")
    report = root / (version + "-report.md")
    report.write_text(render(root, version))
    print(report)
