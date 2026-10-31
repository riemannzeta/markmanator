# Stage 3: D3's fresh arms

Run 2026-10-25 under D3 and D4 (`docs/preregistration.md`). Every test below was fixed on main before
its arm's first statement was read. Results: `analysis/stage3/results/` (JSON and full logs).

## Summary

Closeness predicts which terms parties name on litigation the scoring model cannot remember. On 34
post-cutoff patents (arm 3b), each standard deviation of closeness multiplies the odds that a claim
phrase is named by 2.80 [2.01, 4.14], against 2.96 in development, and closeness separates named
terms from unflagged phrases with a within-patent AUC of 0.76 [0.70, 0.82]. The memory probe recalled
no term on any of these patents. R3, the echo hypothesis, predicted that the effect would vanish
here; it did not. The dispersion study's weak post-cutoff AUC of 0.51 on 8 patents was noise.

The other two primary predictions do not pass Holm. Validity exposure points the predicted way on arm
3b (1.45 [0.97, 2.37], p 0.036, against a Holm bound of 0.025), and the 15+ mentions band does on
arm 3a (1.67 [0.80, 3.41], p 0.088). Both intervals include 1, so neither is contradicted; both are
*not shown*.

## Primary family (Holm at 0.05)

| # | Arm | Fresh estimate (odds ratio, 95% interval) | One-sided p | Holm bound | Result | Development |
| --- | --- | --- | --- | --- | --- | --- |
| P1 closeness | 3b | 2.80 [2.01, 4.14] | 0.0001 | 0.0167 | passes | 2.96 |
| P2 validity exposure | 3b | 1.45 [0.97, 2.37] | 0.0356 | 0.0250 | not shown | 1.89 |
| P3 15+ mentions | 3a | 1.67 [0.80, 3.41] | 0.0878 | 0.0500 | not shown | 3.26 |

## Secondary predictions (one-sided 0.05, uncorrected)

| # | Arm | Fresh estimate | One-sided p | Result | Development |
| --- | --- | --- | --- | --- | --- |
| P4 absence (predicted < 1) | 3a | 0.86 [0.53, 1.33] | 0.246 | not shown | 0.49 |
| P5 dispute type | 3b | V +2.89 [+1.78, n.e.]; U +0.00 [n.e., +1.57] | V 0.0004; U 0.630 | fails (V passes, U does not) | V +1.61, U +0.79 |
| P6 P(other) on rulings | 3b | runs on 2027-06-30 | | pending | AUC 0.73 |
| P7 closeness, disputed against agreed | 3b | 1.82 [0.95, 6.79] | 0.033 | passes | 2.11 |
| P8a nonce word | 3a | 3.50 [1.65, 9.01] | 0.0005 | passes | 7.88 |
| P8b nonce word, net of U and V | 3b | not estimable | 0.862 | not shown | 4.44 |
| P9 IPR petition naming | 3a (26 patents) | 3.64 [1.27, 8.09] | 0.010 | passes | 7.70 |
| P10 stakes kappa | 3c (19 patents, D5) | 0.38 [0.16, 0.57] | | interval passes, but one patent below D3's minimum of 20, so not shown as registered (`docs/stage3c_results.md`) | none |

"n.e." marks an interval bound that runs off to infinity, because some resamples separate the
outcomes. P7's 95% interval touches 0.95 while its one-sided p is 0.033: the test is one-sided at 5%,
the interval two-sided at 5%.

P8b cannot be estimated. None of arm 3b's 100 disputed terms contains a nonce word (2 of 33 agreed
terms and 4 of 216 unflagged phrases do), so the coefficient rests on six units.

## Reported beside the tests

- **Within-patent AUCs, arm 3b** (development, from the dispersion study: closeness 0.80).
  Closeness: 0.76 [0.70, 0.82] for named and 0.78 [0.72, 0.85] for disputed terms against unflagged
  phrases. Validity exposure: 0.72 [0.67, 0.76] and 0.74 [0.70, 0.79].
- **Memory probe.** It recalled no term on arm 3b's 34 patents, so the tests with recalled units
  restored equal the main tests.
- **Arm 3a's tests on arm 3b.** P3 3.39 [1.19, 8.22] (p 0.013); P4 0.66 [0.32, 1.34] (p 0.12);
  P8a not estimable, for the reason given under P8b.
- **Noun-chunk sensitivity, arm 3a.** Keeping only unflagged phrases that lie in a base noun chunk
  (80 patents) erases all three effects: P3 0.88 [0.33, 2.23], P4 1.20 [0.62, 2.34], P8a 0.94
  [0.32, 3.87]. Nonce words and frequent mentions mark noun phrases. Against clausal phrases such as
  "responsive to determining", any noun phrase looks more likely to be named, so P8a's pass may
  measure phrase type more than a nonce word's pull.
- **D4's software-only estimates, arm 3b** (8 patents). P1 2.06 (interval unbounded above, p 0.14);
  P2 3.40 [1.58, n.e.] (p 0.003); P7 could not run, because no software patent has both a disputed
  and an agreed term. Eight patents cannot show whether the fields diverge.

## The arms

| | Arm 3a (model-free) | Arm 3b (post-cutoff) |
| --- | --- | --- |
| Cases admitted / with a planned term | 42 / 32 | 15 / 15 |
| Patents that count (D3, change 2) | 89 (target 100, minimum 60) | 34 (minimum 25) |
| Units: disputed, agreed, unflagged | 316, 49, 609 | 100, 33, 216 |
| Districts of planned cases | W.D. Tex. 15, E.D. Tex. 10, D. Del. 4, N.D. Cal. 3 | E.D. Tex. 7, D. Del. 6, W.D. Tex. 2 |
| Fields | software only (D3) | every field (D4): 20 in section H, 6 in G, 8 elsewhere |

- Arm 3a's searches ran out at 42 cases holding 96 software patents, short of the 130 the finder
  sought, so the test ran on the 89 that counted. At that size P3 had about 0.98 power at its
  development size and 0.57 at half (D3's power table, interpolated).
- One arm 3a statement (ded-1:22-cv-01377) exceeded the extraction prompt's length and dropped out,
  as its companion case did in development.
- Named terms on no planned patent leave the tests: 184 on arm 3a and 18 on arm 3b. They include the
  terms of cases with no planned term and terms the extractor could not tie to one patent.
- Model use ran on the Max plan: 146 segmentation requests for arm 3a, and 463 segmentation and
  reading requests, 34 memory probes and 170 link-vote requests for arm 3b. No extra usage was spent.

## Reading the results

1. **The echo hypothesis fails.** Closeness predicts naming as strongly on post-cutoff litigation as
   on development cases, so the development effect is not the scoring model remembering which terms
   were litigated. The model can still know each patent's text, which the measure means to use.
2. **Validity exposure and mentions point the right way but fall short.** P2's fresh estimate is
   about three-fifths of its development size on the log scale, and P3's is under half. With 34 and 89
   patents, both could be real effects the arms lacked power to show, or development effects that
   ran high.
3. **Absence does not replicate.** Task B's finding that absent terms are named less often (0.49)
   gives 0.86 on fresh software patents, and its sign flips under the noun-chunk sensitivity.
4. **P5 splits.** Validity disputes load on validity exposure as predicted (V +2.89), but closeness
   loads no more on construction disputes than on validity disputes. Arrow 5's split holds for V only.
5. **Petitions predict naming on fresh patents.** A term named in an earlier IPR petition's claim
   construction section is about 3.6 times as likely to be named, half the development estimate.

## What would overturn the main result

- **Leakage around the cutoff.** Arm 3b's statements postdate the training cutoff, but all 34 of its
  patents were granted before the cutoff, 31 of them before mid-2023, and some may have been litigated
  before. The probe catches only
  recall the model reports. A probe that asked about earlier cases on each patent, or a fresh arm
  restricted to patents first asserted after the cutoff, would test this.
- **Field.** Arm 3b is mostly electrical (section H). If closeness worked differently on software
  patents, the 8 software patents could not show it; their P1 estimate (2.06) is imprecise.
- **Sampling of unflagged phrases.** The noun-chunk sensitivity shows that arm 3a's model-free effects
  depend on which phrases serve as the comparison. P1 was not run under that sensitivity (D3 does not
  call for it); running it would show whether closeness, too, partly measures phrase type.

## Deviations during the run

- **2026-10-25, after arm 3b was read.** `d3_test.py` stopped at D4's software-only P7, whose subset
  had no patent with both outcomes, before writing its JSON. A guard now reports such a test as not
  run. It changes no estimate that ran; every other test's output is identical to the first run's.
- **Storage.** The shared folder refused new directories (I/O error) from about 22:20Z, so arm 3b's
  measures, the arm 3a PTAB survey and these results were built in local copies and archived to
  `backups/stage3_local_2026-10-25.tar.gz` in the shared folder. The inputs and code are unchanged.
