# Markmanator

The Markmanator ranks competing constructions of a disputed patent claim term and reports how far the ranking can be trusted. It treats claim construction as Bayesian updating: ordinary meaning supplies the prior odds, the intrinsic record supplies Bayes factors, and a doctrinal weight λ sets how much each kind of evidence counts.

```
log O_post = log O_ord + Σ_k λ_k log B_k
```

Drafters move B; courts set λ. The pipeline stores every Bayes factor before applying any λ, so each doctrinal regime reweights the same evidence without re-querying models. Probabilities mean "predicted odds under stated doctrinal weights," conditional on the listed candidates. The tool is a research instrument, not a litigation oracle.

The full design is in [docs/plan.md](docs/plan.md). Gate reports are in [docs/phase0_gate.md](docs/phase0_gate.md), [docs/phase1_gate.md](docs/phase1_gate.md), [docs/phase2_gate.md](docs/phase2_gate.md), [docs/phase3_gate.md](docs/phase3_gate.md), and [docs/phase4_gate.md](docs/phase4_gate.md), and the registered falsification criteria are in [docs/preregistration.md](docs/preregistration.md).

## Quick start

```bash
uv sync
uv run markmanator demo           # run aggregation and diagnostics on a synthetic term
uv run markmanator config         # configuration hash and λ tables
uv run markmanator check-access   # probe CourtListener, USPTO, and credentials
uv run markmanator find-pilot     # find 20 pilot cases with free filings and patent text
uv run markmanator parse-pilot    # terms, proposals, and rulings for the pilot cases
uv run markmanator score-pilot    # priors and Bayes factors for the pilot's party proposals
uv run markmanator paraphrase-pilot  # restate the proposals and score them again (Phase 3)
uv run markmanator candidates-pilot  # generate, merge, and check candidate constructions (Phase 4)
uv run markmanator rounds-pilot --ruled-only --limit 1 --reuse data/pilot/candidates/responses --reuse data/pilot/scoring/responses  # score them in rounds (Phase 4)
uv run pytest
```

The demo's term shows the point of the sweep. Ordinary meaning favors the broad reading and the embodiments favor the narrow one, so plain Bayesian updating picks the narrow reading, Texas Digital picks the broad one, and Phillips leans narrow but is open: the ranking flips inside the admissible λ region.

## Commands

| Command | Reads | Writes |
| --- | --- | --- |
| `paraphrase-pilot [--paraphrases N] [--replicates N] [--dry-run] [--offline]` | `data/pilot/scoring/` plan and tables; grant XML | `data/pilot/stability/`: restatements and judges' votes, restated pairs, measurements (canonical, restated, and replicate runs), copies of the other tables, `run.json` |
| `backend-check [--patent P ...] [--verify] [--offline] [--raw-bodies DIR]` | Phase 2's plan, measurements and stored responses; Phase 3's replicate; grant XML | `data/pilot/backend_check/`: the configured backend's responses and measurements, each response's total beside Phase 2's and the replicate's, the verdict in `run.json`. `--verify` only checks that every prompt matches Phase 2's word for word |
| `candidates-pilot [--generators N] [--judges N] [--dry-run] [--offline]` | `data/pilot/` tables and extractions; grant XML | `data/pilot/candidates/`: candidates with clusters, judges' pair votes, coverage of each ruling, mismatch flags, the agents' spec-term reports, `run.json` |
| `rounds-pilot [--ruled-only] [--limit N] [--generators N] [--reuse DIR] [--offline]` | as above, plus Phase 2's channel votes | `data/pilot/rounds/`: scored candidates, measurements, priors, passages (aggregate-ready), per-round sets and posteriors, coverage, synonymy and branch posteriors for mismatched terms, `run.json` |
| `aggregate --data DIR [--regime R ...] [--check]` | candidates, priors, measurements, passages | `DIR/aggregate/`: posteriors, worst-case rivals and flip hyperplanes, win shares, `run.json`; `--check` recomputes and compares with the stored posteriors instead |
| `diagnose --data DIR [--regime R]` | the same, plus channel_votes | `DIR/diagnostics/`: dispersion, paraphrase stability, loops, channel agreement, SNR, `run.json` |
| `check-access` | configured sources and env credentials | nothing |
| `find-pilot [--raw DIR] [--out DIR] [--section pilot\|validation]` | CourtListener RECAP, USPTO ODP | `data/raw/` download cache; `OUT/`: cases, documents, patents, screen, `run.json`. `--section validation` (with `--config configs/validation.yaml`) screens Phase 5's corpus, test split first; exit code 75 means the daily budget ran out and a rerun resumes from the cache |
| `parse-pilot [--data DIR] [--elicit]` | pilot cases; statement and order filings | `DIR/extractions/` (prompts and JSON per case), terms, candidates, outcomes, `parse_run.json` |
| `score-pilot [--case C ...] [--limit N] [--dry-run] [--offline]` | pilot terms and candidates; grant XML | `data/pilot/scoring/`: every model response under `responses/`, plan, skipped terms, candidates, passages, priors, measurements, channel_votes, `run.json` |
| `demo [--out DIR]` | nothing | synthetic tables, then both reports |

`score-pilot` and `parse-pilot --elicit` read the Anthropic API key from `MARKMANATOR_ANTHROPIC_API_KEY`, falling back to `ANTHROPIC_API_KEY`; Claude Code cloud environments keep the latter for their own sign-in. A key that is not scoped to a workspace also needs the workspace ID in `MARKMANATOR_ANTHROPIC_WORKSPACE_ID`.

With `--config configs/max_plan.yaml`, the commands that ask Claude go through Claude Code's headless mode on a Claude plan's usage limits instead of the API. Claude Code signs in with the token that `claude setup-token` prints, read from `MARKMANATOR_CLAUDE_CODE_OAUTH_TOKEN`, and runs with a clean environment so no API key reaches it. `backend-check` tests whether this backend answers as the API did before anything else runs on it.

Every command accepts `--config overlay.yaml`, which overrides the packaged defaults; the resolved configuration's hash goes into each `run.json`. The packaged CourtListener limits are a free account's; `configs/courtlistener_tier2.yaml` raises them to the project's Tier 2 membership, so pass it to `find-pilot`, `parse-pilot`, and other commands that call CourtListener.

## Pipeline status

| Stage (plan) | Module | Status |
| --- | --- | --- |
| 1. Ingest | `ingest/` | Cached, rate-limited CourtListener and USPTO connectors; pilot case finder; agent extraction of terms, proposals, and rulings (Phase 1) |
| 2. Segment | `segment/`, `ingest/grant.py` | Grant XML into paragraphs (with headings) and claims; channel tagging by agent vote |
| 3. Generate candidates | `candidates/`, `validate/coverage.py` | Seeds, axis and neutral-judge generation, judge-vote merging, coverage of the court's construction; round-by-round scoring with the stopping rule (Phase 4) |
| 4. Detect mismatch | `mismatch/` | Parallel spec terms from the generating agents, the 5:1 flag on short noun terms, synonymy judgments and branch scoring (Phase 4) |
| 5. Score | `scoring/` | Elicitation backend (Claude, structured outputs, prompt caching) for priors and Bayes factors, through the API or Claude Code; pilot runner with a resumable response store (Phase 2); likelihood backend dropped |
| 6. Aggregate | `aggregate/` | Per-channel scores, regimes, normalization, λ sweep, exact determinacy |
| 7. Diagnose | `diagnostics/` | Dispersion, paraphrase stability against a same-prompt replicate, loop coherence, channel disagreement, SNR (Phase 3); bifurcation in Phase 4 |
| 8. Validate | — | Phase 5 |

## How aggregation works

Agents measure log B(a, b) for pairs of candidates, passage by passage. Replicates are averaged per passage, and passages are summed within each channel. A least-squares fit then turns the pairwise values into per-candidate scores s\_k(m), with log B(a, b) ≈ s\_k(a) − s\_k(b). Coherent measurements fit exactly; the residual measures how far the loops fail to close.

The posterior is a softmax of log prior + Σ\_k λ\_k s\_k(m). Because log posterior odds are linear in λ, the boundary where two candidates trade places is a hyperplane, and the worst case over a regime's admissible region is a linear program. A term is **doctrinally determined** when the default leader wins everywhere in the region. Otherwise the term is **open**, and the output gives the λ vector where the rival does best along with the flip hyperplane's coefficients.

## Configuration

`src/markmanator/config/default.yaml` holds the channels, the λ table for each regime, the ordinal constraints, and every threshold in the plan. Constraints use `>` to order two channels, `~` to tie them, and `=` to pin a channel to a number.

## Data hygiene

Court documents name private parties and witnesses. `data/` is git-ignored, and reports should cite case and term only.
