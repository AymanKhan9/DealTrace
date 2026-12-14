"""Write user-facing results and an aggregate-only interactive view."""

import json
from pathlib import Path

from ..bench5.common import OUT, load, sha
from .protocol import ARMS, READERS, folder

NAMES = {
    "reader": "V6 evidence reader",
    "linear": "V5 supervised",
    "raw": "Raw FLAN",
    "calibrated": "Calibrated FLAN",
    "combined": "V6 + FLAN",
    "dense": "Dense",
    "hybrid": "Hybrid",
    "reranked": "Hybrid + reranker",
    "trained": "Trained hybrid",
    "nearby": "Proximity",
    "shuffled": "Shuffled",
    "graph": "Graph",
}
KEYS = {
    "head_vs_linear": "V6 − V5 supervised",
    "head_vs_raw": "V6 − raw FLAN",
    "calibration_vs_raw": "Calibrated − raw FLAN",
    "combined_vs_head": "V6 + FLAN − V6",
    "combined_vs_linear": "V6 + FLAN − V5 supervised",
    "combined_vs_raw": "V6 + FLAN − raw FLAN",
}


def pct(x):
    return f"{100 * x:.2f}%"


def diff(d, k="accuracy"):
    a, b = d[k + "_ci"]
    return f"{100 * d[k]:+.2f} [{100 * a:+.2f}, {100 * b:+.2f}]"


def compare(lines, name, v):
    lines.append(
        f"| {name} | {diff(v)} | {diff(v, 'macro_f1')} | {v['wins']} / {v['losses']} |"
    )


def details(lines, result, selected):
    arms = result["arms"]
    graph = arms["graph"]
    lines.extend(
        [
            f"{result['questions']:,} decisions across {result['contracts']} contracts and {result['groups']} normalized text groups. Of these, {result['evidence_claims']} claims have gold spans and {result['multi']} need multiple spans.",
            "",
            "### Same graph evidence, different readers",
            "",
            "| Reader | Accuracy | Macro F1 | Absent recall | Entailment recall | Contradiction recall | Multi-span accuracy | Mean ms | p95 ms |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key in READERS:
        r = graph["readers"][key]
        values = " | ".join(
            map(pct, [r["accuracy"], r["macro_f1"], *r["recall"], r["multi_accuracy"]])
        )
        lines.append(
            f"| {NAMES[key]} | {values} | {r['mean_ms']:.1f} | {r['p95_ms']:.1f} |"
        )
    header = [
        "",
        "Paired differences in percentage points, with 95% contract bootstrap intervals. Wins and losses count different correctness outcomes on the same question.",
        "",
        "| Comparison | Accuracy Δ | Macro F1 Δ | Wins / losses |",
        "|---|---:|---:|---:|",
    ]
    lines.extend(header)
    for key, v in KEYS.items():
        compare(lines, v, result["ablations"]["graph"][key])
    lines.extend(
        [
            "",
            "### Same reader, different retrieval",
            "",
            f"The product uses **{NAMES[selected]}** based on validation. The last column counts FLAN prompts truncated at 384 tokens. Span coverage is measured before truncation. The evidence reader uses the same three spans in full.",
            "",
            "Complete evidence requires all annotated passages in the three selections. Its denominator excludes absent claims. Multi-span coverage and accuracy use only claims that require two or more passages.",
            "",
            "| Retrieval | Complete evidence | Multi-span coverage | Accuracy | Macro F1 | Multi-span accuracy | Mean ms | p95 ms | Truncated |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key in ARMS:
        row = arms[key]
        r = row["readers"][selected]
        lines.append(
            f"| {NAMES[key]} | {pct(row['evidence'])} | {pct(row['multi_complete'])} | {pct(r['accuracy'])} | {pct(r['macro_f1'])} | {pct(r['multi_accuracy'])} | {r['mean_ms']:.1f} | {r['p95_ms']:.1f} | {row['truncated']} |"
        )
    lines.extend(header)
    for key, v in result["graph_deltas"][selected].items():
        compare(lines, "Graph − " + NAMES[key], v)
    lines.extend(
        [
            "",
            "### Full same-LLM comparison",
            "",
            "Every method passes three source-ordered passages through the same frozen FLAN-T5-small prompt. Calibration uses only its three scores. The combined system adds a supervised legal reader and a learned correction from those scores. All methods share each set of reader weights.",
            "",
            "| Retrieval | Raw accuracy | Calibrated accuracy | Combined accuracy | Combined F1 | Mean combined ms | Graph Δ combined accuracy |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key in ARMS:
        r = arms[key]["readers"]
        change = (
            diff(result["graph_deltas"]["combined"][key]) if key != "graph" else "—"
        )
        lines.append(
            f"| {NAMES[key]} | {pct(r['raw']['accuracy'])} | {pct(r['calibrated']['accuracy'])} | {pct(r['combined']['accuracy'])} | {pct(r['combined']['macro_f1'])} | {r['combined']['mean_ms']:.1f} | {change} |"
        )
    review = graph["review"]
    a, b = review["reader"], review["linear_matched"]
    lines.extend(
        [
            "",
            "### Triage at equal coverage",
            "",
            f"The training-derived V6 confidence threshold is {result['threshold']:.4f}. It left {a['accepted']:,} of {result['questions']:,} claims ({pct(a['coverage'])}) outside the priority queue. At this same count, V6 made {a['errors']} errors, including {a['missed_contradictions']} missed contradictions. V5 supervised made {b['errors']} errors, including {b['missed_contradictions']} missed contradictions. Every claim, including every flagged claim, remains in all headline scores.",
            "",
            f"The run evaluated {result['unique_prompts']:,} distinct prompts after within-question reuse and used {result['graph_edges']:,} provision links. Document preparation in seconds was "
            + ", ".join(f"{k} {v / 1000:.2f}" for k, v in result["build_ms"].items())
            + f". Recomputing the cached text margins cost {result['margin_ms'] / 1000:.2f} seconds separately.",
            "",
        ]
    )
    if "clean" in result:
        clean = result["clean"]
        g = clean["arms"]["graph"]["readers"][selected]
        lines.extend(
            [
                "### Exact-overlap sensitivity",
                "",
                f"Removing normalized training matches and retaining one copy per remaining test text leaves {clean['contracts']} contracts. Graph accuracy is {pct(g['accuracy'])} and macro F1 is {pct(g['macro_f1'])}. The V6 reader’s F1 change from V5 supervised is {diff(clean['ablations']['graph']['head_vs_linear'], 'macro_f1')} points. Its accuracy change from ordinary hybrid with the same product reader is {diff(clean['graph_deltas'][selected]['hybrid'])} points. This check cannot rule out near-duplicate templates.",
                "",
            ]
        )


def write():
    validation, test = [
        load(folder(k) / "summary.json") for k in ("validation", "test")
    ]
    if validation["run"] != test["run"]:
        raise ValueError("Reader changed between splits")
    selected = "combined" if validation["flan_adds_value"] else "reader"
    primary = validation["ablations"]["graph"]["head_vs_linear"]
    added = validation["ablations"]["graph"]["combined_vs_head"]
    changed = "cleared" if validation["strong_head_gain"] else "fell short of"
    g = test["arms"]["graph"]["readers"][selected]
    h = test["arms"]["hybrid"]["readers"][selected]
    trained = test["arms"]["trained"]["readers"][selected]
    won = "cleared" if test["graph_specific"][selected] else "fell short of"
    lines = [
        "# DealTrace V6 · NDA decisions",
        "",
        "[Interactive scorecard](v6-scorecard.html) · [Reproduction guide](../V6.md)",
        "",
        "## Decision",
        "",
        f"The new evidence reader {changed} the preset validation rule of a three-point macro F1 improvement with a positive lower bound over the V5 supervised reader. Its F1 delta was **{diff(primary, 'macro_f1')} points** and its accuracy delta was {diff(primary)}.",
        "",
        f"Adding FLAN changed validation macro F1 by {diff(added, 'macro_f1')} points. The deployment rule selects **{NAMES[selected]}**.",
        "",
        f"On the secondary replay, graph retrieval with that reader scored **{pct(g['accuracy'])} accuracy**. Ordinary hybrid scored {pct(h['accuracy'])} and trained hybrid {pct(trained['accuracy'])}. Graph {won} the separate three-point accuracy rule against all matched controls. The difference from ordinary hybrid also includes the effect of retrieval supervision.",
        "",
        "## Fresh validation",
        "",
        "These development contracts exclude those used by the V5 pilot and smoke run and exact normalized overlap with training or test. This is the primary comparison for the reader change.",
        "",
    ]
    details(lines, validation, selected)
    lines.extend(
        [
            "## Official test split · secondary replay",
            "",
            "This uses every contract in the [Stanford ContractNLI](https://stanfordnlp.github.io/contract-nli/) official test split. V5 aggregate results informed the decision to build V6. The official split is therefore a follow-up observation. All original retrieval selections are reused, with fresh FLAN scores and a training-only V6 reader.",
            "",
        ]
    )
    details(lines, test, selected)
    lines.extend(
        [
            "## Cost and interpretation",
            "",
            "Each reader has $0 in API charges per question. Local compute, electricity, model training, database ingestion and analyst time are excluded. Query estimates add the measured retrieval time, amortized classifier inference and the FLAN call when used. Test retrieval timing comes from V5. Each reused prompt is charged its original duration. These estimates exclude indexing, startup and network time.",
            "",
            "Three-class macro F1 averages class F1 with equal weights. Paired bounds use 5,000 resamples of normalized contract groups. Intervals describe individual comparisons without multiplicity adjustment. Absence is an annotation class. Low confidence is a separate signal for manual review. A high score is no guarantee of correctness.",
            "",
            "Validation retrieves from live SelfGraph and HydraDB. The graph arm also includes training labels and proximity features. Compare it to trained hybrid, proximity and shuffled links to isolate the contribution of structure. The shared head learned from out-of-fold text selections, so its training distribution is closer to supervised retrieval. The public benchmark supplies passage boundaries. The upload screen segments raw text itself and is outside these accuracy figures.",
            "",
            "[Validation manifest](v6-validation/run.json) · [Validation scores](v6-validation/summary.json) · [Secondary test scores](v6-test/summary.json)",
            "",
        ]
    )
    (OUT / "v6-report.md").write_text("\n".join(lines))
    data = {
        "validation": validation,
        "test": test,
        "selected": selected,
        "labels": NAMES,
    }
    template = Path(__file__).with_name("scorecard.html").read_text()
    (OUT / "v6-scorecard.html").write_text(
        template.replace(
            "__DATA6__",
            json.dumps(data, separators=(",", ":"), allow_nan=False).replace(
                "<", r"\u003c"
            ),
        )
    )
    print("V6 verified", selected, sha((OUT / "v6-report.md").read_bytes()))


if __name__ == "__main__":
    write()
