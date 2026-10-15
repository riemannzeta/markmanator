# Pre-registered falsification criteria

**Status: registered 2026-10-15.** Michael Frank Martin approved the thresholds as drafted. The plan names the results that would show the approach fails; this document turns each into a test with a threshold. This commit's timestamp is the registration date: it precedes any reading of the pilot's adopted constructions. The claim construction orders were downloaded on 2026-10-14 and read only by a regex for patent numbers.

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
