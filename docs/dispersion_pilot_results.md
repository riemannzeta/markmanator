# Dispersion pilot: results

2026-10-21. These results come from Part L of `docs/dispersion_pilot.md`, run on the pilot cases (the development set), and from a reading of the Federal Circuit opinions in our cases. Nothing here was registered.

The commands and scripts are these:

- `markmanator contest-pilot --config configs/rebuild.yaml --data data/pilot --scoring data/pilot/rebuild_plain --prosecution data/pilot/prosecution/passages.parquet --out data/pilot/contest`
- `contest_analysis.py`, `contest_checks.py` and `memory_probe.py`, all in the project's shared folder under `analysis/dispersion/`. Their outputs sit beside them.

**Result.** Spread in model readings does not predict which terms parties litigate. Neither does the gap between the owner's and the accused infringer's framings. Neither measure is a stable property of a term. A second set of agents reproduced them at ρ = 0.19 to 0.36, below the 0.5 gate, and neither adds anything to a baseline of cheap features. The agents' *mean* reading does predict litigation, and it reproduces at ρ = 0.99. Within a patent, the terms parties disputed read as closer calls than phrases nobody named in the same claims (AUC 0.79) and as more exposed to indefiniteness or § 112(f) (AUC 0.73). The effect holds beyond the baseline. The model does not appear to remember which terms were disputed. Terms the parties flagged and then agreed on read as contested as the disputed ones, so the text predicts which terms parties *name*, not which ones they end up fighting over. The Federal Circuit affirmed every construction it reviewed in our cases, so those cases cannot test the reversal half.

## What ran

- **Terms.** 693 terms on 50 patents: 206 disputed in some pilot case, 105 agreed, and 382 unflagged phrases, sampled two per disputed term from the same asserted claims after one segmentation request per claim. Another 111 named terms sat on patents the pilot never scored, so they were left out.
- **Readings.** Agents claude-a through claude-e read each patent whole, with its file-wrapper passages. They rated its shuffled terms twice, once as the owner's counsel and once as the accused infringer's: P(the owner's reading wins), P(plain meaning), and P(indefinite or § 112(f)). None of them knew which terms had been disputed. Agents claude-f through claude-j reread 12 patents (150 terms) for the reliability gate. A memory probe then asked about each patent's litigation without showing its text.
- **Cost.** 737 Max-plan requests: 67 segmentations, 620 readings and 50 probes. The run took the five-hour window to 40% and the weekly window to 7%, and used no extra usage.

## Reliability gate

Each measure was compared, term by term, between the main agents and the second set (Spearman ρ, 150 terms on 12 patents):

| Measure | ρ | Gate (0.5) |
|---|---|---|
| Mean P(owner's reading) | 0.99 | Pass |
| Mean P(plain meaning) | 0.99 | Pass |
| Mean P(indefinite or § 112(f)) | 0.99 | Pass |
| Spread across agents, logit scale | 0.34 | Fail |
| Spread across agents, probability scale | 0.36 | Fail |
| Spread of P(plain meaning) | 0.33 | Fail |
| Gap, owner's framing minus accused's | 0.19 | Fail |

The agents round heavily: 8,430 readings used 48 distinct values of P(owner's reading). Five agents agree closely on a term's average, and the small disagreements among them are mostly rounding. The owner and accused framings barely move the answers, so the model does not act out divergent expectations.

## Which terms get litigated

Each AUC below compares disputed terms with unflagged phrases on the same patent and resamples patents for the 95% interval. Above 0.5 means disputed terms score higher.

| Measure | AUC | Gain over the baseline (nats per term) |
|---|---|---|
| Closeness of P(owner's reading) to even | **0.79** [0.70, 0.86] | +0.093 [+0.049, +0.134] |
| P(owner's reading) | 0.18 [0.12, 0.26] | +0.110 [+0.061, +0.151] |
| P(plain meaning) | 0.17 [0.11, 0.25] | +0.131 [+0.076, +0.178] |
| P(indefinite or § 112(f)) | **0.73** [0.66, 0.80] | +0.050 [+0.024, +0.076] |
| Spread, probability scale | 0.54 [0.46, 0.63] | +0.001 [−0.008, +0.009] |
| Gap between framings | 0.58 [0.48, 0.65] | +0.004 [−0.006, +0.012] |
| *Baseline: length in words* | 0.63 | — |
| *Baseline: functional or nonce word* | 0.56 | — |

The gain column is the improvement in leave-one-patent-out log score when the measure joins a logistic baseline. The baseline uses length, nonce words, terms of degree, and how often the term appears in the specification and claims. Added after the mean readings, spread and gap make the log score slightly worse.

In plain numbers, the agents gave an unflagged phrase a median 0.73 chance that the owner's reading would win. They gave a disputed term 0.58, and an agreed term 0.62.

**Checks on the closeness result.**

- *Length.* The effect holds among short terms (1 to 3 words: AUC 0.83; 3 to 5 words: 0.84). It is weaker among terms of six words or more (0.68).
- *Party formatting.* Terms copied from the statements sometimes carry brackets, slashes or ellipses, which could mark them as litigated. Dropping every such term leaves the AUC at 0.77 [0.67, 0.85].
- *Construction and validity disputes.* Construction disputes alone give a closeness AUC of 0.79. Indefiniteness and § 112(f) disputes alone give 0.80 for closeness and 0.91 for P(indefinite or § 112(f)).
- *Memory.* Without the patent's text, the model said it remembered litigation over 16 of the 50 patents and named terms for 6. Those terms matched 13 of the 206 disputed terms and 8 of the 382 unflagged phrases. The closeness AUC is 0.79 both on the patents it remembers and on the 34 it does not, and 0.79 after dropping every recalled term. Explicit recall does not drive the result.
- *Post-cutoff cases.* On the two cases decided after the training cutoff (4 patents), the AUC is 0.44 [0.36, 0.72], against 0.84 on the rest. Four patents are too few to read much into. The doubt it raises is the one a registered test on new cases must settle.

**Agreed terms.** Terms the parties named and then agreed on read like disputed ones (closeness AUC, disputed against agreed, 0.58 [0.45, 0.74]). Disputed terms stand out only on indefiniteness risk (0.64 [0.59, 0.74]). The text marks a term as contestable. Whether the parties fight over it or settle it turns on something the patent does not show, most likely what the term is worth against the accused product.

**Outcomes.** On the 92 disputed terms with a ruling, the blind reading barely predicts who won. P(owner's reading) gives an AUC of 0.57 for "the plaintiff won," and closeness gives 0.45. That matches D2: the model reads disputed terms as close, and close calls are what it cannot call.

## Which constructions the Federal Circuit reverses

Six of our 64 cases reached the Federal Circuit. Their opinions review eight constructions from our orders. The Federal Circuit affirmed all eight and reversed none:

- Augme v. Yahoo: "server hostname," "embedded," "means for assembling" (indefinite), and claim 7's ingest-server step (not indefinite).
- Apple v. Samsung, 2012 case: "means for transmission" and "configured to synchronize."
- Apple v. Samsung, 2011 case: "substantially centered."
- PersonalWeb: "authorization" and "unauthorized or unlicensed," through the judgment of non-infringement that rested on them.

Netflix v. Rovi and Cisco v. Arista ended in one-line affirmances (Rule 36) that do not say what was reviewed. Three of the affirmed terms have readings. The one the agents split on most of all 672 disputed terms, PersonalWeb's "authorization," was affirmed. With no reversals, these cases cannot test the reversal half. The term-by-term table and the opinion texts are in `analysis/dispersion/federal_circuit.md`. The 2021 PersonalWeb opinion (No. 20-1566) is missing from CourtListener and could not be fetched here, so its row rests on the 2023 opinion's account of it.

## Reading

**Dispersion.** On the hypothesis as Michael posed it, the answer is no for these readings. Disagreement among Opus agents, whether across samples or across partisan framings, is not a property of the term. A measure that does not reproduce cannot predict litigation, and it did not. The opposite claim, that litigated terms read as *less* dispersed, also finds no support (AUC 0.54). Readers that differ in a real way, such as different models or prompts built to disagree, might still produce a spread that reproduces. This instrument does not.

**Closeness and D2.** D2's selection explanation needed litigated terms to be close calls. On the pilot they are: parties fought over the terms the model reads as nearest even odds and most exposed to validity attacks. That supports the explanation's premise. It also accounts for D2's ceiling: selection leaves the hard cases.

## What would show this reading wrong

- A registered test on held-out cases, or better on cases whose statements were filed after the training cutoff, in which disputed terms read no closer than unflagged ones. The four post-cutoff patents point this way, weakly.
- A memory probe that catches implicit recall the explicit question missed. For example, the effect could shrink on patents whose litigation the public record barely covers.
- A segmentation artifact that the length and formatting checks miss. For example, the segmenter could favor generic nouns that any reader would call plain.
