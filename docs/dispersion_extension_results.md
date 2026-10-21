# Dispersion study, Part L extended: results

2026-10-21. A development run, not registered. It repeats Part L of `docs/dispersion_pilot.md` on two new sets of cases, with the pilot's prompts, agents and analysis. Michael chose the sets on 2026-10-21.

- **Held-out.** D2's 44 held-out cases, whose statements the pipeline had already extracted: 127 new patents, mostly E.D. Tex. and W.D. Tex. Their orders all predate the training cutoff. Reading them here spends them as an out-of-sample test of closeness.
- **Extension.** 20 cases from RECAP whose joint statement or chart is free: 18 D. Del. cases from any date and 2 cases whose statements were filed after the cutoff (E.D. Tex. and W.D. Tex.). `find-pilot --section extension` (configs/dispersion_extension.yaml) qualifies a case on its statement alone. One more D. Del. case (Apple v. Masimo) failed extraction, because its statement runs past one request. 42 new patents.

A patent read in two sets keeps its earliest set's terms, so 9 patents count once. In all, 3,138 terms on 219 patents: 1,026 disputed, 255 agreed and 1,857 unflagged. The new sets took about 2,300 Max-plan requests over two five-hour windows and raised the weekly meter from 8% to 31%, with no extra usage.

Commands: `contest-pilot` on each set, `memory_probe.py` on each, then `combined_analysis.py` (in the shared folder's `analysis/dispersion/`). Its output is `combined_output.txt`, and its per-term table is `exports/pilot_per_term_v2.csv`.

**Result.** The closeness result replicates on new cases. Within a patent, disputed terms read as closer calls than unflagged phrases: AUC 0.80 [0.77, 0.83] on the 169 new patents, against 0.79 on the pilot. They also read as more exposed to indefiniteness or § 112(f): 0.79 [0.76, 0.83] on the new patents, against 0.73 on the pilot. Spread and the framing gap fail the reliability gate again. On the 8 patents whose statements came after the training cutoff, closeness gives 0.51 [0.40, 0.80]. That leaves the doubt the pilot raised unsettled.

## Reliability gate

Spearman ρ between the main agents (claude-a to claude-e) and the second set (claude-f to claude-j), term by term; the gate is 0.5.

| Set | Terms (patents) | Mean P(owner) | Mean P(plain) | Mean P(invalid) | Spread, logit | Spread, probability | Gap between framings |
|---|---|---|---|---|---|---|---|
| Pilot | 150 (12) | 0.99 | 0.99 | 0.99 | 0.34 | 0.36 | 0.19 |
| Held-out | 514 (33) | 0.98 | 0.99 | 0.99 | 0.42 | 0.49 | 0.09 |
| Extension | 187 (12) | 0.98 | 0.99 | 0.98 | 0.46 | 0.43 | 0.08 |
| All | 851 (57) | 0.98 | 0.99 | 0.99 | 0.42 | 0.46 | 0.13 |

Spread and gap still fail. Spread comes closer to the gate on more terms, but the agents' disagreement remains mostly noise.

## Which terms get litigated

Within-patent AUC, disputed against unflagged, with 95% intervals that resample patents. "Patents" counts patents with both kinds of term. The length column is the baseline: longer terms are disputed more often.

| Group | Patents | Disputed / agreed / unflagged | Closeness | P(indefinite or § 112(f)) | Length | Median P(owner wins): disputed / agreed / unflagged |
|---|---|---|---|---|---|---|
| **Pooled** | 219 | 1026 / 255 / 1857 | **0.80** [0.77, 0.83] | **0.78** [0.75, 0.81] | 0.67 | 0.58 / 0.61 / 0.72 |
| N.D. Cal. | 29 | 142 / 53 / 257 | 0.74 [0.63, 0.87] | 0.72 [0.65, 0.80] | 0.67 | 0.58 / 0.65 / 0.71 |
| E.D. Tex. | 67 | 358 / 99 / 641 | 0.82 [0.77, 0.86] | 0.79 [0.74, 0.84] | 0.68 | 0.61 / 0.64 / 0.73 |
| W.D. Tex. | 82 | 304 / 48 / 537 | 0.75 [0.70, 0.80] | 0.75 [0.69, 0.82] | 0.70 | 0.56 / 0.53 / 0.69 |
| D. Del. | 42 | 223 / 65 / 432 | 0.85 [0.80, 0.88] | 0.82 [0.76, 0.87] | 0.65 | 0.56 / 0.61 / 0.72 |
| Pilot | 50 | 206 / 105 / 382 | 0.79 [0.70, 0.86] | 0.73 [0.67, 0.80] | 0.63 | 0.58 / 0.62 / 0.72 |
| Held-out | 127 | 609 / 91 / 1066 | 0.78 [0.74, 0.82] | 0.78 [0.74, 0.82] | 0.70 | 0.59 / 0.61 / 0.72 |
| Extension | 42 | 211 / 59 / 409 | 0.85 [0.81, 0.89] | 0.82 [0.76, 0.87] | 0.64 | 0.56 / 0.62 / 0.72 |
| **New data** | 169 | 820 / 150 / 1475 | **0.80** [0.77, 0.83] | **0.79** [0.76, 0.83] | 0.68 | 0.58 / 0.61 / 0.72 |

A patent asserted in two districts counts in both. W.D. Tex., where closeness failed on the pilot's 8 patents (0.51), gives 0.75 on 82. The pilot's W.D. Tex. figure was noise. The model's memory does not explain the result: dropping every term that overlaps one the model recalled without the patent's text leaves the pooled AUC at 0.80.

## After the training cutoff

| Group | Patents | Disputed / agreed / unflagged | Closeness | P(indefinite or § 112(f)) | Median P(owner wins) |
|---|---|---|---|---|---|
| Post-cutoff, pooled | 8 | 40 / 39 / 60 | 0.51 [0.40, 0.80] | 0.54 [0.48, 0.73] | 0.61 / 0.58 / 0.65 |
| N.D. Cal. (1 case) | 2 | 20 / 36 / 24 | 0.37 [0.34, 0.42] | 0.47 [0.42, 0.50] | 0.65 / 0.61 / 0.59 |
| E.D. Tex. | 5 | 17 / 12 / 38 | 0.81 [0.66, 0.91] | 0.68 [0.51, 0.87] | 0.57 / 0.69 / 0.68 |
| W.D. Tex. | 2 | 4 / 1 / 8 | 0.62 [0.50, 0.75] | 0.69 [0.62, 0.75] | 0.69 / 0.53 / 0.68 |
| Pre-cutoff, pooled | 211 | 986 / 216 / 1797 | 0.81 [0.78, 0.84] | 0.79 [0.76, 0.82] | 0.58 / 0.62 / 0.72 |

One N.D. Cal. case (cand-5:25-cv-00860, 2 patents) pulls the post-cutoff figure down. Without it, the other six patents, all in Texas, give 0.76 (18 disputed terms), close to the pre-cutoff figure. Eight patents from four cases cannot separate a cutoff effect from one unusual case. The 26 post-cutoff documents listed in `data/extension/post_cutoff_statements.csv` (at most $78 on PACER) would roughly double this set.

## Reading

Closeness predicts which terms parties name, in all four districts and on 169 patents the measure was not chosen on. The new data were read with fixed prompts and analysis, so they test the pilot's finding, though without registration. Disagreement among the agents still predicts nothing, because it does not reproduce.

## What would show this reading wrong

- Post-cutoff statements in which disputed terms read no closer than unflagged ones. The 8 patents so far split: one N.D. Cal. case against, the Texas cases for.
- A segmentation artifact: the segmenter may favor generic phrases that read as plain meaning, which would make unflagged phrases look one-sided for reasons unrelated to litigation. Length explains part of the effect (AUC 0.67), but not most of it.
- Implicit memory: the probe asks the model what it remembers, which misses recall it cannot report.
