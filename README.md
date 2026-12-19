# ares-claim-verifier

**Evidence-grounded project selection and claim-verification agent with a hard `0%` unsupported-claim guardrail.**

`ares-claim-verifier` indexes real Git repositories (commit SHAs, tracked files, test suites, CI status, and line-cited metrics), ranks and selects the best project subset for a target job description under hard constraints, and runs a deterministic **verify-and-revise loop** that rejects any resume bullet not directly backed by live repository evidence.

> **Strict scope:** Zero auto-submission or mass-apply code lives in this repository. It is strictly a verifiable retrieval, constrained-ranking, and truthfulness-evaluation system.

## Architecture

```mermaid
flowchart LR
  A[Local Git Clones] --> B[Repo Artifact Indexer]
  B --> C[(repo-index.json)]
  D[Job Description + candidate-profile.json] --> E[Constrained JD-to-Repo Ranker]
  C --> E
  E --> F[Verify-and-Revise Loop]
  F -->|0% unsupported claims| G[Verified Project Selection]
  F -->|Unfixable / Private Leak| H[Human Review Gate]
```

## Verified Benchmark Results (Offline JD + Adversarial Suite)

Evaluated locally across 7 real repositories (6 public + 1 private safety-excluded) and 5 target job descriptions (Google, SpaceX, Amazon, CivicAI, ML Vision):

| Metric | Result | Target |
|---|---|---|
| Mean Precision@3 | **1.000** | >= 0.85 |
| Mean Recall@3 | **1.000** | >= 0.85 |
| Mean Reciprocal Rank (MRR) | **1.000** | >= 0.85 |
| Constraint Compliance (budgets, visibility, Personal/Student labels) | **1.000** | 1.000 |
| Unsupported-Claim Pass Rate | **0.0%** | **0.0%** |
| Adversarial Injection Catch Rate (fake metrics, missing files, ungrounded tech, excluded terms, stale SHA, private leak) | **100.0% (6/6)** | **100.0%** |
| Deterministic Reproducibility | **Pass** | Pass |

## 1-Command Quickstart (Zero External Dependencies)

Requires Python 3.11+ (standard library only).

```bash
# Run unit, integration, and adversarial tests
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Index a folder of local Git clones into deterministic JSON evidence
PYTHONPATH=src python3 -m ares_verifier index --clones-dir /path/to/clones --out repo-index.json

# Run the offline JD benchmark + adversarial eval suite
PYTHONPATH=src python3 -m ares_verifier eval --clones-dir /path/to/clones

# Select and verify projects for a specific JD
PYTHONPATH=src python3 -m ares_verifier select \
  --clones-dir /path/to/clones \
  --company Google \
  --title "Applied AI / LLM Safety & Evals Intern" \
  --role-level internship \
  --skills "Python,Gemma,LLM Evals,PII,PyTorch"
```

## Guardrails Enforced

1. **Visibility & Exclusion Gate:** Non-public repositories and profile-excluded repos/terms can never pass ranking or verification.
2. **File & Commit Pinning:** Every cited file must exist in the repository at the indexed `HEAD` commit SHA.
3. **Verbatim Metric Verification:** Every numeric metric or percentage in a bullet must appear verbatim in the cited repository evidence.
4. **Technology Grounding:** Every cited technology must be detected in the repository's indexed files or README.
5. **Bounded Verify-and-Revise (`max_iters=3`):** Re-grounds fixable drafts strictly to verified evidence; unfixable or private-leakage claims hard-stop at `REJECTED_FOR_HUMAN_REVIEW`.

## License

MIT
