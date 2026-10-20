# D2 on the held-out cases

2026-10-20. Deviation D2 (`docs/preregistration.md`) registered three rival forecasts of which proposal a court adopts and one test: does the stated prior (a) or the holistic forecast (b) pick the court's side more often than the rule "pick the plain-meaning proposal, else the plaintiff's" (c)? This report gives the answer on the 44 held-out validation cases. The commands are `heldout-labels`, `recall-probe --labels`, `rebuild-pilot --priors-only`, `rebuild-pilot --holistic` and `heldout-report` with `configs/heldout.yaml`; the criteria script is `analysis/heldout/d2_criteria.py` in the project's shared folder, and the data sit under `data/heldout`.

**Result.** No forecast beat the rule on held-out cases. On the test split's 172 labelled terms, the rule picked the court's side 151 times, the prior 152 times and the holistic forecast 154 times; the Holm-corrected p-values are 0.61 for both. The Western District of Texas prediction failed as well.

## What ran

- **Cases.** 35 of the 44 held-out cases yielded at least one term with both parties' proposals and a grant text: 531 terms on 131 patents. The extractor passed over 218 more terms (98 disputed only for indefiniteness, 24 with no patent identified, 11 missing a proposal, 22 on five patents whose grant text was missing).
- **Recall screen (D1).** Opus 5.5 answered the probe on 339 ruled terms in 33 cases. The mean named-minus-anonymous gap was +0.034 nats per term (95% interval −0.003 to +0.065). One case failed, on one answer that claimed to remember the ruling (cand-5:11-cv-01846). It holds 5 labelled terms, which leave the test. Two more cases had no ruling the judges could label, so the probe had nothing to ask about them. No held-out case is post-cutoff.
- **Split.** 13 cases went to calibration and 19 to test.
- **Labels.** Three coverage judges labelled 342 rulings: the plaintiff's proposal 203, the defendant's 42, neither 94, both 3. On the test split: 151, 21, 61 and 1.
- **Forecasts.** 5,310 prior requests (150 dropped because an agent priced one option only) and 2,655 holistic requests (33 dropped the same way), all on the Max plan.

## Main test

Top-1 matches between the two proposals on terms where the court adopted exactly one. Chance is 1/2.

| Split, label | Terms | Rule | Prior | Holistic | Prior p (Holm) | Holistic p (Holm) |
|---|---|---|---|---|---|---|
| Test, judges (registered) | 172 | 151 | 152 | 154 | 0.61 | 0.61 |
| Test, extractor | 132 | 116 | 119 | 119 | 0.51 | 0.51 |
| All held-out, judges | 245 | 212 | 212 | 215 | 0.63 | 0.63 |
| All held-out, extractor | 195 | 165 | 170 | 170 | 0.30 | 0.30 |

The registered test is the first row. The "all held-out" rows add the calibration split.

The three forecasts make nearly the same picks. The prior and the holistic forecast agree on 164 of the 172 test terms, and each agrees with the rule on 157. All three name the plaintiff on most terms (rule 170, prior 159, holistic 159), because the plaintiff asked for plain meaning on 394 of the 531 terms. The test terms contain few disagreements to count: the holistic forecast was right alone on 9 and the rule on 6.

## Criteria

| # | Forecast | Result | Verdict |
|---|---|---|---|
| A2 | Prior | Slope of the outcome on recalibrated logit 0.25 [−0.01, 0.61]; Brier skill against a coin 0.54 [0.34, 0.70] | Falsified: the slope's interval includes 0 |
| A2 | Holistic | Slope 0.46 [0.18, 1.36]; Brier skill 0.61 [0.45, 0.76] | Passes |
| A3 | Holistic | Spearman correlation of agent SD with a top-1 match −0.03, one-sided p = 0.35 | Falsified |
| A4 | Prior | Test-split skill +0.38 [0.28, 0.45]; no post-cutoff terms | Passes; the post-cutoff comparison could not run |
| A4 | Holistic | Test-split skill +0.40 [0.32, 0.45] | Passes; the post-cutoff comparison could not run |

Judges' labels; intervals resample cases. Under the extractor's labels the prior's A2 slope interval excludes 0 (0.29 [0.08, 0.55]) and the verdicts otherwise stand. A1, B1, B2, B3 and B5 test Bayes factors and λ, which D2 removed from the main test; they were not tested. A5 and B4 need Federal Circuit decisions on these cases and were not run here.

A2 and A4 measure skill against a coin, and the courts here sided with the plaintiff on 88% of the decided test terms. Any forecast that leans toward the plaintiff passes both. Against the test split's own base rate, the holistic forecast scores a little better (mean log score −0.338 against −0.371) and the prior a little worse (−0.410).

## Secondary analyses

- **Selection.** On the 58 test terms where all five holistic agents put more than 0.8 on one proposal, the holistic forecast was right on 57 and the rule on 56; on the other 114, on 97 and 95. The holistic forecast leads the rule by one term among the confident terms and by two among the rest, so the agents' confidence does not mark terms where they know more than the rule.
- **Western District of Texas.** The plain-meaning side won most of its terms in 13 of 15 Western District cases and in 10 of 12 cases elsewhere; one-sided Fisher p = 0.61. The pilot's pattern (3 of 3 against 2 of 14) does not replicate: on the held-out cases, plain meaning wins almost everywhere.

## Not registered: indefiniteness and § 112(f) disputes

Reading a sample of eight test terms against the orders confirmed each label, and it showed that a third of the test terms are not disputes over meaning. On these terms the defendant argued that the claim is indefinite or that it recites a means-plus-function element, and the plaintiff answered "plain and ordinary meaning." Courts rejected those challenges at the Markman stage on 50 of the 54 such test terms the judges labelled. Splitting the terms by a regex on either proposal (indefinite, § 112(f), ¶ 6, means-plus-function) gives:

| Test, judges | Terms | Rule | Prior | Holistic | Prior p | Holistic p |
|---|---|---|---|---|---|---|
| Indefiniteness or § 112(f) | 54 | 50 | 45 | 47 | 1.0 | 1.0 |
| Construction disputes | 118 | 101 | 107 | 107 | 0.055 | 0.073 |

On construction disputes both forecasts lead the rule by six terms, with uncorrected one-sided p-values near 0.06; on validity disputes the rule wins, because the plaintiff wins nearly all of them. The split was chosen after reading the main result, so it can suggest a registered test but not replace one.

## Reading

The held-out cases differ from the pilot. On the pilot, the plain-meaning side won about half the terms where it was on offer (26 of 50); here it won 189 of 212 (judges' labels, screened held-out cases). Two reasons are visible. The held-out set includes 16 Western District cases before Judge Albright, against 3 on the pilot, and its terms include many indefiniteness and § 112(f) challenges, which plaintiffs almost always defeat at this stage. When one side wins nearly every term, any forecast that leans toward that side ties the rule, and the test has little room to show a difference.

On the question D2 asked, the answer is no. Neither the claim-only prior nor the agents' reading of the whole patent and file wrapper picked the court's side more often than the plain-meaning rule. That matches the pilot, where all three also tied.

## What would show this reading wrong

- A registered test on construction disputes alone, on new cases, in which a forecast beats the rule by the margin seen here (about 5 percentage points). With 118 terms that margin falls short of significance; a simulation puts 80% power, with Holm's correction for two forecasts, at about 300 to 400 such terms.
- Courts outside the Texas districts. The test split has 2 Northern District of California cases and no others outside Texas, so the result says little about other courts.
- A label error that favors plain meaning. Both labels rest on the same extracted ruling text; the eight-term hand check found none, but eight terms cannot rule out a small bias.
