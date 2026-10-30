# Pre-registered falsification criteria

**Status: registered 2026-10-15.** Michael Frank Martin approved the thresholds as drafted. The plan names the results that would show the approach fails; this document turns each into a test with a threshold. This commit's timestamp is the registration date: it precedes any reading of the pilot's adopted constructions. The claim construction orders were downloaded on 2026-10-14 and read only by a regex for patent numbers.

Deviation D1 (registered 2026-10-18; see Deviations at the end) replaces the definition of the test split, criterion A4, and the commitment on test-split membership. Deviation D2 (registered on the date of its commit) replaces the method the main test scores, the definition of a top-1 match, and the labels, and sets aside the criteria that rest on Bayes factors. Deviation D3 (registered on the date of its commit) adds the term-selection predictions of the causal model (`docs/causal_model_plan.md`, Stage 2) and the fresh data that test them; it leaves A1 to A5 and B1 to B5 as D1 and D2 left them.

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

### D2. Rival forecasts replace the Phase 2 scorer

**Status: registered on the date of this commit.** Michael Frank Martin chose this test on 2026-10-19 ("Test on held-out"), and his merge of this text registers it. It precedes any extraction from a held-out case's order or statement.

**Reason.** The rebuilt scoring core (rebuild steps 3 to 5, `docs/rebuild_steps_3_5.md`) and a holistic forecast were scored on the 20 pilot cases, which D1 made the development set. On the 70 pilot terms where the court adopted one party's proposal, the Phillips posterior picked the court's side on 37, the stated prior (as defined below) on 42, the holistic forecast on 41, and the rule "pick the plain-meaning proposal" on 41. Passage evidence alone picked it on 33, at chance. Seventy terms cannot separate these forecasts, and none clearly beats the rule. The held-out cases can.

**Seen before drafting.** For the 20 pilot cases: rulings, every pilot posterior, the instrument tests, the rescore and the holistic forecast. For the 44 held-out validation cases, nothing beyond D1's list: no term, proposal or ruling has been extracted.

**Changes.**

1. **Terms.** Every ruled term of a held-out case with a proposal from each party, after D1's recall screen and assignment. Each term's options are the two proposals and "some other construction."
2. **Forecasts.** Three rival forecasts, each a probability over the three options:
   - (a) **Prior.** Five Opus 5.5 agents at effort high each state two priors from the claim alone (`prior_ordinary@eed78dc9`, `prior_dictionary@a872168d`); probabilities below 10⁻⁴ are raised to it; the forecast averages the ten log priors and renormalizes.
   - (b) **Holistic.** The same five agents each read the patent's grant text and its file-wrapper excerpts (`prosecution-pilot`) and state the probability that the court adopts each option (`holistic@71967930`, `rebuild-pilot --holistic`); the forecast averages the five log probabilities and renormalizes.
   - (c) **Rule.** The plain-meaning proposal when exactly one proposal asks for plain and ordinary meaning or says no construction is needed (the regex in `scoring/features.py`); otherwise the plaintiff's proposal.

   Requests run through Claude Code's headless mode on Michael's plan, as in rebuild step 1. The Phase 2 and rebuild posteriors leave the main test.
3. **Labels.** Three coverage judges (`coverage@82613955`, effort medium) each compare the court's ruling with the two proposals. A proposal is adopted when at least two judges find it of the same scope as the ruling and at most one finds the other proposal so. Terms adopting neither or both proposals leave the main test. The extractor's `adopted_from` serves as a secondary label, and the write-up reports every result under both.
4. **Top-1 match** (replaces the definition above): the forecast's larger probability between the two proposals falls on the adopted proposal. **Chance:** 1/2.
5. **Main test.** On the test split's labelled terms, forecasts (a) and (b) are each compared with (c) by a one-sided exact McNemar test on top-1 matches. A forecast shows skill over the rule when its Holm-corrected p is below 0.05. If neither does, the write-up says that no forecast beat the rule on held-out cases.
6. **Criteria.** A2 applies to (a) and (b), with the forecast's probability of the adopted proposal renormalized between the two proposals. A3 applies to (b), with dispersion measured as the standard deviation across the five agents of the log-odds between the proposals. A4 applies to (a) and (b) as D1 defines it. A1, B1, B2, B3 and B5 test Bayes factors and λ, which the main test no longer uses; they are not tested, and the write-up says so. A5 and B4 stay as registered.
7. **Secondary analyses**, reported whatever they show:
   - **Selection.** Top-1 matches of (b) on terms where all five agents put more than 0.8 on one proposal, against the remaining terms. If the litigated terms are close calls (Priest and Klein), skill concentrates in the confident terms.
   - **Western District of Texas.** By case: the share of cases in which the plain-meaning side wins most of its terms, Western District of Texas against all other courts, one-sided Fisher exact. This prediction came from the pilot after looking (3 of 3 cases against 2 of 14), and it fails when p > 0.05.
8. **Unchanged.** D1's development set, held-out cases, recall screen, assignment rule and test-split definition; every threshold in A1 to A5 and B1 to B5.

**Limits.**

- The rule (c) came from the pilot, and the pilot chose it. Held-out cases test it fairly only because it was fixed before they were read.
- One model family produces forecasts (a) and (b) and the labels. A bias that family shares, for instance toward plain meaning, can raise agreement between forecast and label without any knowledge of the court.
- If the held-out cases yield labelled terms at the pilot's rate (an estimate: 120 to 150), the main test is likely to detect only gains over the rule of roughly 10 percentage points or more (a rough estimate); a smaller gain may go unseen.

### D3. Term-selection predictions from the causal model

**Status: registered on the date of this commit.** Michael Frank Martin asked for this draft on 2026-10-25, after the Stage 0 and Task C reports were in, and chose the same day to include P9. His merge registers it. It precedes any reading of a statement in either test arm and any purchase from PACER.

**Reason.** Within a patent, the terms parties name for construction are the ones the agents' forecasts place near even odds: on 169 patents new to the dispersion study, closeness separated disputed terms from unflagged claim phrases with an AUC of 0.80 [0.77, 0.83]. Stage 0 (`docs/stage0_results.md`) and Task C (`docs/agreed_terms.md`) tested the causal model of `docs/causal_model_plan.md` on the same 219 patents. They kept the arrows from closeness, validity exposure, mentions and IPR petitions to naming, and dropped the regex definition measure. Every reading behind these results came from a model whose training may include the litigation, and the 8 post-cutoff patents gave an AUC of only 0.51 [0.40, 0.80]. Fresh patents can tell knowledge of a patent from memory of its litigation. D3 fixes the predictions, measures, code and thresholds before either arm is read, and it replaces the term-selection predictions of the 2026-10-22 brief (`docs/next_steps_2026-10-22.md`, Task A).

**Seen before drafting.** Every statement, term, reading, ruling and model output of the 219 development patents: 211 pre-cutoff and 8 post-cutoff patents, 3,084 terms matched to claim spans (993 disputed, 234 agreed, 1,857 unflagged), including D2's held-out cases. The results of Tasks B and C, Stage 0, the dispersion study and its extension. For the 22 dockets in `data/extension/post_cutoff_statements.csv`, only CourtListener's docket entry (court, case name, entry number, date and the clerk's description); none of these documents has been bought or read. Three of the 22 dockets belong to development cases.

**Changes.**

1. **Development set.** The 219 patents and the 84 dockets of the pilot, held-out and extension runs. No development patent or docket enters a test arm.

2. **Arm 3a, model-free.** Cases found by `find-pilot --section stage3a` (`configs/stage3a.yaml`): a free joint claim construction statement or chart from E.D. Tex., W.D. Tex., D. Del. or N.D. Cal., at least one software patent (CPC G06F, G06Q, H04L, G06N), and a latest statement filed before 2026-07-01. A case drops out when it shares a patent with the development set or with arm 3b. The finder reads each document only to count its characters and pull patent numbers by regex. A patent counts once its statement names at least one term matched to its claims and its claims yield at least one unflagged phrase. The finder first lists candidate cases, raising `target_cases` in steps of 20 until the listed cases hold 130 software patents or its searches run out. Only then are statements extracted, in the finder's order, until 100 patents count or the list ends. Extraction runs on the Max plan.

3. **Arm 3b, model-read.** Cases found by `find-pilot --section stage3b` (`configs/stage3b.yaml`) whose latest statement was filed on or after 2026-07-01, after the scoring model's training cutoff, under the same court, software and exclusion rules, plus any document on `data/extension/post_cutoff_statements.csv` that Michael approves buying (19 dockets outside the development set, 25 documents, at most $75). **Collection date: 2026-12-31.** Cases found on or before it form the arm. The test needs 25 patents that count under 2's rule; if the arm falls short, collection continues until the end of each following month in which the minimum is still unmet, and stops on 2027-06-30. The test then runs on what the arm holds, and the write-up reports its power. Any purchase beyond the listed documents needs Michael's approval.

4. **Arm 3c, stakes.** Patents asserted in two or more cases with separate free statements, from the same four courts, excluding the development set and both other arms: at least 20 such patents, found by the same finder before arm 3a's extraction begins. Model-free apart from extraction.

5. **Units and outcomes.** Named terms come from each statement (`extract_statement@0ea94d8d`) and are matched to their claim span by Task B's rule (`contest.overlaps`); terms that match no span leave the tests, and the write-up counts them. Unflagged phrases come from the segmentation of the asserted claims (`contest_terms@502c6be6`, which reads the claim alone), two per disputed term (`sample_unflagged`, seed 20261020), after `contest.normalize`. *Named* means disputed or agreed against unflagged; *disputed* means disputed against agreed among named terms. A disputed term's *dispute type* (validity or construction) comes from the defendant's proposal by Stage 0's second coder (`stage0_measures.py`). The plan proposed spaCy noun chunks for arm 3a's unflagged phrases; D3 keeps the segmentation the development estimates used, so that fresh and development estimates compare, and reports P3, P4 and P8a with noun chunks (`heads.py`'s parser) as a sensitivity.

6. **Measures,** each computed by the fixed code in 9:
   - **Closeness (U)** and **validity exposure (V).** Five agents (claude-a to claude-e) read each patent's passages and units under both framings (`contest@ae7174ce`, `contest-pilot`), at the model and effort set by `src/markmanator/config/default.yaml` with `configs/dispersion_extension.yaml` at the registering commit, the settings of every development reading. U is minus the absolute mean log-odds of the owner's proposal; V is the mean logit of P(indefinite or § 112(f)). Both are standardized by the development mean and SD (U: −0.804 and 0.537; V: −2.779 and 1.101), so each odds ratio is per development SD.
   - **Length:** log words in the claim span. **Mentions:** the claim span's mentions in the description and abstract, in bands 0 (the reference), 1, 2–4, 5–14 and 15 or more. **Claim uses:** log(1 + uses in the claims). **Absence:** the span never appears in the specification (`absent_exact`). **Nonce word:** Stage 0's list (`m_nonce`). **Link:** at least 3 of 5 agents find an explicit link to a specification term (`spec_terms@82908957`).
   - **Petition naming:** the term appears in the claim construction section of an IPR petition on the patent filed before the patent's first joint filing (`ptab_survey.py`, `petition_cc.py`, `ipr_timing.py`'s date rule).
   - **Memory:** the recall probe without the patent's text (`memory_probe.py`, agent claude-a). Arm 3b's main tests drop every unit that overlaps a term the probe recalls; the write-up also reports them with those units restored.
   - **P(other):** the five agents' mean probability for "some other construction" in the same readings.

7. **Predictions.** Each model is a conditional logit stratified by patent (Task B's `Block`), on patents with both outcomes. A prediction passes when its one-sided bootstrap p, the share of 10,000 patent resamples in which the coefficient is at or below 0 (at or above 0 for P4, counting the observed sample as one resample), is below its threshold.

   | # | Arm | Outcome | Terms in the model | Passes when | Development estimate |
   | --- | --- | --- | --- | --- | --- |
   | P1 | 3b | named | U, V, length | U's odds ratio > 1 | 2.96 |
   | P2 | 3b | named | U, V, length | V's odds ratio > 1 | 1.89 |
   | P3 | 3a | named | mention bands, length, claim uses | the 15+ band's odds ratio > 1 | 3.26 |
   | P4 | 3a | named | absence, length | absence's odds ratio < 1 | 0.49 |
   | P5 | 3b | disputed of one type against unflagged, both types stacked | U, V, log(1 + mentions), link, length, each by type | V's log odds ratio larger for validity than construction disputes, **and** U's larger for construction than validity disputes | V +1.61, U +0.79 (differences) |
   | P6 | 3b, ruled terms | the court adopted neither proposal | P(other) | AUC above 0.5 | AUC 0.73 |
   | P7 | 3b | disputed | U, V, length | U's odds ratio > 1 | 2.11 |
   | P8a | 3a | named | nonce word, length | the nonce word's odds ratio > 1 | 7.88 |
   | P8b | 3b | named | nonce word, U, V, length | the nonce word's odds ratio > 1 | 4.44 |
   | P9 | 3a, patents with a qualifying petition | named | petition naming, length | odds ratio > 1 | 7.70 |
   | P10 | 3c | see below | | kappa's interval lies more than 0.15 from both 0 and 1 | none |

   Development estimates come from the 211 pre-cutoff development patents (`d3_power.py`), except P6 (the dispersion study's 339 held-out terms), P9 (28 patents, Task C) and P4's sign (Task B reported disputed against unflagged; this is named against unflagged).

   - **Primary family:** P1, P2 and P3, Holm-corrected at 0.05. **Secondary:** every other prediction at one-sided 0.05, uncorrected, and the write-up labels them so. Beside P1 and P2, the write-up reports within-patent AUCs of U and V for named and for disputed terms against unflagged ones, for comparison with the dispersion study; P3, P4 and P8a are also reported on arm 3b.
   - **P5** passes only when both differences' one-sided p values fall below 0.05.
   - **P6** uses D2's labels: three coverage judges (`coverage@82613955`) compare the ruling with each proposal, and the court adopted neither when no proposal has at least two judges finding it of the same scope. Terms adopting both proposals drop out. The test runs once, on 2027-06-30, on orders issued by then, and needs at least 10 terms of each kind; otherwise the write-up says it could not run. The interval resamples patents.
   - **P9** counts only petitions filed before the patent's first joint filing in the case, and runs on the arm's patents that have one.
   - **P10.** Per patent, the units are the claim phrases (as in 5) of claims asserted in two of its cases; each case marks a unit named when it overlaps a term that case's statement names. Cohen's kappa between the two cases, pooled over patents (a patent with three or more cases contributes its first two by statement date), with a 95% interval from 10,000 patent resamples. The model predicts partial overlap; R2 (stakes alone) predicts kappa near 0, and a specification-only model predicts kappa near 1. P10 fails when the interval lies within 0.15 of either end.

8. **Reading the results.**
   - **R3 (echo).** P1 tests whether closeness survives on litigation the model cannot remember. If P1 fails while its development estimate stands, the write-up reads the development effect as consistent with memory.
   - A prediction that fails is described as *contradicted* when its 95% interval excludes the predicted direction, and as *not shown* otherwise.
   - The write-up reports every registered test, passing or not, with the development estimate beside the fresh one.

9. **Fixed code.** `src/markmanator` at the registering commit and the scripts in `analysis/d3_fixed/`, copied there from the shared folder with their SHA-256 digests in `analysis/d3_fixed/SHA256SUMS`. Before the first statement of an arm is read, a script that computes that arm's tests from these functions is committed to main; it may add loading and paths, but no measure, model or threshold. Every later change to fixed code is a deviation, reported with its date and reason.

**Thresholds.** A simulation (`d3_power.py`, 300 studies per cell) draws fresh arms of n patents from the 211 pre-cutoff development patents, keeps their units and covariates, and draws new outcomes from each patent's own intercept and the development coefficients, at full size and at half size, since development effects measured on data the model may remember can run high. Each study refits the model and passes when the one-sided Wald bound clears 0, at 0.05/3 for the primary family (Bonferroni, which Holm can only beat) and 0.05 for secondary predictions. Power, full effect / half effect:

| Prediction | Arm | 25 patents | 40 | 60 | 100 |
| --- | --- | --- | --- | --- | --- |
| P1 closeness | 3b | 1.00 / 0.82 | 1.00 / 0.97 | 1.00 / 1.00 | 1.00 / 1.00 |
| P2 validity exposure | 3b | 0.85 / 0.37 | 0.98 / 0.60 | 1.00 / 0.77 | 1.00 / 0.95 |
| P3 15+ mentions | 3a | 0.55 / 0.20 | 0.76 / 0.30 | 0.94 / 0.48 | 0.99 / 0.61 |
| P4 absence | 3a | 0.71 / 0.34 | 0.90 / 0.43 | 0.96 / 0.56 | 1.00 / 0.72 |
| P5 dispute type, both | 3b | 0.25 / 0.19 | 0.35 / 0.32 | 0.55 / 0.33 | 0.69 / 0.54 |
| P7 closeness among named | 3b | 0.75 / 0.34 | 0.92 / 0.43 | 0.99 / 0.61 | 1.00 / 0.85 |
| P8a nonce word | 3a | 0.53 / 0.32 | 0.81 / 0.49 | 0.94 / 0.65 | 1.00 / 0.88 |
| P8b nonce word, net of U and V | 3b | 0.34 / 0.18 | 0.52 / 0.30 | 0.73 / 0.47 | 0.90 / 0.61 |

- **Arm 3b's minimum stays at 25 patents.** At 25, P1 passes in 82% of studies even at half its development size, so the test of R3 has power at the minimum. P2 needs about 40 patents at full size and P7 about 40, and the post-cutoff supply may not reach that. P5 has little power at any size the arm can reach (25% at 25 patents); a failure there is weak evidence against arrow 5's split.
- **Arm 3a's target rises from the plan's 60 patents to 100.** Free statements cost one extraction request each, and at 60 patents P3 at half size passes only 48% of the time. The arm's test runs when 100 patents count or the searches run out, whichever comes first, provided at least 60 count; below 60, the write-up reports the shortfall and the power at the size reached.
- P6, P9 and P10 have no simulation. P6 depends on how many orders issue by 2027-06-30. P9 rests on the patents with a qualifying petition (28 of 91 development patents with an agreed term had one); its development interval, 3.49 to 21.34 on 28 patents, suggests a real effect of that size would show on a similar count. P10 needs 20 patents by the plan's estimate.
- The bootstrap tests in 7 are the registered tests; the simulation's Wald bound only approximates them.

**Limits.**

- One model family extracts the terms, segments the claims, reads the passages and labels the rulings. A bias the family shares can move several measures together.
- P7 to P10 were proposed after their development results were seen, and P4's direction reverses the brief's after Task B. Only the fresh arms test them fairly, and only because D3 fixes them first.
- Unflagged phrases are a sample of two per disputed term, so the odds ratios compare named terms with sampled claim phrases. They cannot give the share of all claim phrases that parties name.
- Arm 3b's guard against memory rests on the scoring model's training cutoff. The model can still know each patent's text, which the measures are meant to use; it cannot know a statement filed after the cutoff. The probe in 6 catches only recall the model reports.
- Arm 3a's measures need no model, but its extraction reads the statement with one, and its segmentation reads the claims with one. Neither sees the specification's readings.
- Three or four districts supply every arm. A result may not travel to other courts.
- The power figures assume fresh patents resemble the development patents.

**Correction, 2026-10-25, before any statement of either arm was read.** Writing the arm scripts that change 9 requires showed four gaps in D3 as merged. Each is corrected to match the development code that produced D3's development estimates:

1. **P(other)** (change 6, used by P6) comes from the holistic readings (`holistic@71967930`, the five agents, with the file-wrapper excerpts from `prosecution-pilot`), as in the dispersion study whose AUC of 0.73 D3 cites. The contest prompt asks for no such probability.
2. **Arm 3b's readings** include the file-wrapper excerpts (`prosecution-pilot`, passed to `contest-pilot --prosecution`), as every development reading did.
3. **The link vote** (change 6) is built by `absent/mismatch_analysis.py`, now among the fixed scripts, from `mismatch-spans` run on each claim span.
4. **Arm scripts** (change 9) are in `analysis/stage3/` (run order in its README). `run_fixed.py` runs each fixed script unchanged except for its list of sets and the development analysis after its measures. Run on the extension set, it reproduces the development measures on all 659 spans that no earlier set read. `d3_test.py` computes changes 7 and 8. It also fixes two details D3 left open. The noun-chunk sensitivity keeps the unflagged phrases that lie in a spaCy base noun chunk ending in a noun (`np_base`). A coefficient above 10 in absolute value is reported as not estimable (separation).

Michael approved buying the 25 listed post-cutoff documents on 2026-10-25, and `analysis/stage3/buy_post_cutoff.py` bought them through CourtListener's RECAP fetch that day.

### D4. Arm 3b admits every technology field

**Date.** 2026-10-25, before any statement of arm 3b was read.

**Reason.** Under D3's rules, arm 3b's finder admitted 3 cases holding 4 software patents, after the 25 approved documents had been bought. D3 needs 25 patents that count. Four patents in the four months since 2026-07-01 project about 12 by 2027-06-30, short of the minimum. Two of D3's rules shrink the arm without bearing on what it tests. The software rule came from the pilot's design, not from the causal model, whose arrows from closeness and validity exposure to naming make no claim about technology field. The finder also admitted a patent only when a statement named it in full at least twice, a guard against cited art that drops asserted patents named once in a caption and by short form ("the '123 patent") after.

**Changes.** Both apply to arm 3b only; arm 3a and the development estimates keep D3's rules.

1. **Every technology field.** `configs/stage3b.yaml` sets `software_cpc: null`, which `is_software` reads as admitting every CPC subclass.
2. **One full mention.** `configs/stage3b.yaml` sets `min_full_mentions: 1`: a statement that names a patent once in full admits it, unless the statement keeps using short forms (three or more mentions of one) that none of its full numbers match. Such a statement names its asserted patents only by short form, so its full numbers are cited art, and each needs two full mentions as before. `asserted_patents` in `src/markmanator/ingest/pilot.py` implements both rules; its defaults are unchanged, so every other section, arm 3a's included, finds the same patents. This change to fixed code (D3, change 9) is part of D4.
3. **Software beside.** `analysis/stage3/d3_test.py`, given arm 3b's finder output, also reports P1, P2 and P7 on the arm's patents whose first CPC subclass is G06F, G06Q, H04L or G06N, with recalled units dropped. These are reported, not tested: the registered tests and the Holm family use every patent in the arm.

**Counts, from the finder's tables alone.** Run with these rules on 2026-10-25, the finder lists 15 cases and 49 patents, none shared with the development set; 8 of the 49 are software patents. The first CPC subclasses run from wireless communication (H04W, 8 patents) through gene assays (C12Q, 6) to building closures (E06B, 6). How many count under D3's change 2 is known only after extraction. The collection date and the monthly extensions of D3's change 3 stand.

**Consequences.** The development estimates and the power table come from software patents. If closeness or validity exposure work differently in other fields, arm 3b tests a broader claim than the development data support, and a failure of P1 could reflect field rather than memory. The software-only estimates beside the main ones show whether the two diverge, though 8 patents give them little precision. The mix of fields also differs between the arms, so a difference between arm 3a's P3, P4 and P8a and the same tests reported on arm 3b may reflect field as well as reading.

**Note, 2026-10-25, after both arms were read.** `analysis/stage3/d3_test.py` stopped at D4's software-only P7, whose subset held no patent with both outcomes, before writing its results. A guard now records such a test as not run. No estimate that ran changed. Results: `docs/stage3_results.md`.

**Note, 2026-10-26, before any arm 3c statement was read.** D3's change 4 asked for arm 3c's patents to be found before arm 3a's extraction began; the finder ran on 2026-10-26, after both other arms were read. The order costs the arm nothing D3 allows: a patent asserted in an arm 3a or 3b case leaves arm 3c under change 4 whichever runs first. `analysis/stage3/find_3c.py` runs the finder's searches (arm 3a's and 3b's, already cached) and its screening (`markmanator.ingest.pilot`) on every docket, with three choices change 4 leaves open. It admits every technology field and filing date, since change 4 sets no field or date rule for arm 3c, and it names a patent asserted when a statement names it once in full, D4's rule. It keeps a case whose patents an earlier case already holds, the cases `find-pilot` drops, since serial assertion is what the arm samples. And two cases' statements count as separate when their word 5-gram sets overlap by less than half (Jaccard below 0.5), so a consolidated statement filed on several dockets counts once; this threshold was set before the finder ran. Case exclusions follow `arm_cases.py`. The finder's tables, which read no term, list 28 patents in 31 cases. `analysis/stage3/p10_test.py`, on main before extraction, fixes P10's remaining choices in its docstring: a case asserts the claims its plan names on the patent, as in development; a resample whose kappa is undefined is dropped and counted; and P10 fails, the registered falsifier, when the whole interval lies within 0.15 of an end, passes when it lies more than 0.15 from both, and is otherwise not shown.

### D5. Arm 3c widens its search

**Status: registered on the date of this commit.** Michael Frank Martin chose on 2026-10-26 to widen arm 3c after its first run reached 9 of D3's 20 patents, and on 2026-10-30 to buy from PACER the 20 statements listed in change 6. His merge registers both, before any document is bought and before any statement found under D5 is read.

**Reason.** Arm 3c's finder reused arm 3a's and 3b's searches, which return the first 25 pages of "joint claim construction" filings in each court. A patent's second case appears only if its statement falls in those pages. The finder listed 28 patents; on 19 of them one case named no disputed term the plan could score, so the test ran on 9 (`docs/stage3c_results.md`). P10 needs 20, and arm 3c is the causal model's only direct test of stakes.

**Seen before drafting.** Every statement, term and result of arm 3c's first run: 31 cases, 28 pairs, kappa 0.24 [−0.06, 0.55] on 9 patents. The wider finder's tables, which read no term. Its 586 searches, run 2026-10-26 and 2026-10-27, returned one docket the first run had not screened (IpLearn v. Blackboard, D. Del.). Ten patents outside the first run's pairs are asserted in two eligible cases, and one of them has separate statements: RE39,942, in IpLearn v. Blackboard and IpLearn v. Ultimate Software (D. Del.). The other nine fail the separateness tests. The arm therefore holds 29 pairs, and at most 10 patents can reach the test, short of D3's 20 whatever the new statements show. The free RECAP supply, not the search, limits the arm.

The pricing run (`analysis/stage3/price_3c_pacer.py`, 2026-10-27 and 2026-10-28) read no statement. It searched RECAP for the 585 unpaired patents' numbers in filings of any kind, listed the joint claim construction filings of the 115 new dockets that named one, and found 167 patents that a free eligible case and a new docket with a PACER-only filing both assert, by the patent numbers in the dockets' free filings (`data/stage3c/pacer_price/`). One filing per docket serves every patent the docket names: 71 filings, at most $211. RECAP gives no page count for 175 of the 179 filings, so each is priced at PACER's $3 cap.

**Changes.**

1. **Finder.** `analysis/stage3/find_3c_wide.py` searches RECAP once for each patent of an eligible arm 3c case that no pair yet holds (586 patents): the patent number with "joint claim construction", in the four courts, one page of 20 dockets (`configs/stage3c.yaml`, `wide`). New dockets go through `find_3c.py`'s screening and exclusions unchanged.
2. **Separate statements.** Two cases' statements are also one when a statement filed on either docket names the other's docket number, as a consolidated brief's docket entry does. The first run's Jazz v. Avadel pair failed this way. The wording test stays.
3. **Pairs.** The 28 pairs of the first run stay as they are, since their statements have been read; a patent among them gets no new pair. Every other patent that two eligible cases, old or new, assert with separate statements gets a pair by D3's rule: its first case by statement date, then the next with a separate statement.
4. **Test.** `analysis/stage3/p10_test.py` runs unchanged on all pairs, old and new together, after the new statements are extracted and their claims segmented as in the first run. The first run's 9 patents keep their units and marks.
5. **Minimum.** If fewer than 20 patents reach the test, it runs on what the arm holds and the write-up reports the shortfall. The arm grows no further than changes 6 and 7.
6. **Purchase.** `analysis/stage3/buy_3c_pacer.py` buys, through CourtListener's RECAP fetch, the 20 filings in `analysis/stage3/stage3c_purchase.csv`: the dockets that pair the most candidate patents per dollar (92 candidates), in rank order. Three of the first 20 rows were no statement (a joint appendix to a brief consolidated with the free case's MDL, a declaration, a scheduling order); they are marked `skip` and the next three take their place. With money left, it then buys the attachments of each listed entry that hold its exhibits, charts or term lists, in rank order. It counts each purchase's cost from its page count and stops before $58. Nothing else is bought.
7. **Screening and pairs.** `analysis/stage3/pair_3c_pacer.py` makes each bought docket a case through `find_3c.py`'s screening and exclusions, applied to the documents bought for it, so a patent counts only if the bought statement names it. It then pairs every patent outside the 29 pairs that two eligible cases assert with separate statements (changes 2 and 3). Changes 4 and 5 apply to the pairs it adds.

**Consequences.** The first run's 9 patents were read before D5, so the pooled estimate mixes patents seen before registration with patents unseen. The write-up reports kappa on the new patents alone beside the pooled test, from the same script run on the new pairs only. Patents found through the wider search are the ones whose statements name their numbers in full, which may favor statements that list patents formally; nothing suggests that bears on which terms two cases share. The purchase favors dockets that name many candidate patents, so the bought pairs are fewer than their patents and patents within a pair are correlated; the interval from resampling case pairs, which `p10_test.py` already reports, carries that weight. Candidates rest on patent numbers in a docket's free filings, often its complaint, and some bought statements will dispute none of them; the write-up counts how many candidates became pairs and how many reached the test.
