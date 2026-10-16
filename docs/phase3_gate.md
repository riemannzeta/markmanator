# Phase 3 gate report

Date: 2026-10-16. Code: PR #6 (`markmanator paraphrase-pilot`, and the replicate control in `diagnose`).

**Gate:** paraphrase SD smaller than the gap between rival constructions on most terms. If this fails, stop and redesign the scoring prompts. This is pre-registered criterion A1, which the approach fails when SD ≥ gap on more than half of pilot terms.
**Status:** passed. On 123 of the 141 scored terms (87%), restating both proposals moved the total log Bayes factor by less than the gap between them. Failures cluster on terms whose gap is small to begin with.

## 1. What was measured

For each of the 141 terms that Phase 2 scored, an agent restated each party's proposal four ways. Restatements had to keep every limitation and add none, while changing sentence structure and replacing ordinary words with synonyms (`paraphrase@` prompt). Three judges then read each proposal's restatements against the original, in rotated orders, and a restatement was used only if all three found its scope identical (`equivalence@` prompt). Restating and judging ran at medium effort, since neither is a measurement.

| | Count |
| --- | --- |
| Restatements drafted | 1,128 (4 for each of 282 proposals) |
| Accepted by all three judges | 1,050 (93%) |
| Rejected by every judge | 38 |
| Used: the first two accepted per proposal | 564 |
| Restated pairs scored | 282 (2 per term, both sides restated in every pair) |

The judges caught real narrowing. One original read "code that, at runtime, monitors or intercepts actually or potentially malicious code operations without modifying the executable code"; a restatement that called the monitoring code itself "executable code" was rejected by all three.

The restatements change wording substantially. The median word overlap (Jaccard) between a used restatement and its original is 0.46, with an interquartile range of 0.29 to 0.60.

The five Phase 2 agents then scored each restated pair, with the same Bayes factor prompt (`bayes_factor@5487e78c`), the same passage order, and the same orientation as the canonical run, so only the wording of the two constructions differed. Each agent also repeated the canonical prompt word for word. That replicate differs from the canonical run only in sampling, so its spread is the floor any paraphrase run would show if wording had no effect.

## 2. The check

For each term, the total log B is the sum over passages of the agents' mean log B. The paraphrase SD is the standard deviation of that total across the canonical run and the two restated runs. The gap is the absolute total of the canonical run. Replicates stay out of the paraphrase SD.

| Measure, per term (141 terms) | 10th pct | Median | 90th pct |
| --- | --- | --- | --- |
| Gap between rivals, \|total log B\| | 0.46 | 2.04 | 5.16 |
| Paraphrase SD | 0.16 | 0.50 | 1.47 |
| Replicate SD (identical prompt) | 0.05 | 0.25 | 1.16 |
| Paraphrase SD ÷ gap | 0.06 | 0.24 | 1.24 |

**Result:** paraphrase SD < gap on 123 of 141 terms (87%). The registered threshold is more than 50%.

A stricter reading points the same way. On 72% of terms, neither restated run's total moved from the canonical total by as much as the gap. On 22 terms (16%), at least one restated run favored the other construction; their median gap is 0.74, against 2.04 overall.

## 3. Wording against sampling

Part of the paraphrase spread is sampling noise, which no prompt redesign removes. The mean squared shift from the canonical total is 1.68 for a restated run and 0.85 for an identical repeat. Sampling therefore accounts for about half of the paraphrase variance, and wording for the other half. The median absolute shift is 0.53 for a restatement and 0.36 for a repeat.

The gate does not subtract sampling noise; the paraphrase SD includes it. The test is therefore conservative: the wording effect alone is smaller than the SD that passed.

## 4. Where the gate fails

Failures track the gap, not the patent or the agent:

| Gap tercile | Terms failing |
| --- | --- |
| Lowest (gap below 1.43) | 34% |
| Middle | 4% |
| Highest | 0% |

A term whose rivals sit 0.4 apart in log odds fails if rewording moves the total by a fraction of a unit. The intrinsic record barely separates such proposals, so their rankings were close calls before any rewording.

The largest failure with a sizable gap shows the mechanism. In In re PersonalWeb Technologies (cand-5:18-md-02834), the term "name for a data file" had proposals "an identifier" and "an identifier used to locate and access a data file." The canonical run favored the longer construction by 2.2. Restated as "any identifier," the short construction gained 1.9; restated as "something that serves as an identifier," it lost 3.3. The replicate moved only 0.2. The judges accepted "any identifier" as the same scope, yet the agents read its "any" as an emphasis on breadth. Short proposals offer the least wording to anchor a reading, so a single word carries more weight.

Five of the 18 failing terms come from one case (cand-5:25-cv-00860), four from ded-1:21-cv-00461, and three each from the two MDLs. These cases contribute the most terms, so the concentration is roughly proportional.

## 5. Agent dispersion and signal-to-noise

The plan's other noise diagnostics ran on the Phase 2 measurements (`diagnose --data data/pilot/scoring`, each regime).

- **Dispersion across agents.** The median SD of an agent's total log B is 1.02 (interquartile range 0.68 to 1.60). The plan's flag (SD above 1.0, or above half of \|mean\|) fires on 101 of 141 pairs. The flag is strict for totals: summing dozens of small per-passage disagreements inflates the SD even where agents agree on direction. All five agents agree on which proposal the evidence favors on 65% of terms, and at least four of five on 87%.
- **Signal-to-noise.** The ratio of \|mean margin\| to its standard error across agents falls below 2 on 38 terms under plain Bayesian weights, 37 under Phillips, and 30 under Texas Digital. Median ratios are 4.1, 4.1, and 5.8.
- **Paraphrase and agent noise overlap partly.** Of the 18 terms that fail the paraphrase gate, 6 are also noisy under Phillips; of the 123 that pass, 31 are noisy. Each diagnostic flags terms the other misses, so the report should carry both.
- **Channel disagreement.** 59 of 1,762 tagged passages (3%) exceed the 30% disagreement threshold.

Model-family dispersion cannot be measured yet. Every agent is `claude-opus-5-5`, so across-family agreement, which the plan treats as the stronger evidence, waits for a second provider or the likelihood backend.

## 6. What would overturn this result

The test passed, but several conditions would weaken what the pass means. Evidence of any of them should reopen the gate.

- **Restatements that are too cautious.** Restatements close to the original would make stability easy. The median word overlap of 0.46 argues against this, but the generator may still keep the very words that drive the scoring (such as "used to locate"). A test that forces those words out would be harder.
- **Judges from the same model as the scorers.** The judges and agents share training. Errors they share would pass restatements that shift scope, which makes the test harder, not easier. A restatement that keeps scope but changes connotation, like "any identifier," can still slip through, and it counts against the gate.
- **Two restatements per term.** An SD from three values is imprecise. A term near the boundary could flip with more restatements; the 18 failures and the terms with ratios between 0.7 and 1.0 are the ones to watch.
- **One model.** Stability within one model says nothing about stability across models. Agreement among agents that share training overstates reliability, as the plan warns.
- **Reliability is not validity.** Stable Bayes factors could still be stably wrong. Only Phase 5's comparison with courts tests that.

## 7. Cost and reproducibility

The run made 3,243 requests: 282 restatement requests, 846 judgments, and 2,115 Bayes factor requests (1,410 restated, 705 replicates). It cost $138: $66 for output, $50 for cache writes, $13 for cache reads, and $9 for uncached input. The run stopped once at the account's monthly spend limit and resumed from the stored responses after the limit was raised.

`paraphrase-pilot --offline`, run on a copy of the stored responses, rebuilt the restatements, restated pairs, and measurements tables byte for byte. Responses and tables are in the project folder at `markmanator/data/pilot/stability/`.

## 8. Notes for later phases

- **Phase 4.** Generated candidates will include short, broad constructions like "an identifier," the kind most sensitive to rewording. The candidate generator should state each construction's limitations explicitly rather than leave them to one quantifier. Deduplication should treat equivalence judgments with care: the judges' acceptance of "any identifier" shows that equal scope does not guarantee equal scores.
- **Reporting.** A term should carry its paraphrase SD beside its signal-to-noise ratio. A ranking whose gap is smaller than its paraphrase SD should read as unresolved, whatever its posterior.
- **Phase 5 test split.** The scoring model's knowledge cutoff is June 2026, so the test split holds orders issued from July 2026 on, about three and a half months. In the four pilot districts that yields few cases. The validation finder therefore searches every district court for recent orders and screens those dockets first (`configs/validation.yaml`). Even so, the test split may hold only a few dozen cases, which will widen the intervals on criteria A2 and A4.
- **Bayes factor prompt.** The prompt stays at `bayes_factor@5487e78c`, so Phase 2's and Phase 3's measurements compare directly. Phase 2's suggestion to list passages under short sequence numbers still applies the next time the prompt changes.
