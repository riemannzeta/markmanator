# Why courts depart from the plain-meaning rule: results

Run 2026-11-05 under `docs/rule_departures_plan.md` (commit 07aa951). Michael asked whether anyone had studied why courts did not follow the rule "pick the plain-meaning proposal, else the plaintiff's" on the terms where it failed. This file answers him. Every case was read before, for D2 or the pilot, so every finding here is development evidence: it can suggest a registered test but cannot confirm one.

## Short answer

When a court turns down a plain-meaning proposal, it usually reads the specification and finds the narrower meaning there. The specification as a whole carried 32% of the misses, the claim language 19%, and an express definition 8%. Express definitions separate misses from hits most sharply: courts relied on one in 12% of misses and in no hit. Earlier constructions, the pilot's leading explanation, carried only 3% of misses and appeared among hits about half as often as among misses, a gap too small to tell from chance. Clear disavowal, the other half of the pilot's reading, never carried a term. Courts narrowed through ordinary reading of the specification instead.

Two cautions travel with that answer. The comparison of misses with hits mostly compares orders that narrow a term with orders that keep its plain meaning, so a ground that justifies narrowing will appear more often among misses almost by construction. And the share of misses varies more by court than by ground: N.D. Cal. departed on 52% of its one-sided terms, E.D. Tex. on 26%, W.D. Tex. on 9%.

## What was coded

| | Held-out | Pilot | Total |
|---|---|---|---|
| One-sided terms | 241 | 72 | 313 |
| Misses (all drawn) | 33 | 32 | 65 |
| Hits (random, seed 20261105) | 33 | 32 | 65 |
| Left out: scanned order, no text layer | 1 hit | 1 miss | 2 |
| Coded with three judges | 65 | 63 | 128 |

Three judges (Opus 5.5, effort medium, through the Max plan) coded each term independently. They saw the term, both proposals in an order shuffled per judge and term, the extracted ruling, the district and the judge, and the order's text. They did not see which side the rule picked or whether it missed. A ground counts when two of three judges list it.

### Deviation from the plan: the whole order replaced the excerpt

The plan gave each judge the longest run of consecutive pages that mention the term. That excerpt missed the court's discussion on many terms. After the first pass, 35 of 128 terms had "other" as the primary ground, mostly because the judges said the excerpt held only the summary table or the wrong term's discussion. Every term was then re-coded with the whole order, capped at 160,000 characters. Eight terms from two long orders reached the cap; the judges' majority confirmed the label on all eight. The re-read changed the majority primary ground on 27% of terms. All results below use the whole-order codes; the excerpt codes are kept in `codes.parquet` for comparison. The scheme, prompts, judges and analyses did not change.

The two terms left out (txwd-6:20-cv-00487#t35 and txed-2:22-md-03042#t16) come from orders with under 500 characters of text on the term. One is the scanned Taasera opinion (txed-2:22-md-03042) that the plan named; the other order is scanned too.

## 1. Label check

The judges' majority reading of the order agrees with the study's label on 121 of 128 terms.

| | Confirms label | Contradicts | Court chose neither proposal |
|---|---|---|---|
| Misses (64) | 59 | 3 | 2 |
| Hits (64) | 62 | 0 | 2 |

Label errors explain few misses: at most 5 of 64 (8%), and only 3 (5%) where the order shows the other side won. The analyses below use the 59 confirmed misses and 62 confirmed hits.

## 2. What carried the misses

Primary ground among the 59 confirmed misses, with Wilson 95% intervals:

| Primary ground | Misses | Share | 95% interval |
|---|---|---|---|
| Specification as a whole, short of disavowal | 19 | 32% | [22%, 45%] |
| Claim language | 11 | 19% | [11%, 30%] |
| No stated reasons (table-only order) | 6 | 10% | [5%, 20%] |
| Express definition | 5 | 8% | [4%, 18%] |
| Prosecution disclaimer | 4 | 7% | [3%, 16%] |
| Indefiniteness or § 112(f) | 4 | 7% | [3%, 16%] |
| Concession at the hearing | 3 | 5% | [2%, 14%] |
| Jury clarity | 3 | 5% | [2%, 14%] |
| Earlier construction | 2 | 3% | [1%, 12%] |
| Extrinsic evidence | 1 | 2% | [0%, 9%] |
| Other prosecution statements | 1 | 2% | [0%, 9%] |
| Clear disavowal | 0 | 0% | [0%, 6%] |

The six "no stated reasons" terms are all Judge Albright's: his orders often give the construction in a table and say nothing more. The judges coded them as `other`.

The two sets differ. Held-out misses lean on the specification (13 of 31), and the pilot's lean on claim language (9 of 28). All four indefiniteness misses and all six table-only misses are held-out; both earlier-construction misses are pilot (Judge Seeborg following *Juniper* and *Cisco* in *Finjan v. Palo Alto Networks*).

Most misses take one shape. In 44 of the 59, one side offered plain meaning and the court adopted the other side's narrower reading; in 15, neither or both sides offered plain meaning and the court took the defendant's proposal. The court narrowed the term beyond its plain meaning in 34 misses (58%) and in 4 hits (6%).

Two orders show the common patterns. In *UCT v. LG* (E.D. Tex.), Judge Gilstrap construed "synchronization primitive" by a definition in the specification: "Here, the specification clearly and explicitly defines the disputed term… Accordingly, the Court adopts LGL's construction." In the Netlist case, he held that the patentee "structurally distinguished 'stacked DRAM circuits' from 'stacked array dies' to obtain the patent," and construed "array die" to exclude DRAM.

## 3. Misses beside hits

Share of terms relying on each ground (two of three judges), 59 confirmed misses beside 62 confirmed hits. These comparisons are post hoc, and with eleven of them, one p below 0.05 would be expected by chance about half the time.

| Ground relied on | Misses | Hits | Odds ratio (Haldane) | Fisher p |
|---|---|---|---|---|
| Express definition | 7 (12%) | 0 (0%) | 17.9 | 0.005 |
| Specification as a whole | 35 (59%) | 25 (40%) | 2.1 | 0.046 |
| Prosecution disclaimer | 5 (8%) | 1 (2%) | 4.1 | 0.11 |
| Concession | 14 (24%) | 8 (13%) | 2.0 | 0.16 |
| Earlier construction | 11 (19%) | 6 (10%) | 2.1 | 0.20 |
| Other prosecution statements | 5 (8%) | 3 (5%) | 1.7 | 0.48 |
| Extrinsic evidence | 8 (14%) | 6 (10%) | 1.4 | 0.58 |
| Indefiniteness or § 112(f) | 4 (7%) | 3 (5%) | 1.4 | 0.71 |
| Jury clarity | 8 (14%) | 9 (15%) | 0.9 | 1.00 |
| Claim language | 26 (44%) | 33 (53%) | 0.7 | 0.37 |
| Other | 8 (14%) | 22 (35%) | 0.3 | 0.006 |

Hits carry more "other" because they include more table-only orders (15 hits, 9 misses; every one Judge Albright's) and because the scheme had no category for "the term's ordinary meaning suffices" (see the hand check).

What the losing side argued tells a second story. Defendants who urged the specification as a whole lost on 25 hits (40%); courts turned that argument down more often than any other. An argument from an express definition or a prosecution disclaimer appeared less often but won more often:

| Argument raised (relied on or rejected) | Terms | Court departed from the rule | Weighted for sampling |
|---|---|---|---|
| Express definition | 15 | 10 (67%) | 62% |
| Prosecution disclaimer | 15 | 7 (47%) | 42% |
| Earlier construction | 21 | 13 (62%) | 34% |
| Specification as a whole | 74 | 40 (54%) | 30% |
| Any term (base rate) | | | 20% |

The sample takes every miss but only a fraction of hits, so the last column weights each hit by its set's sampling ratio (6.5 held-out, 1.25 pilot) to estimate the rate among all one-sided terms. With 15 terms an argument, each of these rates has an interval roughly ±25 points wide.

## 4. Courts and judges

Miss rate across every one-sided term in both sets (313 terms):

| District | Terms | Misses | Rate |
|---|---|---|---|
| N.D. Cal. | 29 | 15 | 52% |
| E.D. Tex. | 142 | 37 | 26% |
| W.D. Tex. | 142 | 13 | 9% |

Judge Gilstrap departed on 33 of 129 terms (26%), Judge Albright on 12 of 133 (9%), and Judge Freeman on 6 of 9. The W.D. Tex. figure reflects Judge Albright's practice: 25 of his 31 sampled terms came from orders that state no reasons, and those orders mostly give plain meaning. Misses cluster by case less than the pilot suggested: 35 of 48 cases have one, and the five cases with the most misses hold 22 of 65.

## 5. Agreement and checks

- Fleiss kappa on primary ground: 0.88. All three judges agree on 86% of terms; two or more on every term.
- Per-ground kappa (relied on): 0.76 to 1.00 for every ground the judges used. Clear disavowal has no kappa because no majority ever chose it.
- Quote check: 95% of 384 judge quotes appear in the order (first 60 letters, punctuation ignored).
- Hand check of 20 random terms, read directly against the order: the side adopted matches on all 20; the primary ground matches on 18. One mismatch is a scheme gap: the court gave the term its ordinary meaning and explained why, and no category fits that reason, so the judges chose `claim_language` or `other`. The other could not be checked because the Taasera order's discussion is scanned.

## The pilot's reading, against its falsifiers

The pilot read misses as driven by earlier constructions and a high, district-dependent bar of clear disavowal. The plan fixed three ways that reading fails.

| Falsifier | Result | Verdict |
|---|---|---|
| Earlier constructions in under 15% of misses, or as often among hits | Relied on in 19% of misses, 10% of hits (p = 0.20); primary in 3% | Not tripped as written, but the reading is weak: earlier constructions are a secondary ground, not the driver |
| Misses scatter, no ground above a quarter | Specification as a whole carries 32% [22%, 45%] | Not tripped, though the interval reaches below 25% |
| Most misses are label errors | 3 to 5 of 64 | Not tripped |

The disavowal half of the reading fares worse than the falsifiers show. Courts never rested a term on clear disavowal. They narrowed by reading the specification as a whole, short of disavowal, and by express definitions. The district half survives: N.D. Cal. departs five times as often as W.D. Tex.

## What would overturn this reading

- On fresh orders, express definitions appear as often among plain-meaning wins as among departures.
- Coding with a scheme that names "ordinary meaning suffices" moves many hits out of `other` and into `spec_context`, closing the 59% to 40% gap.
- A blind human coder disagrees with the judges' primary ground on more than a quarter of terms.
- The district gap shrinks once table-only orders are set aside, which would make it a fact about how judges write orders rather than how they decide.

## A registered test this suggests

The strongest lead is the express definition: an argument from one turned a plain-meaning win into a departure about three times the base rate. A test could fix, before any order is read, a reader of the specification and the parties' briefs that flags whether either side quotes a definitional sentence for the term (a party's quotation, not a regex: Stage 0's regex measure of definitions, T7, failed). The prediction: flagged terms depart from the plain-meaning rule more often than unflagged ones, with prosecution-disclaimer arguments as a second predictor. Fresh orders would come from the Phase 5 corpus or D. Del., which this study did not touch.

## Files

- Scripts: `analysis/departures/build_sample.py`, `full_orders.py`, `code_grounds.py`, `analyze.py`
- Data, in `/mnt/project-files/markmanator/analysis/departures/`: `sample.parquet`, `sample_full.parquet`, `codes.parquet` (excerpt pass), `codes_full.parquet` (used), `term_codes.parquet`, `analyze_output.txt`, `responses.tar.gz` (cached model responses)
- Model use: 768 judge calls (two passes of 384), all on the Max plan; no extra usage.
