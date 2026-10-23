# Absent terms: are claim terms missing from the specification disputed more often?

2026-10-23. Task B of `docs/next_steps_2026-10-22.md`. Development evidence, not registered. It reads only data that the pilot, held-out and extension runs had already read, and it spent no model time.

**Result.** No. Within a patent, a claim phrase that never appears verbatim in the specification is disputed *less* often than one of the same length that does: odds ratio 0.49 [0.37, 0.64], from a conditional logistic regression stratified by patent with 10,000 bootstrap resamples of patents. Without length, the ratio is 1.36 [1.09, 1.69], in the predicted direction, but only because disputed terms run longer and long phrases rarely recur verbatim. Once length enters, the effect reverses rather than vanishing. The reversal holds in each of the three sets, with exact spans only, with plurals folded, with length in bins, and without connective fragments. Absence also explains none of closeness's predictive gain. The terminology-mismatch mechanism, as Task B framed it, fails its test, and D3 should not carry P4 in the direction drafted.

## What was measured

The table `exports/pilot_per_term_v2.csv` holds 3,138 terms on 219 patents: 1,026 disputed, 255 agreed and 1,857 unflagged.

The parties' statements give disputed and agreed terms in their own words, with brackets, ellipses, slashes and paraphrase. Unflagged phrases come from the claim itself. To keep that difference from making named terms look absent, each term was first matched to its span in the claim text. The matcher takes the term's own claim first (the plan's claim, or the statement's claim numbers), then the patent's other asserted claims, then any claim. It looks for the normalized term word for word, and failing that for the window with the highest word overlap under `contest.overlaps` (Jaccard at least 0.5). Both measures then use the claim's own words, after `contest.normalize`, against the description and abstract, never the claims:

- `absent_exact`: the span never appears in the specification;
- `content_share`: the share of the span's content words (function words dropped) that appear in it.

| Tier | Exact span | Overlapping span | No span | Total |
|---|---|---|---|---|
| Disputed | 791 | 202 | 33 | 1,026 |
| Agreed | 174 | 60 | 21 | 255 |
| Unflagged | 1,855 | 2 | 0 | 1,857 |

The 54 named terms without a span are mostly not claim phrases at all: preambles ("Whether the preambles are limiting"), step order ("order of steps in all method claims"), whole claims ("The elements of claims 1, 12, 18, 23"), and slash lists of variants ("authorized / unauthorized / authorization"). They are left out of every test below; the script prints the full list.

## Main test

Disputed against unflagged, 2,850 terms with a span on 219 patents. Conditional logistic regression stratified by patent, exact likelihood; 95% intervals from 10,000 bootstrap resamples of patents.

| Model | Odds ratio, `absent_exact` | Odds ratio, log length |
|---|---|---|
| Absence alone | 1.36 [1.09, 1.69] | — |
| **Absence and log length (main)** | **0.49 [0.37, 0.64]** | 2.52 [2.19, 2.93] |

Length drives the reversal. Disputed spans have a median of 5 words against 3 for unflagged phrases, and the longer a phrase, the less likely it recurs verbatim anywhere. Within each length up to six words, disputed spans are absent less often than unflagged ones:

| Span length (words) | Disputed: n, share absent | Unflagged: n, share absent | Agreed: n, share absent |
|---|---|---|---|
| 1 | 103, 0.10 | 381, 0.12 | 43, 0.07 |
| 2 | 220, 0.24 | 428, 0.33 | 56, 0.21 |
| 3 | 112, 0.32 | 257, 0.48 | 30, 0.40 |
| 4 | 60, 0.60 | 198, 0.72 | 20, 0.35 |
| 5–6 | 78, 0.58 | 281, 0.66 | 11, 0.55 |
| 7 or more | 420, 0.83 | 312, 0.78 | 74, 0.76 |
| All | 993, 0.53 | 1,857, 0.47 | 234, 0.41 |

Only the longest bin runs the predicted way, and it holds mostly whole limitations (means-plus-function clauses and wherein clauses) that parties ask to construe as a unit.

## Secondary tests

| Comparison | Units (patents) | Odds ratio [95%] |
|---|---|---|
| Share of content words missing (1 − `content_share`), with log length | 2,847 (219) | 0.60 [0.32, 1.07] |
| Disputed against agreed: `absent_exact`, with log length | 679 (87) | 1.40 [0.70, 2.84] |
| `absent_exact` with log length and closeness | 2,850 (219) | 0.46 [0.34, 0.61]; closeness 14.4 [10.1, 21.2] |
| Closeness with log length, same units | 2,850 (219) | closeness 14.2 [10.0, 21.3] |

The content-word measure points the same way as the main test, but its interval includes 1. Agreed terms are too few to tell from disputed ones. Closeness's odds ratio barely moves when absence joins it (14.2 to 14.4).

**Leave-one-patent-out log score.** The baseline is log length, nonce words, terms of degree and the span's frequency in the claims, as in the pilot's analysis less its two specification features, which overlap absence. Gains are in nats per term, with intervals from 10,000 resamples of patents.

| Added | Gain [95%] |
|---|---|
| `absent_exact` over the baseline | +0.0030 [−0.0007, +0.0066] |
| Closeness over the baseline | +0.0832 [+0.0651, +0.1015] |
| Closeness over the baseline plus `absent_exact` | +0.0837 [+0.0653, +0.1011] |
| Change in closeness's gain when absence joins | +0.0005 [−0.0014, +0.0024] |

Within a patent, absent phrases read slightly closer to even odds (correlation +0.20), but absence explains none of closeness's gain.

## Robustness

Each row refits the main model (absence and log length) on a subset or a variant.

| Variant | Units (patents) | Odds ratio, absence [95%] |
|---|---|---|
| Exact spans only | 2,612 (212) | 0.46 [0.35, 0.61] |
| Plurals folded ("slices" reads as "slice") | 2,850 (219) | 0.49 [0.37, 0.65] |
| Length in six bins instead of log length | 2,850 (219) | 0.74 [0.57, 0.96] |
| Pilot set | 579 (50) | 0.56 [0.29, 1.04] |
| Held-out set | 1,661 (127) | 0.48 [0.34, 0.67] |
| Extension set | 610 (42) | 0.44 [0.21, 0.87] |
| Dropping terms the model recalled from memory | 2,811 (217) | 0.50 [0.37, 0.65] |
| Spans that start and end on a content word* | 2,556 (216) | 0.45 [0.33, 0.60] |
| Spans of one to six words* | 2,034 (200) | 0.54 [0.39, 0.73] |
| Both* | 1,852 (196) | 0.48 [0.35, 0.66] |

\* 2,000 resamples (`termhood_check.py`). These rows test whether the segmenter's connective fragments ("in response to", "further operative") drive the result. Such fragments are neither the specification's vocabulary nor anything a party would contest, so they could make absence look benign. Dropping them changes nothing.

## Descriptive: share absent by district and set

Raw shares, not adjusted for length. A patent asserted in two districts counts in both.

| District | Disputed | Agreed | Unflagged |
|---|---|---|---|
| N.D. Cal. | 0.48 (139) | 0.08 (49) | 0.49 (257) |
| E.D. Tex. | 0.60 (348) | 0.56 (97) | 0.54 (641) |
| W.D. Tex. | 0.48 (295) | 0.37 (43) | 0.40 (537) |
| D. Del. | 0.52 (212) | 0.40 (55) | 0.45 (432) |

| Set | Disputed | Agreed | Unflagged |
|---|---|---|---|
| Pilot | 0.47 | 0.29 | 0.45 |
| Held-out | 0.56 | 0.56 | 0.49 |
| Extension | 0.50 | 0.39 | 0.45 |

## Follow-ups (2026-10-23)

Michael asked on 2026-10-23 for three more checks. The first two spent no model time; the third took 1,095 Max-plan requests and no extra usage.

**1. Noun phrases only.** spaCy tagged each span in its claim. A span counts as a noun phrase when exactly one of its words takes its syntactic head from outside the span and that word is a noun: "authentication credential" and "plurality of frequencies" pass, "operable to evaluate" and "in response to" fail. About 52% of disputed and unflagged spans pass. The reversal holds among noun phrases and weakens outside them, so the segmenter's verb fragments do not produce it.

| Subset | Units (patents) | Odds ratio, absence [95%] |
|---|---|---|
| Noun phrases | 1,407 (186) | 0.46 [0.32, 0.67] |
| Base noun chunks only (stricter) | 950 (164) | 0.53 [0.34, 0.81] |
| Everything else | 1,214 (158) | 0.84 [0.55, 1.33] |

**2. Mention count.** Dispute odds rise with how often the specification uses a span word for word. The reference is an absent span; all models hold log length fixed.

| Mentions in the description and abstract | Odds ratio [95%] |
|---|---|
| 1 | 0.96 [0.65, 1.38] |
| 2–4 | 1.88 [1.31, 2.69] |
| 5–14 | 2.79 [1.85, 4.21] |
| 15 or more | 5.60 [3.72, 8.55] |

A single passing mention does no more than absence. Among spans the specification uses at all, each doubling of mentions multiplies the odds by about 1.3 (log mentions: 1.48 [1.30, 1.70]; noun phrases only, 1.40 [1.22, 1.64]). Counting paragraphs instead of mentions gives the same result. How often the claims themselves use the span also predicts disputes (1.63 [1.35, 2.02]), and with it in the model the mention effect shrinks to 1.23 [1.05, 1.44] but stays. So the specification's use of a term predicts a dispute beyond the term's weight in the claims.

**3. Terminology mismatch, flagged.** The new `markmanator mismatch-spans` command asked five agents (claude-a to claude-e, Opus 5.5) to read each patent and name, for every span, blind to its tier, up to three terms the specification uses for the same element in other words, and whether a passage explicitly equates them (prompt `spec_terms`, worded as in `generate_candidates`). `mismatch/detect.py` then flagged each eligible span (at most five words, not "means for" or "step for") whose most-named parallel term occurs at least five times as often in the description as the span itself. 2,115 spans were eligible; 394 of all spans were flagged.

| Eligible spans | Disputed | Agreed | Unflagged |
|---|---|---|---|
| Spans | 544 | 154 | 1,417 |
| Flagged as a mismatch | 18% | 19% | 19% |
| Flagged by 3 or more agents | 17% | 18% | 15% |
| Explicit link, 3 or more agents | 20% | 23% | 9% |

| Model, disputed vs unflagged, with log length | Units (patents) | Odds ratio [95%] |
|---|---|---|
| Mismatch flag | 1,868 (196) | 0.97 [0.72, 1.28] |
| Flag by 3 or more agents | 1,868 (196) | 1.21 [0.91, 1.59] |
| Flag, absent spans only | 505 (79) | 0.79 [0.48, 1.28] |
| Flag by 3 or more agents, noun phrases only | 1,144 (173) | 0.98 [0.69, 1.38] |
| Explicit link (3 or more agents) | 1,868 (196) | 2.82 [1.94, 4.08] |
| Explicit link, with absence in the model | 1,868 (196) | 2.53 [1.73, 3.67]; absence 0.59 [0.42, 0.83] |

A flagged mismatch does not predict a dispute, even among absent spans, where the mechanism should bite hardest. The flag is noisy: reading a 30-span sample of flags, I judged about 16 plausible mismatches ("switching device" for the specification's "switch module", "closed state" for "closed position"); the rest are abbreviations, reference numerals or loose associations ("pixel" for "electrode"). Counting only flags that three or more agents agree on leaves the result unchanged. What does predict a dispute is the reverse of a hidden mismatch: a passage that *explicitly* ties the claim phrase to a specification term, as a definition or a stated equivalence. Explicit links are post hoc and rest on the agents' reading of "explicit," so they need a fresh test before anyone relies on them.

## What the result means, and what would show it wrong

The brief named two ways the mechanism could fail: an interval including 1, or an effect that vanishes once length enters. The effect does worse than vanish: it reverses, and the reversal is about as strong as the raw effect was. Parties fight over the specification's own vocabulary, not over words the specification never uses. One reading, chosen after seeing the data, is that a dispute needs intrinsic evidence on both sides. A phrase the specification describes gives the accused infringer embodiments to narrow it to and gives the owner broad passages to cite. A phrase the specification never uses gives neither side much to argue from, so it goes to plain meaning without a fight. That fits the selection account (litigated terms are close calls) and the closeness result. The follow-ups support it: dispute odds rise with the number of mentions, and roughly treble where a passage explicitly defines or equates the term. Both tests came after the main result, so they need fresh cases before they count as confirmation.

Three limits bear on how far the result reaches:

1. **Absence is necessary for a terminology mismatch, not sufficient.** The plan's mechanism needs a parallel term that the specification uses far more often than the claim term. The main test measured only the first half, and the statement extractor's `mismatch_flag` is false on all 1,962 extracted terms. Follow-up 3 measured the second half with `mismatch/detect.py`: flagged mismatches are disputed no more often than other spans (0.97 [0.72, 1.28]), though the flag is noisy.
2. **Verbatim matching misses paraphrase in both directions.** A claim phrase can be "absent" because the specification inflects it or reorders its words. Folding plurals changed nothing, and the content-word measure points the same way, so inflection does not explain the reversal.
3. **Unflagged phrases come from a model's segmentation of each claim.** If the segmenter favors phrases unlike the specification's language, the comparison tilts. Restricting to spans with content-word edges, to short spans, or to noun phrases (follow-up 1) left the ratio between 0.45 and 0.54.

**Evidence that would overturn the reversal:** a reversal confined to one district or one plaintiff's patents (it held in all three sets, but districts were not fit separately); or post-cutoff cases where absent phrases of a given length are disputed at least as often as present ones.

## For Task A (deviation D3)

The brief made P4 conditional on Task B's support. Task B does not support P4 as drafted ("terms absent from the specification are disputed more often"), so D3 should drop it. The reverse direction has strong development support, replicated in three sets, and D3 could register it instead: "within a patent and holding length fixed, terms present in the specification are disputed more often." Adding it would put four predictions under the Holm correction instead of three, which costs P1 some power on a test set of perhaps 25 patents. The cleaner choice is to leave P4 out of the Holm family and report the reverse direction on the post-cutoff cases as a descriptive check. The mention-count gradient and the explicit-link effect could be reported the same way.

## Files

In the shared folder's `analysis/absent/`:

- `absent_terms.py`: the span match, measures, all models, the leave-one-patent-out check and the tables. Usage: `python absent_terms.py DATA_DIR EXPORT_CSV OUT_DIR`. About an hour on four cores at 10,000 resamples; `BOOT=200` runs it in under a minute. Its exact conditional likelihood matches `statsmodels`' `ConditionalLogit` on the main model to five decimals.
- `termhood_check.py`: the three content-word and length robustness rows.
- `absent_output.txt`, `termhood_output.txt`: the printed results above.
- `absent_terms.parquet`: one row per term, with its span, match type, `absent_exact`, `absent_stem`, `content_share` and closeness.
- `followups.py`, `followups_output.txt`, `followups.parquet`: follow-ups 1 and 2 (needs `spacy` and `en_core_web_sm`; the script's docstring gives the command).
- `mismatch_analysis.py`, `mismatch_output.txt`, `mismatch_spans.parquet`: follow-up 3. The agents' reports and flags are in `data/absent/mismatch/` (from `markmanator --config configs/dispersion_extension.yaml mismatch-spans --units data/absent/spans.parquet`).
