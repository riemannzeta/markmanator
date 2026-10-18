# Pre-registered falsification criteria

**Status: registered 2026-10-15.** Michael Frank Martin approved the thresholds as drafted. The plan names the results that would show the approach fails; this document turns each into a test with a threshold. This commit's timestamp is the registration date: it precedes any reading of the pilot's adopted constructions. The claim construction orders were downloaded on 2026-10-14 and read only by a regex for patent numbers.

Deviation D1 (registered 2026-10-18; see Deviations at the end) replaces the definition of the test split, criterion A4, and the commitment on test-split membership.

λ stays fixed from doctrine (the configuration's default tables) throughout. Outcomes test the model and never train it.

## Definitions

- **Test split:** terms whose district court construction issued after the training cutoff of every model that produced a measurement.
- **Top-1 match:** the highest-posterior candidate is judged equivalent to the adopted construction.
- **Chance:** the mean over terms of 1 / (number of listed candidates).
- **Skill:** top-1 accuracy minus chance.
- **Primary regime:** Phillips for decisions after July 12, 2005; Texas Digital for earlier ones.

Intervals are 95% bootstrap intervals, resampling cases (so that a case's terms move together), with 10,000 resamples.

## Results that would falsify the approach

| # | Criterion (plan) | Test | Falsified when |
| --- | --- | --- | --- |
| A1 | Paraphrase instability swamps differences between constructions | Paraphrase SD of total log B against the gap between rival constructions, per term (`diagnostics.paraphrase`) | SD ≥ gap on more than half of pilot terms. This is also the Phase 3 stop rule. |
| A2 | Recalibrated posteriors show a flat calibration curve | Fit isotonic recalibration on a calibration split, then on the test split regress the top-1 outcome on logit(recalibrated p) | The slope's interval includes 0, **or** the Brier skill score against the chance forecast is ≤ 0 |
| A3 | Low dispersion fails to predict accuracy | Spearman correlation between agent SD of the top-vs-runner-up log B and top-1 match | Correlation ≥ 0, or one-sided p > 0.05 |
| A4 | Accuracy collapses on post-cutoff cases | Skill on the test split against skill on pre-cutoff terms | Post-cutoff skill is below half the pre-cutoff skill, with the difference's interval excluding 0. A post-cutoff skill whose interval includes 0 also falsifies. |
| A5 | The tool predicts the Federal Circuit no better than the district judge | On terms the Federal Circuit reviewed, top-1 match with the final construction: tool against district court, McNemar test | The tool's accuracy is not higher, one-sided p > 0.05 |

A5 sets a high bar: the district judge's accuracy against the Federal Circuit equals the affirmance rate on construction. Meeting A5 is the claim that the tool adds information to the human baseline; failing it still leaves A1 through A4 informative.

## Results that would falsify parts of the model

| # | Criterion (plan) | Test | Falsified when |
| --- | --- | --- | --- |
| B1 | No single doctrinal weighting exists | Intersect revealed-λ regions across Phillips-era cases | The intersection is empty after removing the 10% of cases that constrain it most |
| B2 | Weights belong to judges, not doctrine | Permutation test of revealed-λ distance within against between judges (and Federal Circuit panels) | p < 0.05 with between-judge variance above 25% of the total |
| B3 | The power-law form of λ is wrong | Within cases, regress revealed log-odds shifts on λ log B, by passage | A threshold (step) model beats the linear model by ΔAIC > 10 |
| B4 | The synonym mechanism does not explain dispersion | Reversal rate on appeal, bifurcated terms against others | Not higher, one-sided Fisher exact p > 0.05 |
| B5 | Prior and Bayes factor are correlated | Spearman correlation between claim-term breadth (prior mass on the broadest candidate) and spec narrowness (log B favoring the narrowest candidate) | ρ > 0.3 with interval excluding 0. The multiplicative model then overstates confidence. |

## Commitments

- Results are written up against these criteria whether favorable or not (Phase 5 gate).
- Any change to a criterion after outcome data are seen is reported as a deviation, with its date and reason.
- Test-split membership is fixed from decision dates and model cutoffs before any posterior is computed for those terms.

## Deviations

### D1. Screened pre-cutoff cases join the test split

**Status: registered 2026-10-18.** Michael Frank Martin approved D1 as drafted. This commit's timestamp is its registration date, and it precedes any posterior for a held-out case.

**Reason.** The test split admitted only orders issued after every scoring model's training cutoff, so that a model that remembered a ruling could not pass for a skilled one. Only 2 of the 63 validation cases met that rule, and both are pilot cases, which shaped the design and cannot test it. The recall probe (`markmanator recall-probe`, commit b206690) measures memory directly. It asked each model about 175 pre-cutoff pilot terms twice, once naming the case and once withholding the case name, docket, court, patent number and date. Naming the case changed the log score of the court's side by +0.007 nats per term for Opus 5.5 (95% interval −0.052 to +0.059) and by +0.008 for Sonnet 5.5 (−0.025 to +0.038), and neither model said it remembered a specific ruling. A screen can therefore test each pre-cutoff case for memory, where the date rule excluded them all.

**Seen before drafting.** For the 20 pilot cases: rulings, posteriors and probe results. For the other 44 validation cases, `find-pilot` read the orders and statements only to count their characters and to pull patent numbers by regex; no term, proposal or ruling has been extracted from them, and no model has been asked about them.

**Changes.**

1. **Development set.** The 20 pilot cases form the development set. They join neither the calibration split nor the test split.
2. **Held-out cases.** Every other case is held out. A held-out case is *post-cutoff* when its first construction order issued after the training cutoff of every model whose output enters the posterior (the prior, the Bayes factors, and any generated candidate), and *pre-cutoff* otherwise.
3. **Recall screen.** Before the pipeline computes any posterior for a pre-cutoff case, each model whose output will enter that posterior answers the recall probe (`recall_probe@97deb116`, at effort high, as on the pilot) on every ruled term of the case that has both parties' proposals, once with the case named and once anonymous. The probe scores the side the court adopted, as the test's labels record it. The case fails the screen when, for any of these models,
   - the model says, in either prompt, that it remembers the specific ruling on any term, or
   - the named-minus-anonymous log score of the court's side, averaged over the case's terms, exceeds 0.3 nats per term.

   A case that fails leaves both splits.
4. **Assignment.** A pre-cutoff case that passes goes to the calibration split when the SHA-256 digest of `markmanator-split:` followed by its case id (for example `markmanator-split:cand-4:11-cv-06591`, which goes to calibration), read as a hexadecimal integer, is divisible by 3, and to the test split otherwise. Every post-cutoff case goes to the test split. A2 fits its recalibration on the calibration split. Applied today, the rule sends 19 of the 44 held-out validation cases to calibration and 25 to test, before screening.
5. **Test split** (replaces the definition above): the terms of every post-cutoff case and of every pre-cutoff case assigned to the test split.
6. **A4** (replaces the row above):

   | # | Criterion (plan) | Test | Falsified when |
   | --- | --- | --- | --- |
   | A4 | Accuracy collapses on post-cutoff cases | Skill on the test split's post-cutoff terms against skill on its pre-cutoff terms | Post-cutoff skill is below half the pre-cutoff skill, with the difference's interval excluding 0. A test-split skill whose interval includes 0 also falsifies. |

7. **Commitment** (replaces the last commitment above): test-split membership is fixed from decision dates, model cutoffs, the recall screen and the assignment rule before any posterior is computed for those terms.

**Thresholds.** No pilot case's mean gap exceeded 0.20 nats for either model. In resamples of the pilot's terms, a case with no remembered ruling fails the 0.3-nat test 9% of the time with one term, at most 3% with three terms, and under 1% with five or more; the pilot's median case has 7.5 terms. Each additional screening model adds its own chance of a false failure. A ruling a model remembered at p = 0.9 would gain about 0.9 nats over its anonymous forecast, so a seven-term case fails about 3 times in 4 when the model remembers half its rulings, and always when it remembers all of them.

**Limits.**

- The screen reads each case's rulings, so it selects on outcomes. It would have dropped no pilot case. The Phase 5 write-up also reports A1 to A4 with failed cases restored to their assigned splits.
- The probe asks who won, not how the court worded its construction, and its anonymous prompt still shows the claim, so the gap cannot see memory that the claim alone triggers. A4's post-cutoff comparison checks for both. No held-out case is post-cutoff today, so the write-up reports that comparison's power, or that it could not run.
- The second clause of A4 now applies to the whole test split, not to post-cutoff terms alone. Under the old clause, a post-cutoff set too small to show skill would have falsified A4 by itself.
- A5 and B4 rest on Federal Circuit decisions, which the probe does not test. D1 leaves them unchanged.
