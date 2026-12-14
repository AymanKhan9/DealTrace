# DealTrace • 48-hour build brief

**Who holds the rights, what changes if we buy them, and which document proves it?**

Start with a life sciences transaction team buying a portfolio of licenses. The work product is a diligence schedule that a lawyer can review and export. Each row names an agreement, the party holding a particular right, a trigger, the action to investigate, the deadline basis, and linked sources. Redactions, missing exhibits, uncertain dates and conflicting claims get a review flag. A reviewer can accept a row or send it back for investigation.

## The first 90 seconds

1. Open the [2019 agreement](https://www.sec.gov/Archives/edgar/data/1175680/000119312520004683/d855842dex105.htm). Ask who held the US commercialization license on December 31, 2021. With only the original document, show Vyera as the original licensee and mark subsequent transfers unverified.
2. Add [Regnum’s 8-K](https://www.sec.gov/Archives/edgar/data/1716324/000147793222000165/rgmp_8k.htm) and [Exhibit 10.1](https://www.sec.gov/Archives/edgar/data/1716324/000147793222000165/rgmp_ex101.htm). Highlight the recital about Vyera to SevenScore and the operative transfer from SevenScore to Regnum. The 8-K says January 3, 2022. The exhibit makes the assignment effective December 23, 2021. Keep the question date fixed. As the evidence cutoff advances, the historical answer becomes Regnum. Show which previously reviewed rows need a second look.
3. Rewind to the original contract. Under a hypothetical acquisition of Vyera, follow §14.6 to §1.19 and §2.6. Ask whether the buyer’s product qualifies. Open §1.27 and highlight the redaction. Request the unredacted definition. Offer a conditional view if counsel confirms the trigger, linking the alternatives in §2.6 and notice in §11.2(c). Never treat the hypothetical as a fact about the later assignment.
4. Switch to the measured results. Show a genuine retrieval win and a loss, with the exact source passages delivered to each model. End with the export a deal team takes into its closing meeting.

## Architecture

- Parse documents into sections and smaller passages, preserving immutable source hashes and character offsets. Use the same passage store for all arms.
- Use SelfGraph's text ingestion with a typed schema and a custom extractor for numbering, references and defined terms. Extract parties, rights, transfers, conditions and exceptions from the source with a model where needed. Check quoted text against the original before admitting edges. Scope names to their agreement. Keep unresolved references visible.
- Persist through SelfGraph's HydraDBStore. Test a new write, a two-hop read and a source lookup on Ship first. Use a pinned local HydraDB node for reproducible runs if the cloud connection is unavailable. See [SelfGraph backends](https://github.com/hydra-db/selfgraph/blob/main/docs/backends.md) and [HydraDB](https://github.com/hydra-db/hydradb).
- Store assignment events with the specific agreement, right, parties, effective date, reported execution date and source availability. A retrospective import must preserve the difference between publication and system ingestion. Query both effective date and evidence cutoff. Keep conflicting claims when dates are ambiguous.
- Seed retrieval with the same dense hits as the baseline. In HydraDB, follow typed section references, definition links and exception links up to two hops. Rank by relevance and path type, deduplicate, and fit the same context limit. Keep high-ranking direct passages. Pass raw source text to the shared answerer. Store selected paths and source offsets for audit.
- Reverse-traverse from a new transfer to affected agreements and previously reviewed rows. Show a diff and require review before changing an approved conclusion. This is the feature to sell.

## Evidence plan

Use [The Atticus Project’s CUAD v1](https://github.com/The-Atticus-Project/cuad) under CC BY 4.0. Credit the creators and cite the paper in the release. Run `python3 inspect_cuad.py` to verify the archive and reproduce the counts. The training contract used in the demo has three change-of-control answers beginning at character offsets 44,017, 152,343 and 152,835.

- Split training by contract for development. Keep test annotations out of indexes, prompts, examples, caches and retrieval. Use the entire official test set once the configuration is locked. Benchmark queries are scoped to their own contract. Exclude the additional SEC filings from CUAD.
- Compare dense retrieval, dense plus BM25 and reranking, and that same hybrid system with graph expansion. Include a neighboring-passage control and an edge-off ablation. Match answer model, prompt, passage boundaries, context budget, output schema, retry policy and concurrency. Tune each retriever on development data. Both can return no answer.
- First gate on development data is complete gold-span coverage within the context budget. If traversal hurts, inspect which direct hits were displaced. Try preserving direct hits and reserving expansion for explicit references. Stop adding extraction features if the gap persists.
- Predict verbatim spans with confidence, verify offsets, and score with the [official evaluator](https://github.com/The-Atticus-Project/cuad/blob/main/evaluate.py). Report AUPR and precision at 80% recall plus binary clause-presence accuracy, balanced accuracy, missed positive rate and complete evidence recall. Define presence thresholds on development. Report paired confidence intervals by resampling contracts. Show every category and separate multi-span results.
- `make eval` should fetch checksum-pinned data, rebuild both indexes, run inference and score without cached answers. Save model versions, settings, code hash, prompts, traces, token counts, errors and timestamps. Report mean dollars per question, one-time ingestion and amortized costs, p50/p95 wall time, and index build time. Include a separate cached replay mode for judges. Replaying logs cannot measure fresh latency.
- CUAD measures clause extraction. Test date-sensitive ownership separately with dated fixtures, including missing evidence, a retrospective transfer and a redacted condition. Report these as demo checks only.

## Ship order

| Hours | Deliverable |
|---|---|
| 0–4 | Verify cloud access and SelfGraph ingestion. Run the official scorer on a small training fixture. Start buyer outreach if authorized. |
| 4–12 | Build dense and hybrid baselines, graph expansion and the development coverage report. |
| 12–20 | Fix retrieval failures, validate span outputs, measure throughput and cost, freeze the evaluation config. |
| 20–32 | Start the full run. Build the dated assignment replay, evidence viewer and review queue while it runs. |
| 32–40 | Inspect results, publish paired wins and losses, export the diligence schedule, rehearse demo. |
| 40–48 | Verify clean rerun and cached replay, record backup, submit. If time permits, propose a small upstream SelfGraph test or documentation improvement based on a real integration issue. |

## Commercial test

Offer a fixed-price pilot at $500 for one historical deal room of up to 100 agreements. This is a hypothesis. Ask a partner for a completed, authorized diligence schedule, compare review time and missed issues against their work, and ask whether they would pay for the next room. Start with public examples. Track time to a reviewed schedule and corrections per agreement. A paid pilot or a named buyer willing to test is stronger evidence than a projected market size.
