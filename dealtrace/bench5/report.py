"""Publish local scorecards from verified aggregate outputs. No predictions are changed."""

import json
from pathlib import Path

from .common import OUT, load, save, sha
from .pack import decisions

NAMES = {
    "graph": "Graph",
    "hybrid": "Hybrid",
    "dense": "Dense",
    "reranked": "Hybrid + cross-encoder",
    "filtered": "Hybrid + cross-encoder + right/date",
    "sql": "SQL routing",
    "all": "Exhaustive replay",
    "shuffled": "Shuffled",
    "bm25": "BM25",
    "text": "Trained text only",
    "trained": "Trained hybrid",
    "nearby": "Trained hybrid + proximity",
}
LLM = [
    "dense",
    "hybrid",
    "reranked",
    "text",
    "bm25",
    "trained",
    "nearby",
    "shuffled",
    "graph",
]


def pct(x):
    return f"{x * 100:.2f}%"


def delta(c):
    low, high = c["ci95"]
    return f"{100 * c['delta']:+.2f} [{100 * low:+.2f}, {100 * high:+.2f}]"


def scorecard(result, impact, audit=None):
    data = {
        "n": result,
        "changes": impact["replay_matched"],
        "curves": {k: v["points"] for k, v in impact["arms"].items()},
    }
    if audit:
        confusion = [a["confusion"] for a in audit["reader_detail"]["arms"].values()]
        data["unknown"] = {
            "truth": sum(confusion[0][0]),
            "predicted": sum(row[0] for matrix in confusion for row in matrix),
        }
    template = Path(__file__).with_name("scorecard.html").read_text()
    if template.count("__BENCH5_DATA__") != 1:
        raise ValueError("Missing scorecard data slot")
    return template.replace(
        "__BENCH5_DATA__",
        json.dumps(data, sort_keys=True, allow_nan=False).replace("<", r"\u003c"),
    )


def reader_details(out, audit):
    detail = audit["reader_detail"]
    graph = detail["arms"]["graph"]["evidence"]
    near = detail["arms"]["nearby"]["evidence"]
    multi = graph["multi"]["complete"] - near["multi"]["complete"]
    single = graph["single"]["complete"] - near["single"]["complete"]
    out.extend(
        [
            "",
            "### Where retrieval gains appear",
            "",
            f"Versus trained proximity, the graph’s net change in completely supported claims was **{multi:+d} on multi-span claims** and **{single:+d} on single-span claims**. The multi-span subset includes the over-budget cases in the headline result. This breakdown separates them to show the effect of the three-span limit.",
            "",
            "These counts split the evidence test by the number of required spans. The last column measures correct answers when retrieval was complete. The set of claims in that column differs across retrievers, so the rates are descriptive.",
            "",
            "| Method | One span found | Two or three spans all found | Correct answers with complete retrieval |",
            "|---|---:|---:|---:|",
        ]
    )
    for arm, record in detail["arms"].items():
        sizes = record["evidence"]
        totals = [sizes[key] for key in ("single", "multi")]
        cells = [f"{v['complete']}/{v['pairs']}" for v in totals]
        cells.append(
            f"{sum(v['correct_given_complete'] for v in totals)}/{sum(v['complete'] for v in totals)}"
        )
        out.append("| " + NAMES[arm] + " | " + " | ".join(cells) + " |")
    out.extend(
        [
            "",
            "### Same-reader results by true class",
            "",
            "Correct decisions divided by claims in each class, with counts of predictions in the last column. Full confusion matrices are available in the audit.",
            "",
            "| Method | "
            + " | ".join(detail["order"])
            + " | Predictions in column order |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for arm, record in detail["arms"].items():
        matrix = record["confusion"]
        cells = [f"{r[i]}/{sum(r)}" for i, r in enumerate(matrix)]
        totals = " / ".join(str(sum(col)) for col in zip(*matrix, strict=True))
        out.append(
            "| " + NAMES[arm] + " | " + " | ".join(cells) + " | " + totals + " |"
        )


def performance(out, result, extra):
    out.extend(
        [
            f"{result['questions']:,} decisions across {result['documents']} distinct normalized document texts. Complete evidence requires every annotated span among three selected spans on each of the {result['positive']:,} annotated pairs. The multi-span subset contains {result['multi']:,} pairs.",
            "",
            "| Retriever | Accuracy | Macro F1 | Complete | Multi-span | Mean span recall | Mean chars | Mean ms | p95 ms | API $/query |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name in LLM:
        if name not in result["arms"]:
            continue
        r = result["arms"][name]
        out.append(
            f"| {NAMES[name]} | {pct(r['accuracy'])} | {pct(r['macro_f1'])} | {pct(r['complete'])} | {pct(r['multi'])} | {pct(r['span_recall'])} | {r['mean_chars']:.0f} | {r['mean_ms']:.1f} | {r['p95_ms']:.1f} | {r['api_usd']:.2f} |"
        )
    out.append("")
    if extra:
        out.extend(
            [
                "Graph minus control, in percentage points. Intervals are 95% paired bootstrap intervals with 5,000 resamples of normalized contract text groups. Wins and losses refer to different outcomes on the same question. These intervals are per comparison, without adjustment for multiple comparisons.",
                "",
                "| Control | Answer Δ [95% CI] | Wins / losses | Complete Δ [95% CI] | Wins / losses | Multi-span Δ [95% CI] |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for name in LLM:
            if name not in result["comparisons"]:
                continue
            r = result["comparisons"][name]
            a, c, m = r["accuracy"], r["complete"], r["multi"]
            out.append(
                f"| {NAMES[name]} | {delta(a)} | {a['wins']} / {a['losses']} | {delta(c)} | {c['wins']} / {c['losses']} | {delta(m)} |"
            )
        out.append("")


def impact_report(out, summary, audit):
    g = audit["arms"]["graph"]
    h = audit["arms"]["filtered"]
    gk, hk = g["first_perfect_k"], h["first_perfect_k"]
    if gk and hk:
        count_g = g["points"][gk - 1]["total_checks"]
        count_h = h["points"][hk - 1]["total_checks"]
        sensitivity = f"At each method’s first perfect budget, the graph used {count_g} checks (up to {gk} per change) and filtered hybrid used {count_h} (up to {hk}). That was {100 * (1 - count_g / count_h):.1f}% fewer candidate checks. The desk also runs an independent safety replay. The check counts cannot be converted to end-to-end speed or analyst time."
    else:
        sensitivity = "At least one method did not recover all affected approvals within 18 checks."
    out.extend(
        [
            "## V5 workflow · approval impact",
            "",
            f"{summary['changes']} fictional changes in {summary['rooms']} seeded rooms. Every room starts with three rights and 18 approvals across two effective dates. Each change uses the same signed-off starting state. Review checks are automated fingerprint comparisons. They do not measure staff time.",
            "",
            "The primary budget is four candidate approvals per change. An exact match means recovering all changed approvals after the common verifier. The harness applies the same arrival cutoff and effective-date eligibility checks to every method. A withdrawal tests the removal of an existing fact. The verifier rejects unchanged findings in every method, so this measures retrieval recall. Each expectation was checked against exhaustive replay.",
            "",
            "| Candidate method | Exact changes | Exact rate | Affected recall | Missed approvals | Checks | Mean ms | Graph Δ [95% CI] |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for method in [
        "dense",
        "hybrid",
        "reranked",
        "filtered",
        "shuffled",
        "sql",
        "all",
        "graph",
    ]:
        row = summary["k"]["4"][method]
        d = delta(row["graph_delta"]) if method != "graph" else "—"
        out.append(
            f"| {NAMES[method]} | {row['correct']} / {summary['changes']} | {pct(row['exact'])} | {pct(row['recall'])} | {row['missed']} | {row['checks']} | {row['mean_ms']:.2f} | {d} |"
        )
    out.extend(
        [
            "",
            "### Review budget sensitivity",
            "",
            sensitivity,
            "",
            "Exact interventions by candidate budget. Values come from the saved candidate order checked against replay. Exhaustive verification always ignores the budget. The complete 1–18 curve is in [the impact audit](v5-impact/audit.json).",
            "",
            "| Method | 1 | 2 | 3 | 4 | 5 | 6 | 8 | 12 | 18 | First perfect budget | Checks at first perfect budget |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key, method in audit["arms"].items():
        scores = method["points"]
        k = method["first_perfect_k"]
        counts = " | ".join(
            str(scores[i - 1]["changes_exact"]) for i in [1, 2, 3, 4, 5, 6, 8, 12, 18]
        )
        out.append(
            f"| {NAMES[key]} | {counts} | {k or '—'} | {scores[k - 1]['total_checks'] if k else '—'} |"
        )
    out.extend(
        [
            "",
            "The SQL route table implements the same confirmed role-to-topic mapping as the graph. SQL parity is an enforced invariant. Both methods receive the same right and dates as the metadata-aware baseline. That baseline reranks all candidates and then filters by right and eligibility, leaving at most six options. A metadata-only scan of all six also suffices.",
            "",
            f"Preparing the signed-off rooms took {summary['store_ms'] / 1000:.1f} s in aggregate. Building the SQL tables took {summary['sql_ms'] / 1000:.3f} s. Text indexing took {summary['embed_ms'] / 1000:.1f} s. Graph timing includes writing the change for new facts and walking incoming links. SQL assumes a prepared table. Reranking scores the entire room before filtering. The estimates omit model startup, human review, the independent safety replay and document preparation. Local API charges were $0. Hardware, electricity and analyst time are excluded.",
            "",
            f"The replay guard detected {summary['dropout_caught']} single missing candidates in a deletion self-test. This removes a candidate from the walk output, without deleting database records. The harness checked {summary['citation_checks']} excerpt and date offsets. The shuffled workflow control samples eligible approvals at the graph’s candidate count and is assigned the same routing cost. Each case reuses its room namespace. Previous graph facts remain isolated by fact and decision IDs. Intervals resample the 16 rooms, which reuse scenario templates and vary labels and parties. They do not estimate performance on new legal language.",
            "",
            "### Scenarios at four checks",
            "",
            "| Change | Graph | Hybrid | Reranked | Right/date filtered | SQL |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for case, n in audit["counts"].items():
        out.append(
            "| "
            + case.replace("_", " ")
            + " | "
            + " | ".join(
                f"{audit['arms'][a]['cases'][case]}/{n}"
                for a in ["graph", "hybrid", "reranked", "filtered", "sql"]
            )
            + " |"
        )
    out.append("")


def write():
    public = OUT / "v5-nli-test"
    desk = load(OUT / "v5-impact/summary.json")
    impact = load(OUT / "v5-impact/audit.json")
    dev = load(OUT / "v5-nli-dev/summary.json")
    result = load(public / "summary.json")
    secondary = load(public / "retrieval.json")
    audit = load(public / "audit.json")
    arms = result["arms"]
    matrix = audit["reader_detail"]["arms"]["graph"]["confusion"]
    base_matrix = audit["reader_detail"]["arms"]["hybrid"]["confusion"]
    unknown = sum(
        row[0]
        for arm in audit["reader_detail"]["arms"].values()
        for row in arm["confusion"]
    )
    clean = audit["sensitivity"]
    out = [
        "# DealTrace V5 benchmark",
        "",
        "[Explore the results and change the approval budget](v5-scorecard.html)",
        "",
        "## Verdict",
        "",
    ]
    out.append(
        f"On the V5 desk simulation, dependency routing recovered all affected approvals in {desk['k']['4']['graph']['correct']}/{desk['changes']} changes at four checks. Metadata-filtered hybrid recovered the complete set in {desk['k']['4']['filtered']['correct']}. The SQL rule join tied the graph. This tests the routing of confirmed facts."
    )
    out += [
        "",
        f"On real NDA review with the same FLAN-T5 reader, graph accuracy was **{pct(arms['graph']['accuracy'])}** versus {pct(arms['hybrid']['accuracy'])} for hybrid and {pct(arms['trained']['accuracy'])} for trained hybrid. The primary structure comparison was graph versus trained proximity on complete evidence. Its change was **{delta(result['comparisons']['nearby']['complete'])} points**.",
        "",
        f"**Reader limitation.** FLAN predicted the absent class {unknown:,} times across the seven methods. That class accounts for {sum(matrix[0])} of the {result['questions']:,} test claims. The graph selected enough evidence to recover more complete sets, but the same reader gained {matrix[2][2] - base_matrix[2][2]} correct contradictions and lost {base_matrix[1][1] - matrix[1][1]} correct entailments versus hybrid. The missing class depresses absolute accuracy across all methods. It does not explain the difference between them.",
        "",
        f"**Multi-span claims.** On {result['multi']} claims requiring several passages, graph coverage was {pct(arms['graph']['multi'])}, ahead of trained hybrid by {delta(result['comparisons']['trained']['multi'])} points and shuffled links by {delta(result['comparisons']['shuffled']['multi'])} points. Shuffled trailed by only {100 * result['comparisons']['shuffled']['complete']['delta']:.2f} points overall, short of the three-point rule.",
        "",
    ]
    for metric, title in [
        ("complete", "Complete evidence"),
        ("multi", "Complete evidence on the multi-span subset"),
        ("accuracy", "Answer accuracy"),
    ]:
        passed = [NAMES[a] for a, checks in result["clears"].items() if checks[metric]]
        out.append(
            title
            + " cleared the three-point margin and positive paired lower bound against "
            + (", ".join(passed) if passed else "none of the controls")
            + "."
        )
        out.append("")
    out += [
        "A graph-specific win needs the threshold against trained hybrid, proximity and shuffled links. The difference from unsupervised hybrid includes the benefit of training labels. These two studies have different inputs, tasks and denominators. Do not pool their results.",
        "",
    ]
    impact_report(out, desk, impact)
    out.extend(
        [
            "## ContractNLI · official test split",
            "",
            f"This separate V5 experiment retrieves evidence for 17 fixed hypotheses in each of {audit['contracts']} NDAs. It uses the [ContractNLI release](https://stanfordnlp.github.io/contract-nli/) by Koreeda and Manning, with the released contract texts, sentence and list-item boundaries, and splits. The trained rankers learn from 423 training documents. Test classification uses the three released labels. Our complete-evidence and span-recall measures are retrieval diagnostics at a fixed budget, distinct from the paper’s evidence scoring.",
            "",
            "### FLAN-T5-small · identical reader on every row",
            "",
            "Every method sees the same document and retrieves three source spans. The reader receives these spans in document order with the same hypothesis and prompt. It takes the highest first-token logit among unknown, yes and no. Inputs over 384 tokens retain the first 300 and last 84 tokens. Coverage is computed before truncation. The shared reader refers to the [quantized model](https://huggingface.co/Xenova/flan-t5-small/tree/311454e83bc784267fd7eef5940ee854144abbec) pinned in the manifest.",
            "",
        ]
    )
    performance(out, result, True)
    out += [
        "### Reader diagnostics",
        "",
        f"Out of {audit['prompt_checks']:,} prompt assignments, {audit['distinct_within_questions']:,} distinct prompts were evaluated after within-question reuse. {audit['over_budget']} annotated claims require more than three spans. Those count as complete-coverage failures for every method.",
        "",
        "| Comparison to graph | Identical prompts | Same verdict | Only graph retrieved all evidence | Answer wins / losses on that subset |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, v in audit["paired"].items():
        out.append(
            f"| {NAMES[name]} | {v['shared_prompts']} | {v['same_verdict']} | {v['complete_only_graph']} | {v['reader_flips_won_on_rescues']} / {v['reader_flips_lost_on_rescues']} |"
        )
    reader_details(out, audit)
    out += [
        "",
        "### Query costs",
        "",
        f"All runs used local CPU inference. API charges exclude electricity, hardware, training and indexing. The study indexed {audit['spans']:,} spans and read {result['edges']:,} typed provision links back from HydraDB. Measured build times in seconds were "
        + ", ".join(f"{k} {v / 1000:.1f}" for k, v in result["build_ms"].items())
        + ". These stages ran once per document. The same prompts reuse the original measured inference time. Per-question retrieval estimates divide batched document work by 17 and include a query encoding estimate. Reported p95 values are amortized estimates, and may differ from live request times.",
        "",
        "| Retriever | Retrieval ms | Mean reader input tokens |",
        "|---|---:|---:|",
    ]
    for name in LLM:
        if name in arms:
            out.append(
                f"| {NAMES[name]} | {audit['retrieval_ms'][name]:.2f} | {arms[name]['mean_tokens']:.1f} |"
            )
    out += [
        "",
        "### What each comparison isolates",
        "",
        "- Dense uses MiniLM embeddings. Hybrid fuses BM25 and dense ranks. Reranked adds a MiniLM cross-encoder on the first eight fused candidates.",
        "- Trained hybrid adds supervised per-hypothesis sentence scores. Proximity adds scores from up to two adjacent spans on either side. Graph adds typed links for list structure, exceptions, headings and references. Shuffled reassigns link destinations within each document and learns its own weights. All four use the same fusion prior.",
        "- Graph links are extracted without labels by a deterministic SelfGraph extractor. Training uses the same rules directly. Test ranking uses the relationships read back from HydraDB and requires equality with extraction. This comparison measures the structural features. It cannot isolate an accuracy advantage for the storage engine.",
        "- The public study evaluates NDA clause selection. The simulated study evaluates V5 assignment review. Neither establishes legal correctness in another matter.",
        "",
        "### Exact-text overlap sensitivity",
        "",
        f"The original split has {result['overlap']['train']} test documents matching normalized training text and {result['overlap']['within']} repeated text entries within test. The scores above retain every official pair. Below, exclude normalized training matches and retain one copy per remaining normalized text. This check does not remove near duplicates.",
        "",
        f"After exclusions, complete evidence versus proximity changed by {delta(clean['comparisons']['nearby']['complete'])} points. Multi-span coverage versus shuffled links changed by {delta(clean['comparisons']['shuffled']['multi'])} points. This is a sensitivity check on the same release.",
        "",
    ]
    performance(out, audit["sensitivity"], False)
    out += [
        "### Secondary diagnostic · supervised linear reader",
        "",
        "A separate fixed classifier learned from out-of-fold text scores for the three highest-scoring text passages. It receives the same evidence selections as the corresponding FLAN reader and can favor selections close to its training distribution. This is a separate answer system.",
        "",
    ]
    performance(out, secondary, True)
    out += [
        "### Validation smoke check",
        "",
        "Eight development contracts were chosen by source hash for a pipeline check. These figures stay separate from the test scores.",
        "",
    ]
    performance(out, dev, False)
    out += [
        "## Reproduction",
        "",
        "Run `make eval VERSION=v5` to build or resume, and `make v5-replay` to verify and regenerate this report from saved decisions. The [run guide](../V5-BENCHMARK.md) documents the controls and artifact layout.",
        "",
        "[Impact manifest](v5-impact/run.json) · [Public manifest](v5-nli-test/run.json) · [FLAN scores](v5-nli-test/summary.json) · [Overlap and prompt audit](v5-nli-test/audit.json) · [Supervised diagnostic](v5-nli-test/retrieval.json)",
        "",
    ]
    (OUT / "v5-report.md").write_text("\n".join(out))
    (OUT / "v5-scorecard.html").write_text(scorecard(result, impact, audit))
    files = [OUT / filename for filename in sorted(decisions())]
    save(
        OUT / "v5-integrity.json",
        {str(p.relative_to(OUT)): sha(p.read_bytes()) for p in files},
    )
    print("Wrote", OUT / "v5-report.md", len(files), "file hashes")


if __name__ == "__main__":
    write()
