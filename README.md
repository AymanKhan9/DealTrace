# DealTrace

**[Open the live app](https://dealtrace-tau.vercel.app/)** · [Try the NDA demo](https://dealtrace-tau.vercel.app/demo/) · [Review your own NDA](https://dealtrace-tau.vercel.app/browser/)

DealTrace connects clauses in legal contracts so deal teams can find exceptions, trace licensing rights and verify findings against the source.

The live app runs in your browser without an account. [Run the full workspace locally](#run) to explore the CytoDyn license, track transfers and review changes to prior decisions.

## Reproduce the hackathon results

Run `make eval` from a fresh clone on Linux with Docker, user systemd, uv, Git, GNU Make, flock, curl and OpenSSL. No API keys are required. The first run downloads the pinned models and [Stanford ContractNLI](https://stanfordnlp.github.io/contract-nli/) release, starts a local HydraDB node, builds SelfGraph links and evaluates all 2,091 test claims. Budget about 75–100 minutes on a laptop CPU, plus downloads. This estimate comes from stage logs. Subsequent runs verify and reuse matching checkpoints. Use a clean checkout for fresh latency measurements. See [V6 setup and limitations](V6.md).

[View the measured results and real example](BENCHMARK.md). The command prints a summary and writes `results/v6-submission.md` with accuracy, per-question API charges and latency, the paired graph–vector difference, multi-passage coverage and the evidence path for document 21. The test run reuses the official split previously evaluated for V5. The separate validation set measures the reader change.

The matched **V6 + FLAN** comparison uses the same trained reader and FLAN-T5-small correction for each retriever. The report separately shows raw FLAN and the deployed V6 reader, which omits FLAN. The graph system also uses supervised retrieval. Its difference from vector search includes both training and structure.

## Homepage and releases

After starting the local server, open the [local homepage](http://127.0.0.1:8731/) and select **Open workspace** to explore the [CytoDyn case](http://127.0.0.1:8731/?view=timeline). Use **Find a tool** or Ctrl/Cmd + K in the desktop sidebar to switch views.

The [public website ZIP](results/dealtrace-site.zip) includes the homepage, the saved example, the in-browser reader and the Personal download. Extract it on a static HTTPS host, preserving the directories. Its links lead to the self-contained tools. The private case server, rights ledger, user documents and credentials are excluded. The live case and local API key settings require the local app. Keep both local services on loopback.

After the V6 artifacts and dependencies are ready, run `make site` to rebuild the releases and local UI. With the local service running on port 8731, `make site-test` exercises both builds with a fictional document and an empty simulated profile. The test serves the ZIP from memory without publishing it.

## Browser edition

[Open the browser reader](https://dealtrace-tau.vercel.app/browser/) · [Download for personal use](https://dealtrace-tau.vercel.app/browser/dealtrace-personal.zip) · [Static hosting bundle](results/dealtrace-browser.zip)

**Review your own NDA without an account.** Open the standalone [index.html](results/dealtrace-browser/index.html) directly or serve the contents of the browser hosting bundle over HTTPS. Choose a UTF-8 text file with 3–600 passages, up to 180,000 characters and 5 MiB. The weights, clause rules and review tools are embedded. Use a current browser with Web Crypto and DecompressionStream. Review progress lives in memory. Export Evidence JSON before leaving and restore it against the same document and reader. Exports contain source text.

### Personal HydraDB keys and full V6 screening

Open [personal settings in the local app](http://127.0.0.1:8731/browser/#hydradb). If you only have the [personal ZIP](results/dealtrace-browser/dealtrace-personal.zip), extract it and run the following in that folder with uv and Git installed.

```sh
uv run --frozen --no-dev --python 3.12 connect.py --full
```

The first start installs dependencies and downloads checksum-pinned MiniLM encoders. The package contains the validated V6 classifier and ranker. Use trusted copies only. The separate command `python3 connect.py` needs only Python 3.10+ and supports lightweight browser review plus optional link saving. Static websites and standalone HTML offer the download and keep the credential form disabled.

1. At the **127.0.0.1** address, select **HydraDB key** in the top bar before selecting a document. Paste your own key and database name. Check **Remember this key on this device**, then choose **Save encrypted key** with a separate, unique passphrase of at least 12 characters. The default keeps the key in this tab for the session only. No account is contacted for saving or unlocking.
2. Select **Check connection** to read database status and collection access. Authorize the next document to use Ship and choose **Screen with Ship**. In full mode, Python processes text or HTML locally, SelfGraph extracts the graph in memory, and the V6 ranker uses the verified Ship links with the dense, BM25 and cross-encoder scores. If the graph is empty, the screen reports that no graph was sent. Failed verification blocks the result. Each document needs fresh authorization.
3. Ship receives credentials, database name and numbered graph structure. It may charge for usage. Source text, file name and review notes stay on the device. A new graph creates a persistent collection. Identical link structures reuse a collection after verification. Only 1–500 links can be saved. No changes are made to the separate rights ledger or the public case preview.
4. **Lock** clears the active key from this tab. Automatic locking occurs 15 minutes after the last use of the key. Reopen the local window and enter the passphrase to unlock. **Forget saved key** removes the saved file for this OS user. It cannot revoke API keys, erase Ship graphs or end other active tabs. Close other unlocked tabs too. If the passphrase is lost, remove the encrypted copy and enter the key again.

The local helper and workspace use one encrypted profile per OS user at `~/.config/dealtrace/personal/ship-v1.json`. The browser seals the key and database using Web Crypto AES-256-GCM, a fresh IV and salt, and PBKDF2-SHA256 with 600,000 iterations. The passphrase stays in the tab. Keep the machine and browser extensions trusted. The personal connection never falls back to an environment key or the separate Ship preview credential. The supplied account is used only for explicit Ship actions. See the [Web Crypto key derivation example](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/deriveKey).

- For maintainers, run `bash scripts/build-browser.sh` after V6 evaluation and web setup. It checks the portable reader against a Python implementation on four fixtures and builds both ZIPs. It installs the browser files under the existing app's `/browser/` route. Host only the contents of `results/dealtrace-browser.zip` to share this version. Keep its files together. Do not add analytics, third-party scripts or a shared API key.

## V6 NDA review

Open [NDA review](http://127.0.0.1:8731/?view=nda) and choose **Try a fictional NDA**. Under **Retention after return**, inspect the destruction obligation alongside the archival exception. Open an excerpt to see it in context, record a decision or escalate with a note, then export the review schedule. To resume, screen the same file and choose **Restore reviews** with the Evidence JSON download.

For a new installation, run `make v6-validation` to prepare the models and example, then `make serve`. The worker runs locally. HydraDB can retain imported text on disk. Use public or fictional agreements. The model's suggestions and inferred links require human review.

V6 changes how DealTrace reads the three passages chosen by V5. On 884 claims across 52 held-out development contracts, the new reader scored **86.43% accuracy** on graph evidence, up from **83.71%** with V5's supervised reader. Macro F1 rose 2.71 percentage points, below the preset three-point goal. With the same new reader, ordinary hybrid scored 71.83% and trained hybrid 85.97%. The strong hybrid result limits what we can attribute to graph links. Adding FLAN did not improve validation accuracy, so the NDA screen runs the evidence reader alone.

On the 2,091-claim follow-up, V6 got 66 more decisions right than the V5 supervised reader using identical evidence. The graph supplied complete evidence for 38 more claims than trained hybrid, with a net difference of one correct decision. Open the highlighted source and follow its suggested links to check the underlying wording. Linked passages outside the model's three excerpts are labeled separately.

Run `make eval VERSION=v6` to reproduce training, validation and a secondary replay of the previously evaluated official ContractNLI split. With completed checkpoints, `make v6-replay` rebuilds both comparisons from saved decisions. Rebuild the web client with `make web` to refresh the Benchmark tab. The public benchmark supplies passage boundaries, while uploaded documents are segmented locally.

[Setup and protocol](V6.md) · [Detailed results](results/v6-report.md) · [Interactive comparison](results/v6-scorecard.html)

## V5 rights review

Open [My room](http://127.0.0.1:8731/?view=desk) to review multiple licensing rights, or [try the fictional Atlas assignment](http://127.0.0.1:8731/?view=desk&room=practice). Preview which sign-offs would change, confirm the passage, then follow the recorded holder and consent evidence back to the source. The downloadable handoff includes a printable review, original files and a locally verifiable audit history. See the [workflow, privacy limits, verification and tests](V5.md).

### V5 benchmark

Run `make eval VERSION=v5` for both studies. The [benchmark guide](V5-BENCHMARK.md) describes the public split, training, matched controls, limitations and reproducibility bundles. With saved results, `make v5-replay` checks the decisions and rebuilds the [report](results/v5-report.md) and [interactive comparison](results/v5-scorecard.html) without running inference. Run `make web` after evaluation to include the verified V5 snapshot in the **Benchmark** tab. The app bundles aggregate data only, and does not require the public dataset to display it.

- **Approval review** uses the production dependency walk and 192 fictional changes. With at most four checks per change it recovered the full set in 192 cases, versus 141 for right- and date-filtered hybrid. Filtered hybrid caught up at six. SQL matched the graph using the same explicit dependencies.
- **Public clause evidence** uses the official [ContractNLI](https://stanfordnlp.github.io/contract-nli/) test split. The graph retrieved all supporting spans for 876 of 1,188 annotated claims. Trained proximity did so for 840. All 36 net additional complete sets came from the multi-span subset. The gain over shuffled links was 2.86 percentage points, below the preset three-point margin.
- **Answer accuracy** was 41.61% for V5 and 42.13% for hybrid. The same FLAN-T5-small configuration never chose “unknown” across any method, missing all 903 absent claims. V5 made no demonstrated gain in answer accuracy. The separate supervised classifier is a diagnostic.

## Run

Use Linux with Docker, uv, Python 3.12, Node 22.12+ and npm. The first run downloads the pinned database image, SelfGraph, packages and the CUAD archive. The evaluation also downloads two checksum-verified quantized MiniLM models. Neither the app nor the evaluation needs a cloud key.

```sh
make serve
```

Open [DealTrace](http://127.0.0.1:8731). The API and compiled React client share the same origin. Local HydraDB uses loopback ports 17687 and 19090. The graph data and random local token persist under the ignored `.cache/` directory. Stop the web process with Ctrl+C and run `make stop` when no benchmark is using the database. This is a single-user demo with no authentication. Keep it on loopback and use public documents only.

### Local memory limits

Use Make on Linux with a systemd user manager, cgroup v2 memory controls and `flock`. Close the demo and run `make stop` before evaluation or integration tests. If you manually started the dedicated node, run `make v2-stop` after its clients exit. The launchers refuse to take over a running database. They preserve both stores, run directories and checkpoints.

Evaluation, verification, tests and Qwen share one workspace lock. Integration tests start the nodes one at a time. Each job stops the database it started before generation and on ordinary exit, including failure. If a process is forcibly killed, check for an idle node before retrying. Direct Python modules, frozen snapshots and low-level DB scripts bypass some protections. Use the current Make targets.

The benchmark scope has a 2 GiB soft threshold, a 3 GiB hard limit and 256 MiB of swap. The app has a 1,280 MiB limit and 128 MiB of swap. Docker limits the demo and benchmark nodes to 4 and 6 GiB respectively, each with 512 MiB of swap. Startup checks require 4 GiB of available RAM for evaluation or generation and 6 or 8 GiB for starting the respective nodes. The checks cannot reserve that memory against unrelated programs.

The current Make launcher sets `LLAMA_ARG_CACHE_RAM=0` for generation. The [pinned llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/b13171/tools/server/README.md) otherwise allows up to 8 GiB for its cross-request prompt cache. This setting takes effect on server startup. V4 still shares identical prompts within one question and keeps the same reader, decoding settings and 240-second HTTP timeout.

If the V4 reader times out during inference, the launcher saves the failed attempt's traceback and server log under `.cache/v4/generation.*`. It rechecks available memory and restarts generation under the same lock and limits, skipping completed question files. A partially completed question runs again. The launcher allows at most two retries and stops earlier if a retry times out without saving another question. Other failures propagate immediately. The Benchmark tab shows progress. Use `bash scripts/v4-local.sh` to resume after the job exits if necessary. Archived launchers retain their original behavior.

### Run a diligence review

The six deal-room tools work together in a single browser. The starting point is the CytoDyn license and the transfer notes already indexed by SelfGraph in HydraDB. For a clean demo, open a fresh private window. The two example transfers are fictional. Keep them out of a real review.

1. Mark §2.1 and §1.27 reviewed in the [review queue](http://127.0.0.1:8731/?view=reviews). Only §2.1 tracks the licensee by default among these two.
2. In the [evidence inbox](http://127.0.0.1:8731/?view=inbox), select **Example A**, then **Extract transfer**. Check the parties, dates, scope and exact excerpt. Confirm to add the transfer. The app advances the two dates if needed. The path now ends at the fictional Juniper Life LLC and the licensee finding needs rechecking.
3. Add **Example B** the same way. [Conflicts](http://127.0.0.1:8731/?view=conflicts) shows the two competing assignees side by side. The connected path stops before the disputed transfer. Inspect the dated quotes. Withdraw B in the inbox with a reason to restore the first path. Withdraw A to return to the original evidence. Both records retain their history.
4. In the [evidence map](http://127.0.0.1:8731/?view=map), inspect the transfer edges and switch to **Clause paths**. Select §1.27 to trace §14.6 through §2.6 to the missing definition. The map uses the case's stored paths. Select a node to read its evidence.
5. In [Ask DealTrace](http://127.0.0.1:8731/?view=ask), try “Who held the license on December 31, 2021 with evidence through 2021-12-31?” Repeat with a cutoff of 2022-01-07. The supported question types use local parsing and graph lookups. Use complete ISO or English month-day-year dates. The first date normally sets the effective date and the second sets the cutoff. Check the dates on every answer. This is a focused question interface for this case, with no generative model or external service. It may misunderstand wording or party aliases.
6. In [Acquisition review](http://127.0.0.1:8731/?view=acquisition), choose a hypothetical transaction under the original Vyera agreement. Check the exclusions and buyer assumptions. Model a closing and a divestiture agreement, then inspect the two 90-day windows. Six calendar months and 180 days can produce different dates. The tool uses UTC calendar arithmetic, excludes the start date, clamps month ends, and makes no business-day or notice-service adjustments. Scenario assumptions last until reload and never update the evidence ledger.
7. [Closing readiness](http://127.0.0.1:8731/?view=closing) combines missing evidence, open findings, internal due dates, rechecks and the separate hypothetical schedule. Overdue status uses the local day. Select a row to work the issue. Export the closing CSV for handoff. The dashboard does not grant clearance.

#### Scope and storage

- Add one transfer per public UTF-8 text document up to 250 KB. The inbox models one named US commercialization right. It suggests fields from sentences such as “Regnum Corp. assigns the license to Juniper Life LLC effective January 10, 2022.” Check the exact words and dates yourself, especially negations, redactions and conditions. Use the full party name consistently. Exact excerpt offsets in the browser use UTF-16 positions. Source IDs are SHA-256 over the decoded text.
- A confirmed transfer enters the dated view only once both dates permit it. Competing recipients or inconsistent effective dates on the connected path stop the ownership conclusion. Unconnected, partial and different-scope claims remain visible for review. The rules are conservative about return transfers and do not adjudicate validity. The 8-K entry date and contractual effective date stay separate.
- The browser holds confirmed texts, withdrawals and review history in local storage. Local file links require the same browser profile and origin. Use only public data. Withdrawal excludes a document from active projections at all cutoffs and preserves the audit record. It does not erase the text. Duplicate source text cannot be added twice. The browser storage quota may be lower than the 100-record limit.
- The app can extend the cached case graph while the demo database is paused. After the benchmark, start the updated app with `make serve` to enable **Local graph snapshot** in the inbox. This optional operation sends the active public texts to the loopback API, inserts them with the original transfer notes through a SelfGraph extractor and reads back incoming links to verify the source, parties, scope, dates and excerpt offsets. Each distinct snapshot has its own content-addressed HydraDB namespace. A later withdrawal leaves earlier snapshots intact. The active inbox remains browser-local.
- Use `node --test web/tests/*.mjs` for browser-independent logic, `.venv/bin/python -m pytest -q tests/test_inbox.py` for isolated SelfGraph tests with SQLite, and `.venv/bin/python scripts/check_room.py` against the running app for an isolated browser test. The browser test exercises the six tools without submitting a graph write.

### Walk through the case

1. Select **Use same date** on the rights timeline. With the evidence cutoff at December 31, 2021, the only visible grant is to Vyera. Mark the snapshot reviewed.
2. Select **Reset dates**. The later evidence names SevenScore and Regnum. The effective date stays fixed. An incoming-edge walk identifies prior licensees, and the client flags a changed review. Reviews are local to this browser. Export the current schedule as CSV.
3. Open **Acquisition review**. Start at §14.6 and follow §2.6 to §1.27. The public text omits part of the definition. The checkbox explores a hypothetical transaction under the original license. It does not determine legal applicability.
4. In **Clause explorer**, search the license or upload a public UTF-8 text file with numbered sections and a starting section. Uploads are persisted in a separate content-addressed namespace on the local node. They do not alter the case timeline. The API returns the text, offsets and paths up to two hops away.
5. In **Benchmark**, view processed questions, scores and the first completed evidence-coverage differences in dataset order. V1 compares graph with dense retrieval. V2 and V3 compare graph with section and proximity controls.

### Review queue

1. Under **Rights timeline**, select **Use same date**. Open **Review queue**, choose §2.1, add a reviewer, an internal follow-up date and a note, select **Reviewed** and save. Save a separate decision on §1.27.
2. Return to the timeline and **Reset dates**. The later assignment and filing reopen the licensee finding. The clause-only decision stays reviewed. Open **Recheck** to compare the prior party with the current one and inspect the newly visible records. Changing dates without changing the relevant evidence leaves decisions intact.
3. Track an additional license clause from **Clause explorer**. Choose whether licensee changes affect that finding. The queue also watches the section text and references supplied by the case graph. Export CSV includes the last saved decision, reviewer, due date, note, prior holder and changed records.

This queue uses the curated CytoDyn case. It does not ingest new assignments or create a shared team account. Review history, including the supporting text for each decision, stays in browser local storage. Drafts are held in memory for the current dates and disappear on reload. A review records an analyst's assessment of the available evidence. It does not resolve a redaction or a missing assignment. The original timeline review remains separate.

Run `node --test web/tests/review.test.mjs` for the decision logic and `.venv/bin/python scripts/check_reviews.py` against the local app for the browser workflow. The browser check uses an isolated context and never uploads documents.

### Compare evidence and prepare a diligence memo

Open [Evidence changes](http://127.0.0.1:8731/?view=evidence) to compare the case graph at two evidence cutoffs while holding the rights date fixed. The default comparison shows the effect of adding the later assignment exhibit and 8-K. Inspect each record, check the requests for missing documents and open a finding at the later cutoff. The impact count covers findings that track the licensee. The recheck count compares saved decisions to the later evidence. A dependent finding can already be up to date.

In **Source stress test**, exclude the assignment agreement. The 8-K remains available as a report. The connected path ends at Vyera, which leaves the historical holder unresolved. Restore the documents and withhold the recital alone to see why the signed 2020 transfer matters. Removing only the filing leaves the recorded transfer path intact. The browser walks the ordered edges returned for the later cutoff. It cannot discover alternate transfers outside this curated path. **Download source test** exports a separate hypothetical record. The original schedule and saved decisions remain unchanged.

Use **Download memo** for plain text or **Print or save PDF** for the formatted version. Both include sources, reviewer names and internal due dates. Saved review notes require opting in. **Open dated link** creates a local link with the three dates. Anyone opening it sees the decisions stored in their own browser.

### Compare drafts and trace clause dependencies

- In [Compare drafts](http://127.0.0.1:8731/?view=drafts), select **Load example** and **Compare documents**, or open two public UTF-8 text files. Try changing a definition. Inspect the unchanged provisions that use it, add follow-ups to individual clauses and export the impact CSV. The synthetic example is separate from the CytoDyn case.
- In **Test a license edit**, select §1.27, choose **Model removal**, then **Trace impact**. The existing SelfGraph paths from HydraDB connect §14.6 to §2.6 and §1.27. This scenario previews which clauses to revisit. It cannot discover new links or alter the original exhibit. Opening the review queue takes you back to the original evidence.
- Two-document comparison runs in the browser. It supports numbered headings on separate lines, explicit section references and exact uses of quoted definitions. It matches by section number, ignores whitespace changes and treats renumbering as removal and addition. It can miss implicit references, unusual headings, defined-term variants and links beyond four steps. Each version is traversed separately. The report retains one shortest path per dependent clause per edit. Check the quoted wording and the version on each path.
- Draft text and follow-ups stay in tab memory. Changing the text creates a new pair of document hashes. Restore identical text to recover its follow-ups before reloading or clearing. Export first to retain the review. CSV files include affected text and draft notes. Hashes identify the decoded UTF-8 text and offsets are zero-based UTF-16 positions within the section. The case simulator hashes the original license and the proposed section separately.

With the built app running, run `node --test web/tests/*.mjs` on Node 24+ and `.venv/bin/python scripts/check_product.py` for comparison, print, evidence paths and CSV checks. On Node 22.12 add `--experimental-strip-types` before `--test`. The browser tests use a fresh context and require no new graph writes.

### What the graph does

SelfGraph's `insert.text` invokes our deterministic extractor for numbered headings, explicit section references, quoted defined terms and continuation links. SelfGraph writes passages and provenance to [HydraDB](https://github.com/hydra-db/hydradb) over Bolt. Traversals use current, namespace-scoped relationships. The query code depends on the pinned [SelfGraph](https://github.com/hydra-db/selfgraph) storage schema, including its internal surrogate key function. Rerun the integration tests before upgrading it.

The [license](https://www.sec.gov/Archives/edgar/data/1175680/000119312520004683/d855842dex105.htm) comes from the CUAD training set. Offsets refer to CUAD plain text. The ownership events use manually transcribed notes from that license, the [assignment, third recital and §A](https://www.sec.gov/Archives/edgar/data/1716324/000147793222000165/rgmp_ex101.htm), and [Regnum's 8-K, Item 1.01](https://www.sec.gov/Archives/edgar/data/1716324/000147793222000165/rgmp_8k.htm). A second SelfGraph extractor turns these notes into event edges. January 7, 2022 is an assumed evidence-room arrival date based on the signed report. January 3 is the reported entry date and December 23 is the contractual effective date. The October 2020 instrument itself is absent. This is a limited evidence set, not a current title opinion.

## V4 · Time-sensitive evidence

**Completed run.** On 989 questions, graph scored 19.31% exact match and 22.85% token F1. Its exact-match gain over hybrid was 3.24 points (paired 95% interval +0.98 to +5.48). Date-aware hybrid led at 21.44%. The shuffled control trailed graph by five exact answers and led the exploratory string check by two. Neither graph–shuffled difference cleared its paired uncertainty interval. See the [full scores](results/v4-report.md) and [reader analysis, training controls and product priorities](results/v4-diagnosis.md) in the completed workspace. The prespecified all-control threshold was missed.

The question for V4 is whether a timeline helps a diligence analyst find the role or relationship that held on a particular date. We use the [TimeQA authors' Human Hard split](https://github.com/wenhuchen/Time-Sensitive-QA/tree/38b05989070c1168b2bef3d5a2656afeeba763dc/dataset) and their [scoring functions](https://github.com/wenhuchen/Time-Sensitive-QA/blob/38b05989070c1168b2bef3d5a2656afeeba763dc/utils.py). This is a separate experiment on Wikipedia articles. It does not measure legal advice, ownership-chain reasoning across documents or performance on merger agreements. See the [TimeQA paper](https://arxiv.org/abs/2108.06314) for how the examples were collected.

| Command | Purpose |
|---|---|
| `make v4-dev` | Fit passage rankers, run held-out retrieval through SelfGraph and HydraDB, then freeze the configuration and model |
| `make eval VERSION=v4` | Run or resume the entire V4 experiment including Qwen on the official split |
| `make v4-report` | Recompute official answer scores, the literal text check and paired intervals from completed local traces |
| `make v4-audit` | Verify pins, checkpoints, official scores, article intervals and latency. Write paired prompt and reader diagnostics to `results/v4-audit.json` |
| `make v4-ablate` | Use cached training encodings only. Run the eight date permutations, feature ablations and edge controls in sequence under the same memory limits |

Use the memory controls above. The initial run needs the public pinned data, model and server downloads. The optional local launcher `bash scripts/v4-local.sh` waits for training feature preparation and pauses an idle demo database for the benchmark. The existing case remains readable while new uploads are paused. On ordinary exit the launcher restarts the demo database. The dedicated benchmark node is released before test embedding and again before generation. Use the same command after an interruption. Check `.cache/v4/stage`, `.cache/v4/job.log`, and the Benchmark tab for progress.

V4 has a dedicated database under `.cache/v4/store` to keep older runs out of HydraDB’s label index. It shares the pinned image and loopback ports with V2/V3, so only one can run at a time. Use `make v4-stop` for an idle V4 node after an interruption.

### Frozen protocol

- Split 318 training article texts by sorted SHA-256, reserving every fifth article for validation. A normalized text intersection found two training articles repeated in the official release. Their seven questions are excluded from fitting. Text-only encoding may cache their features. The 252 remaining fitting articles supply supervision, 64 are held out, and all 989 official questions across 257 articles are scored once. The model sees no question IDs, target strings or offsets at inference. A safety check refuses any normalized text overlap at evaluation.
- The authors supply an article for each question. Every retrieval method considers all of its passages and may return three original excerpts up to 320 characters each. No shared shortlist or fixed first passage constrains selection. Dense uses MiniLM. Hybrid adds BM25, reciprocal-rank fusion and a MiniLM cross-encoder over every passage. The date control adds normalized dates and explicit ranges. The nearby control adds features from two passages on either side. Every learned arm uses the same gradient boosting settings and training rows.
- SelfGraph extracts dated events, neighboring dated passages, list headings and repeated names from article text alone. HydraDB stores the validation and test graphs in separate namespaces. At indexing time we read the current relationships back, validate all endpoints and types, and project them with source offsets. Training uses the same deterministic extraction locally. Candidate scoring follows those links to find relevant dates, including possible bounds on undated events. Inferred bounds and month-level approximations are retrieval hints. They cannot establish that a relationship was valid. The shuffled control permutes time labels on graph nodes within each article while retaining direct local dates and link topology. Paths are context available to the ranker, not a causal attribution.
- The reader is pinned Qwen2.5 0.5B Instruct Q4_K_M with one prompt, greedy decoding and a 32-token output cap. Identical prompts per question are evaluated once and charged their full measured latency in every applicable arm. The question-only control measures model prior knowledge. UNKNOWN maps to abstention. Official exact match and token F1 include unanswerable questions. Validation coverage requires an entire annotated span at its original offsets. The official test release contains targets but omits the training split’s offsets. After all retrieval checkpoints were written, a separately pinned scoring adapter added a diagnostic for whether any nonempty, case-sensitive answer string appears in a selected excerpt. This can count the wrong event when an answer repeats. It cannot be compared directly to validation coverage. Official answer scoring and model inputs are unchanged. See `results/v4-test/scoring-adapter.json` for the reproduction archive.
- Report all arms even if validation shows a small or negative margin. The primary outcome is graph minus hybrid exact match. The stronger claim requires at least three percentage points of exact-match improvement over every retrieval comparator and positive lower bounds for each paired 95% article-bootstrap interval. These are individual intervals. This experiment cannot show universal superiority over untested systems. Costs exclude CPU equipment and electricity. Latency excludes training, indexing and model startup.
- `results/v4-dev` and `results/v4-test` keep manifests, timing, atomic retrieval checkpoints and separate score summaries. `results/v4-test/answers` keeps the generation checkpoints. `results/v4-report.md` is written when scoring finishes. The launcher archives public code under `results/sources`. For a cold rerun, unpack the archive in a separate clean directory with uv and Docker and run `make eval VERSION=v4`. Repeated commands in a completed workspace reuse the frozen results.

## V2 result and V3 follow-up

On the 4,182-question CUAD test split, V2 graph covered every annotated span for 84.00% of positive questions. Hybrid reached 82.80%. The paired gain was 1.21 percentage points, with a 95% interval of +0.26 to +2.24 points. The gain over proximity was 0.24 points, with an interval of −0.30 to +0.82 points. The shuffled control also finished inside the uncertainty around the graph score. Span AUPR declined from 47.45% for hybrid to 47.07% for graph. These results do not establish a gain from typed connections alone. All five systems matched the pinned CUAD scoring functions. Use `make v2-report` for the complete tables under `results/v2-report.md`, including the separate Qwen sample when available.

V3 asks whether a clause helps complete the evidence already selected. This is a follow-up experiment after the V2 official aggregates were known. The first 20 contracts of the 80-contract V2 development split serve as the V3 pilot. The other 60 training contracts are reserved for V3 validation. The earlier V2 report included those 60 in its aggregate. Neither set trains the reader, selector or presence thresholds.

### V3 outcome

On the 60 held-out training contracts, graph covered 83.42% of positive questions, proximity 83.17% and hybrid 80.55%. On the 4,182-question official follow-up, all six systems matched the pinned scorer. Graph covered 84.00% versus 82.80% for hybrid. The gain was 1.21 percentage points (37 wins, 22 losses, contract-bootstrap 95% interval −0.23 to +2.62). Proximity reached 84.24% and led on multi-span coverage too. Graph span AUPR was 47.46% versus 47.45% for hybrid. Neither version met the gain criteria. The same-prompt Qwen sample was separate and all four retrievers had 24 correct presence decisions out of 82. These data support using links to audit evidence. They do not establish a decisive retrieval advantage over proximity.

Run `make v3-report` to regenerate `results/v3-report.md`. All test predictions and summaries finished before a launcher change interrupted the transition to verification. The resumed verifier used the original archived source and completed predictions. No inference was repeated. CPU load varied during the runs, so interpret timing differences cautiously.

### What is held fixed

- Hybrid and all four joint selectors see the same 24 or fewer passages. The shortlist protects the V2 metadata prefix, five vector hits and nine top rank-fusion hits. Reader scores fill the first 18 positions. The remaining places prioritize nearby clauses around the three strongest reader and fusion candidates. All systems return at most five passages totaling at most 4,000 characters.
- Hybrid selects its top five independently. Each joint selector keeps the strongest hybrid passage and fills one slot at a time. All learned arms use identical V2 hybrid passage confidence, threshold and verbatim decoder. They necessarily agree on presence. The meaningful comparisons are complete coverage, multi-span coverage and span AUPR. Dense selection still uses its own calibrated cutoff.
- The text bundle selector measures lexical and embedding similarity to the current set. Proximity adds section and position. Graph adds direct typed relations, bounded shared dates and events, and two-hop paths through cited clauses and defined terms. A common citation target can have up to 12 users. The shuffled control permutes linked destinations inside each shortlist, keeping per-source counts by type and excluding self-links. Only real links can appear as evidence. The displayed path is one connection to an earlier passage, not a causal explanation.
- Within each reader's held-out 40 training contracts, two groups of 20 alternate between fitting a hybrid ranker and producing training prefixes. The conditional models learn from prefixes with at least one remaining positive candidate. At inference they use their own previous choices. Errors can propagate. No gold answers enter inference.
- The V3 gain criteria require at least three percentage points over hybrid, text bundle and proximity, and five over dense. Lower paired 95% bounds must be positive against all controls including shuffled. AUPR and multi-span coverage must hold up against proximity. The official follow-up runs once after verification regardless of the validation margin. Validation and official test results are reported separately.

### Reproduce V3

| Command | Purpose |
|---|---|
| `make v3-pilot` | Training-only diagnostics on the 20 pilot contracts |
| `make v3-smoke` | Process two pilot contracts through the complete six-arm workflow |
| `make v3-ui-test` | Check the results view against smoke data while the app is running |
| `make v3-run` | Archive the evaluation code, validate, verify, freeze and run the official follow-up with score verification |
| `make eval VERSION=v3` | Evaluate validation and test without the additional upstream verification step |
| `make v3-verify` | Verify all six test arms against the pinned scorer |
| `make v3-replay` | Recompute the test metrics from finished traces |
| `make v3-report` | Generate the paired comparison in `results/v3-report.md` |

The V3 runner reuses the isolated benchmark node and V2 training caches. It writes new test data to a fresh namespace and keeps runs in `results/v3-dev` and `results/v3-test`. The stage is in `.cache/v3-stage`. A matching completed test is reused and the runner refuses to overwrite an existing V3 test with different sources. The source archive named in the manifest contains the evaluation code and dependency pins. Fresh replication uses that archive in a clean directory. Launch only one evaluation per benchmark node. Compare query times within the same run, since other CPU work, including separate language model inference, can affect timing.

## DealTrace V2

The target buyer is a life sciences transaction team reviewing licenses before an acquisition. The product to pilot is a source-linked diligence schedule that shows which conclusions need another review when an assignment turns up. The first commercial experiment would be a fixed fee per data room. Measure minutes per reviewed license, missed obligations found by counsel, and time spent rechecking work after a new exhibit. No paid pilot or measured savings are claimed.

### Run V2

```sh
make v2-overnight
```

This is the complete local pipeline on Linux x86-64. It prepares the pinned environment, captures an evaluation source archive, validates on 80 held-out training contracts, checks the upstream CUAD scoring functions, freezes the fitted model, runs all 4,182 official questions, checks the scores again, and runs a separate 82-question Qwen comparison. Plan for several hours of CPU time. Use the Benchmark tab in the local app for progress. The stage is also recorded in `.cache/v2-stage`. For a fresh reproduction use a clean directory and the archive named in the run manifest under `results/sources/`. It contains benchmark code and dependency pins. The user interface, local caches, credentials, predictions and dataset are excluded.

| Command | Purpose |
|---|---|
| `make v2-smoke` | Exercise the pipeline on two validation contracts with a reduced fitting set |
| `make v2-dev` | Prepare the full training folds and calibration set, then evaluate and freeze |
| `make eval VERSION=v2` | Run validation and the official split with the same frozen model |
| `make v2-verify` | Export n-best predictions and compare official AUPR and P@80 for each arm |
| `make v2-replay` | Recompute aggregate metrics and paired intervals from complete test traces |
| `make v2-llm` | Run two questions per category through the same local Qwen model |
| `make v2-llm-full` | Run Qwen on all 4,182 questions across four retrieval systems, potentially several CPU days |
| `make v2-stop` | Stop the separate benchmark node after all jobs finish |

V2 uses the same pinned HydraDB image on loopback ports 17688 and 19091 with a separate store and a 180-second query limit for large write batches. The running app and V1 share ports 17687 and 19090. Each benchmark question uses its own contract as the search scope. No cloud credentials are required. Interrupted jobs resume at complete JSON lines under matching file, environment and model hashes. A completed V2 run with matching inputs is reused. Fresh timings require a fresh results directory. Keep the original traces for audit.

### How to read the result

The graph test asks whether a typed connection helps rank the correct clause when both retrieval systems see the same candidates. The 408 raw training documents yield 407 distinct normalized texts. The original ten pilot documents stay in the base training group. Two cross-fitted readers each learn on 215 base contracts plus the other 40 ranker contracts. Each makes predictions only for its held-out half of the 80 ranker contracts. A final reader fits the base and all 80 ranker contracts. Another 32 contracts set presence cutoffs by balanced accuracy, with category cutoffs shrunk toward the pooled cutoff. The 80 validation contracts stay out of fitting and calibration. Two of these contracts also serve as engineering smoke fixtures. The official test runs only with matching frozen reader, ranker and calibration hashes. The program checks for normalized-text overlap with training.

| Retriever | What it can use |
|---|---|
| Dense | MiniLM top five for selection. The hybrid scorer assigns confidence, so only coverage isolates pure vector selection. Timing includes shared feature construction. |
| Hybrid | MiniLM, BM25, passage and sentence scores, heading words, local text patterns and position |
| Neighbors | Hybrid plus adjacent passage scores within two positions, section head score, length and position |
| Shuffled | Neighbors plus relational features with a deterministic within-document permutation of linked passage scores. Degree, feature count and relation types are preserved. |
| Graph | Neighbors plus real references, definition uses, exceptions, shared event and shared date signals read from HydraDB |

Each learned reranker uses the same up-to-24 passage shortlist, regularization and fitting rows. All systems return up to five passages, each at most 800 characters. Actual lengths can differ and are recorded. The graph reranks the shared pool. A high-scoring linked clause outside the pool may influence a candidate, but cannot enter the answer itself. A displayed graph path identifies the strongest linked signal. It is not a causal attribution. SelfGraph creates the typed edges from text alone. A round-trip check compares the stored current relations with the extraction and attaches source offsets. The explorer also exposes extracted obligations, rights, conditions, dates, deadlines, limits and aliases. These are text mentions that require review.

The primary comparison is graph minus neighbors on complete evidence coverage among positive questions. The predefined bar is a gain of at least three percentage points, with positive lower bounds on both 95% paired intervals against neighbors and shuffled links, and no drop in multi-span coverage or AUPR against neighbors. The intervals resample whole contracts 2,000 times. Read the hybrid and dense comparisons separately. A graph win over dense retrieval alone cannot show that the links helped. AUPR uses verbatim spans, while coverage measures the full selected contexts. For Parties, the decoder keeps each entire selected passage and the official scorer accepts containment. Interpret absolute AUPR accordingly.

`results/v2-{dev,test}/` contains the manifest, model parameters, traces, category breakdown and summary. Validation may reuse training caches. Official document embedding and graph indexing use fresh inputs and a new namespace per run. The graph is projected into memory at indexing time. Query timings exclude indexing, which is recorded separately. Local inference has zero API spend. CPU time, machine costs and electricity are excluded from the dollar figure.

The all-question run is extractive. The generative run selects the two lowest seeded question-ID hashes in each category before looking at labels. Dense, hybrid, neighbors and graph receive the same prompt, temperature, output grammar and maximum context. Only the question and raw passages reach Qwen. A binary mask selects passages or abstains. The metrics include mean input and output tokens, generation time and total time. Sample results in `results/v2-test-llm-2/` are descriptive. The full rerun writes `results/v2-test-llm-all/`. Neither CUAD analysis evaluates the dated assignment chain.

## Reproduce V1

| Command | Work |
|---|---|
| `make test` | Unit and real HydraDB integration tests |
| `make ui-test` | Desktop and mobile checks against the running app, with Chrome or Playwright Chromium |
| `make smoke` | One development contract, all 41 categories |
| `make dev-eval` | First ten training contracts, excluded from fitting |
| `make eval VERSION=v1` | All 102 official CUAD test contracts, 4,182 questions |
| `make replay` | Recompute metrics from the recorded test traces, preserving measured timings |
| `make verify SPLIT=dev` | Export n-best predictions and compare AUPR and P@80 with the pinned upstream evaluator |
| `bash scripts/benchmark.sh` | Run the test set with up to two retries on interruption, followed by official score verification |

Evaluation takes hours on a laptop CPU. Restart the same command after interruption to resume matching work. An unfinished run with changed inputs will refuse to resume. A new invocation after completion archives the previous run. Each fresh run has its own namespace prefix. Results live under `results/{dev,smoke,test}/`. The manifest records data, code and dependency hashes. Traces include passage offsets, predicted spans, scores, paths, candidate counts, query times and gold labels for scoring. Summaries include per-category metrics and paired 95% bootstrap intervals sampled by contract. Run `make verify` for the test set.

All retrievers work inside one contract. The dense baseline uses [all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2). Hybrid uses BM25, reciprocal-rank fusion and a supervised reranker. Hybrid is the edge-off control. The other three arms augment the same first 16 candidates with nearby passages, graph paths excluding continuations, or all graph paths. They backfill with direct hits to reach the same 24 candidates where possible. Each arm returns up to five passages of at most 800 characters each. The answer stage applies the same [MS MARCO MiniLM cross-encoder](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2), TF-IDF classifier fitted on the other 398 training documents, and verbatim passage or metadata extraction. The fixed presence threshold is 0.5. This is an extractive model benchmark. A separate generative comparison can consume these exact retrieval traces.

Accuracy measures presence, and complete coverage requires every character of every annotated span for a positive question. AUPR and P@80 use CUAD's token overlap criteria. The official check uses the functions in [evaluate.py](https://github.com/TheAtticusProject/cuad/blob/67faa0e6023b04fcaae6cc09497ab00e5d63a2a2/evaluate.py) after SHA-256 verification. API costs are zero for local benchmark inference. Electricity and hardware are excluded. Model startup, shared index construction and graph ingestion are separate from query latency. The preliminary four-arm development run allowed unequal reranking pools and used bidirectional graph expansion. Its numbers are exploratory and will differ from the five-arm rerun.

### Same-LLM comparison

On Linux x86-64, run `make llm-smoke` to load the pinned [Qwen2.5 0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) model through [llama.cpp](https://github.com/ggml-org/llama.cpp). This downloads about 515 MB, starts a temporary local server on loopback port 18732 and scores one development question with dense and graph retrieval. It is a connectivity and format test only.

After the retrieval benchmark completes, `make llm-eval` performs a separate full dense-versus-graph run using the frozen test traces. This can take several days on a laptop CPU. Both arms receive the same question, prompt, decoding constraints and maximum of five original passages. The model selects passages or abstains with a binary mask. No gold text, classifier confidences or graph labels enter the prompt. The selected candidates retain their verbatim extraction spans. Binary decisions produce a coarse precision-recall curve. Report presence accuracy and token counts separately from the extractive benchmark. Stored latency adds measured generation to the recorded first-stage time, so it includes the first-stage reader. The trace includes separate generation timings and token usage. A repeated run resumes saved responses from a matching run and prompt. These results are stored in `results/test-llm/`.

### HydraDB Ship public case preview

Open [the Ship evidence map](http://127.0.0.1:8732/?view=map) with `make serve-ship`. The [local workspace](http://127.0.0.1:8731/) stays on its own port. Each port has separate browser storage. On the map, inspect SevenScore’s source, then follow **Clause paths** from §14.6 to §2.6. In **Ask DealTrace**, compare the licensee on December 31, 2021 with evidence through December 31 versus January 7, 2022.

The preview uses the [HydraDB v2 BYOG API](https://docs.hydradb.com/api-reference/v2/openapi.json). Set `HYDRADB_API_KEY` on the server or put the key in a private `~/.config/dealtrace/ship.key` file. The database defaults to `default-tenant` and can be selected with `HYDRADB_DATABASE`. Ship usage may be metered.

- `make ship-status` checks database readiness and collection access. `make ship-verify` checks the existing graph and prints a receipt. Neither command writes.
- `make serve-ship` sets `DEALTRACE_GRAPH=ship` and binds to loopback. At startup it issues three fixed read queries, verifies the graph and both two-hop traversals, and serves the verified snapshot from memory. A missing or inconsistent graph blocks startup. Restart to refresh. The app exposes no cloud query proxy and rejects write requests. Inbox changes and review notes stay in this browser.
- The public collection `dealtrace_ship_public_v1_1c679cb90ad0a489` contains 17 nodes and 18 links. The checks cover 11 two-hop paths rooted at §14.6 and Vyera, including their source metadata. SelfGraph runs the case extractors with a temporary in-memory SQLite store. Only selected public clause links, short supporting excerpts, source references and curated filing facts go to Ship. The full agreement is loaded locally from checksum-verified CUAD, downloaded on first use if needed. This preview requires no local graph server.
- The one-time, potentially billable write command for an authorized empty destination is `.venv/bin/python -m dealtrace.ship_graph seed --public-case-only` after `make setup`. It checks the pinned public revision and uses two batches. An existing collection gets verification only. If the first batch succeeded and the second failed, verification fails and the collection stays untouched. The older `make ship` command writes a separate §14.6 search example to `dealtrace_public_cuad_v1`. Neither command is part of preview startup or benchmarking.
- Run `.venv/bin/python -m pytest -q tests/test_ship_graph.py` for mock transport tests. With both apps running, `.venv/bin/python scripts/check_ship.py` compares four dated snapshots, the evidence map, source access, write protection and answers using localhost only.

### Data attribution

[CUAD v1](https://github.com/TheAtticusProject/cuad) by The Atticus Project, distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See Hendrycks et al., [CUAD, An Expert-Annotated NLP Dataset for Legal Contract Review](https://arxiv.org/abs/2103.06268). This project groups training questions by category, segments the original text and derives graph edges for analysis. No extra SEC documents enter the benchmark.
