# DealTrace V5 benchmark guide

There are two evaluations. **Clause retrieval** asks which passages in a real NDA support a claim. **Approval impact** asks which findings must be checked again after a confirmed change. They have different populations, evidence and scoring rules. The report keeps their results separate.

[Read the local report](results/v5-report.md) · [Open the interactive comparison](results/v5-scorecard.html) · [Verify the saved files](results/v5-integrity.json)

## Run from source

Use Linux x86-64, Python 3.12 through uv, GNU Make, Docker, a working user systemd manager, flock, curl and OpenSSL. Allow loopback ports 17687 and 19090 for the local database. On first use the runner downloads the pinned SelfGraph revision, HydraDB image, Python packages, Stanford release, MiniLM models and FLAN weights. All inference runs locally. The studies use only public or generated data. They need no account credentials, user matters or Ship writes.

```sh
make eval VERSION=v5
```

This command trains, evaluates, checks both studies, and writes the report, scorecard and bundles. In the **standalone benchmark archives**, plain `make eval` selects V5. In the full repository, plain `make eval` selects V6. Use `VERSION=v5` for this study alone. Each completed room and contract is checkpointed. Repeating the command reuses matching checkpoints. For new timings, extract the source-only ZIP into an empty directory. Do not run another DealTrace database on the same ports. Use `make stop` after a standalone run when nothing else uses the local node.

| Command in the project root | Scope |
|---|---|
| `make setup` | Install the locked environment |
| `make v5-bench-test` | Offline benchmark unit tests after setup |
| `make v5-impact` | Simulated approval changes, with a full replay check |
| `make v5-contracts` | Train, verify eight development contracts and evaluate all official test contracts |
| `make v5-replay` | Recheck saved decisions and regenerate reports and archives without inference or a running database |
| `make eval VERSION=v5` | All benchmark stages |

The launcher takes the shared workspace lock and requires at least 3,584 MiB available for each stage. It puts Python in a systemd scope with a 1,800 MiB soft threshold, 2,500 MiB maximum and 128 MiB swap limit. The local demo node is separate, with a 4 GiB memory limit and 512 MiB swap allowance. The database launcher checks for 6 GiB available before starting a stopped node. Keep legacy benchmark nodes stopped. The unit tests use the smaller application scope.

## Check the result without inference

Extract [v5-repro.zip](results/v5-repro.zip) into a fresh directory and run the following commands from there.

```sh
sha256sum -c SHA256SUMS
make setup
make v5-bench-test
make v5-replay
```

Replaying checks the public release, so it needs access to the pinned dataset on the first run. For an offline replay after setup, place a previously verified ContractNLI ZIP at `.cache/bench5/nli.zip`. The reader and encoder weights are unnecessary for replay. Use [v5-source.zip](results/v5-source.zip) for cold inference. Neither archive includes raw contracts, the local database, application data, model weights, a Python pickle or local settings. The source archive contains only the code, tests, launchers, dependency locks and guide. The replay archive also contains the recorded decisions, typed link indices, prompt hashes, timing observations, scores and reports. The hashes check consistency with the supplied files. They cannot authenticate their author.

## Public study

The [Stanford ContractNLI release](https://stanfordnlp.github.io/contract-nli/) contains contracts and expert annotations. The test uses all 123 official documents and all 17 fixed hypotheses per document. The three possible answers are entailment, contradiction and absence of mention. The corpus for each request is the associated full NDA split at the release's sentence and list-item boundaries. The task assumes known boundaries and a fixed question set. It does not evaluate open-ended question generation, OCR or automatic segmentation.

### Train and freeze

- Fit per-hypothesis linear sentence classifiers on 423 training contracts. Use three folds grouped by the hash of lower-cased, whitespace-normalized contract text to produce out-of-fold features for the learned rankers and secondary classifier. The stacked sentence models are then fit on all training contracts for inference. The structural rules operate on document text without hypotheses, labels or gold evidence.
- The development check uses the first eight contracts in normalized-text hash order to exercise the pipeline. A small timing pilot also used development documents. No test labels select parameters. The test requires the completed validation run to match the code, dependencies, dataset, model files, fitted model hash and plan. The [test manifest](results/v5-nli-test/run.json) records those inputs.
- Keep the original official split, including repeated texts. Report a sensitivity calculation excluding normalized matches to training and retaining one occurrence of each remaining normalized test text. This diagnoses literal overlap, with no attempt to remove near duplicates.

### Methods

1. Dense retrieval ranks spans by cosine similarity using the pinned all-MiniLM-L6-v2 model. Hybrid combines dense and BM25 ranks with reciprocal rank fusion (constant 10). Reranked hybrid scores its top eight with MS MARCO MiniLM and gives the cross-encoder rank twice the weight of each individual retrieval rank.
2. Trained hybrid adds a supervised sentence score learned on the training split. Proximity adds scores of passages up to two positions away on each side. Graph includes those same features and aggregates scores along typed list, exception, heading and reference links. The shuffled model retains link source and type, randomly replaces the destination with a different non-self passage drawn within the same contract, and learns weights on that control. A replacement can coincide with the original destination. Each arm gets the same hybrid prior. Shuffling preserves outgoing counts, while incoming counts may change. This is a single deterministic shuffle per normalized contract.
3. A deterministic SelfGraph extractor attaches offsets and verbatim quotes to relationships. Training uses its direct projection. During the live evaluation, the graph ranker consumes edges read back from HydraDB and rejects any mismatch with the projection. This tests the value of structural features. Database correctness is checked separately from retrieval quality.
4. Each of seven retrievers passes its top three spans, reordered by source position, to the same [quantized FLAN-T5-small model](https://huggingface.co/Xenova/flan-t5-small/tree/311454e83bc784267fd7eef5940ee854144abbec). The prompt is identical except for the evidence and hypothesis. The decoder chooses the highest first-token score among unknown, yes and no. Each label is verified to be a single token before EOS. There is no calibration. A long input keeps its first 300 and final 84 tokens. The three-span budget allows variable lengths. The report includes mean lengths. Identical prompts within one question reuse the same timed verdict.
5. A secondary supervised linear reader sees only the selected passages' text classifier outputs. It was trained on top-three out-of-fold text selections, which may favor that distribution. Its scores are separate from FLAN results. Two extra retrieval controls, standalone BM25 and supervised text alone, appear in that diagnostic.

### Endpoints and limitations

The primary comparison is graph versus trained proximity on **complete evidence at three spans**. It counts all and only claims with gold evidence. Every annotated span must be among the selected three before reader truncation. Over-budget claims count as misses. The multi-span subset requires at least two annotations. Mean span recall averages each annotated claim's fraction found. These retrieval diagnostics differ from the paper's mAP. Answer accuracy and macro F1 use all 2,091 released labels, including claims without evidence.

The written decision rule requires a gain of at least three percentage points and a positive lower 95% paired bound for each claimed decisive comparison. A graph-specific claim must clear trained hybrid, proximity and shuffled links on the same metric. Differences against untrained methods also reflect access to supervised training labels. The multi-span breakdown and reader diagnostics help locate gains. They do not replace the primary comparison.

Uncertainty uses 5,000 paired resamples of normalized document groups with seed 51214. Each draw carries all of the selected groups' claims. Intervals are per comparison without multiplicity adjustment. A point estimate can exceed three points while its interval still includes smaller effects.

## V5 workflow study

The [workflow manifest](results/v5-impact/run.json) fixes seed 251214, 16 generated rooms, 12 interventions apiece, and budgets of 1, 2, 4, 8 and 18 checks. The primary limit is four, the maximum number of approvals actually affected in these templates. Each room starts with three rights, holder, scope and consent findings, and two as-of dates. All changes start from that same room baseline. The graph namespace is reused within the room and queries restrict results to the relevant identifiers. Names, approval order and wording vary within a small template family.

The scenarios include a new assignment, a backdated assignment, recital evidence, partial and conditional transfers, conflicting and same-day changes, a return, a consent restriction, late and future changes, and withdrawal. The harness applies the common arrival cutoff and effective-date rule. It checks citation round-trips and verifies that conflict, return and same-day fixtures remain unresolved. Every method receives the same confirmed evidence. Text queries include the right, role and document excerpt. Candidate approval texts include their right, topic, date, prior conclusion and path quotes.

- V5 walks reverse dependencies in SelfGraph and HydraDB. SQL implements the same routing rules. The two candidate sets must agree. The shuffled control samples date-eligible approvals at the graph candidate count.
- Hybrid fuses BM25 and MiniLM. Reranked hybrid adds a cross-encoder over the room. The strongest retrieval comparison also filters by exact right and shared eligibility, leaving at most six approvals. A metadata scan already suffices at six. The graph and SQL have the additional explicit mapping from roles to topics.
- The shared desk fingerprint verifier checks selected approvals. Exhaustive replay checks all eligible approvals and ignores the budget. The audit requires every fixture expectation to equal that replay. Unchanged candidates cannot become false positives under this verifier. The useful measures are affected-approval recall, the fraction of changes where every affected approval was found, and how many automated checks were performed.
- The primary rule requires complete recall and an exact-set gain of at least five points with a positive lower 95% paired bound against each hybrid at four checks. Intervals resample rooms. The additional 1–18 budget curve is computed afterwards from saved orders. A guard test removes each necessary candidate in turn from the graph output and checks that the application's independent replay detects the omission.

These are engineering fixtures with no independently annotated legal outcomes. They quantify routing behavior given confirmed facts. They cannot establish extraction accuracy, lawyer time saved or a storage-engine advantage over SQL.

## Reading latency and cost

API charges are zero for local model inference. Hardware, power, setup, training and human confirmation are separate. Public experiment timings combine retrieval costs amortized over each contract's 17 claims and the recorded model call for each prompt. Embedding, provision scoring, BM25 initialization and graph ingestion are reported separately. Graph workflow timings include adding new facts and reading back dependencies. SQL timings use prepared tables. The workflow timings exclude the independent safety check and report the common verifier only for the candidates examined. These local CPU timings are useful for sizing, and depend on machine load.
