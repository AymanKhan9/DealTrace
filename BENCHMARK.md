# DealTrace · ContractNLI test replay

Run `make eval` in the repository root to regenerate this file at `results/v6-submission.md`. No API keys are needed.

## [Stanford ContractNLI](https://stanfordnlp.github.io/contract-nli/) · official test split

2,091 decisions on 123 contracts. All 3 passages come from the same NDA.
The official test split was used in V5. V6 reuses those retrievals and runs the readers again.
Vector search uses Xenova/all-MiniLM-L6-v2 at `751bff37182d3f1213fa05d7196b954e230abad9`. All FLAN comparisons use Xenova/flan-t5-small at `311454e83bc784267fd7eef5940ee854144abbec`.

Dense ranks the official sentence and list-item spans by cosine similarity. The encoder truncates at 384 tokens. There is no sliding window or additional overlap.
Graph retrieval adds supervised text scores, BM25, a MiniLM cross-encoder, proximity and typed relationships. SelfGraph extracts the relationships. HydraDB stores and returns them for ranking.
The same top three passages per method are ordered by source position for its reader. FLAN retains the first 300 and last 84 tokens of oversized prompts.

## Matched comparisons

V6 + FLAN combines a supervised classifier with FLAN label scores. Raw FLAN uses the highest scoring label alone. The product uses the V6 evidence reader without FLAN.

| Reader | Retrieval | Correct | Accuracy | Mean ms | p95 ms | API USD per question |
|---|---|---:|---:|---:|---:|---:|
| V6 + FLAN | Dense | 1,389 | 66.43% | 133.7 | 218.5 | 0.00 |
| V6 + FLAN | Hybrid | 1,480 | 70.78% | 139.1 | 222.6 | 0.00 |
| V6 + FLAN | Hybrid + reranker | 1,522 | 72.79% | 247.5 | 366.5 | 0.00 |
| V6 + FLAN | Trained hybrid | 1,794 | 85.80% | 230.4 | 344.0 | 0.00 |
| V6 + FLAN | Proximity | 1,786 | 85.41% | 230.5 | 344.1 | 0.00 |
| V6 + FLAN | Shuffled | 1,784 | 85.32% | 230.7 | 344.8 | 0.00 |
| V6 + FLAN | Graph | 1,792 | 85.70% | 230.2 | 344.1 | 0.00 |
| Raw FLAN | Dense | 871 | 41.65% | 132.8 | 217.5 | 0.00 |
| Raw FLAN | Hybrid | 881 | 42.13% | 138.3 | 221.8 | 0.00 |
| Raw FLAN | Hybrid + reranker | 880 | 42.09% | 246.7 | 365.5 | 0.00 |
| Raw FLAN | Trained hybrid | 881 | 42.13% | 229.6 | 343.0 | 0.00 |
| Raw FLAN | Proximity | 877 | 41.94% | 229.7 | 343.1 | 0.00 |
| Raw FLAN | Shuffled | 874 | 41.80% | 229.9 | 344.0 | 0.00 |
| Raw FLAN | Graph | 870 | 41.61% | 229.4 | 343.1 | 0.00 |
| V6 evidence reader | Dense | 1,387 | 66.33% | 8.9 | 9.2 | 0.00 |
| V6 evidence reader | Hybrid | 1,477 | 70.64% | 9.5 | 9.9 | 0.00 |
| V6 evidence reader | Hybrid + reranker | 1,523 | 72.84% | 108.5 | 156.7 | 0.00 |
| V6 evidence reader | Trained hybrid | 1,791 | 85.65% | 108.6 | 156.8 | 0.00 |
| V6 evidence reader | Proximity | 1,787 | 85.46% | 108.6 | 156.8 | 0.00 |
| V6 evidence reader | Shuffled | 1,785 | 85.37% | 108.7 | 156.8 | 0.00 |
| V6 evidence reader | Graph | 1,792 | 85.70% | 108.6 | 156.8 | 0.00 |

V6 + FLAN graph minus dense is +19.27 percentage points (paired 95% interval +16.55 to +21.94, 501 wins, 98 losses).
Training contributes to the difference from dense search. Trained hybrid, proximity and shuffled links are the matched structure controls.
Mean times include retrieval and amortized inference. They exclude setup and indexing. Local compute is excluded from API charges.

## Complete evidence within 3 passages on 669 multi-passage claims
- Dense 2.69%
- Trained hybrid 51.12%
- Graph 56.65%

## Example · document 21, hypothesis 4 in sorted label order

> Receiving Party may independently develop information similar to Confidential Information.

Gold Entailment · zero-based supporting spans [24, 28]

- Dense [6, 13, 15] · V6 + FLAN = NotMentioned · Raw FLAN = Contradiction · V6 evidence reader = NotMentioned
- Graph [24, 28, 43] · V6 + FLAN = Entailment · Raw FLAN = Entailment · V6 evidence reader = Entailment
- Trained hybrid [24, 28, 43] · V6 + FLAN = Entailment · Raw FLAN = Entailment · V6 evidence reader = Entailment

Stored relationships within the graph selection

- 28 → EXCEPTION → 24

Source excerpts from the annotated support (character offsets)

- 24 [2753, 2818] · 2.2. Confidential Information does not include information which:
- 28 [3180, 3238] · d) which is independently developed by Receiving Party; or

Paths describe the selected evidence. This example cannot isolate the contribution of a single edge.
