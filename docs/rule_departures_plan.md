# Why courts depart from the plain-meaning rule: coding plan

Drafted 2026-11-05, before any order was read for this study. Michael asked (comment on the project summary, 2026-11-05) whether anyone had studied why courts did not follow the rule "pick the plain-meaning proposal, else the plaintiff's" on the terms where it failed. Nobody had. This file fixes the sample, the coding scheme and the analyses before the judges read anything. Every case here was already read for D2 or the pilot, so the results are development evidence: they can suggest features for a later registered test but cannot confirm one.

## Sample

Terms on which the court adopted one party's proposal, from two sets. Labels follow the Patent Quality export: the D2 coverage judges where they exist, and the extractor's `adopted_from` everywhere else.

- **Held-out** (`data/heldout`): calibration and test splits, judges' labels. 241 one-sided terms; the rule misses 33.
- **Pilot** (`data/pilot`): the 70 terms of the rebuild comparison, the coverage judges' label where it is one-sided and the extractor's otherwise. The rule misses about 29.

Every **miss** is coded. A random sample of **hits** of equal size is coded too, drawn with seed 20261105, stratified by set. A ground that appears as often among hits as among misses does not explain a departure.

Terms whose order has no text layer (the scanned Taasera opinion) are listed and left out.

## What the judges read

For each term: the claim term, both parties' proposals, the court's ruling as extracted, the district and judge, and the order's discussion of the term. The discussion is the longest run of consecutive pages that mention the term, capped at 8 pages and 40,000 characters. Judges do not see which side the rule picked or whether the rule missed.

## Coding scheme

Three judges (Opus 5.5, effort medium, as in Task C) code each term independently.

1. **side_adopted**: plaintiff, defendant, neither, or unclear, read from the order. It checks the label. A disagreement with the label is reported, and a term whose majority reading says the label is wrong moves group or leaves the analysis.
2. **narrowed**: did the court adopt a construction narrower than the term's plain meaning (yes, no, unclear)?
3. **grounds_relied**: every ground the court relied on for its construction, from this list:
   - `definition`: express definition or lexicography in the specification
   - `spec_disavowal`: clear disclaimer or disavowal in the specification, including "present invention" or "the invention is" statements treated as limiting
   - `spec_context`: the specification read as a whole, consistent usage, or the embodiments, short of a disavowal
   - `prosecution_disclaimer`: prosecution or IPR disclaimer, or an amendment to overcome art
   - `prosecution_other`: other prosecution or IPR statements, short of disclaimer
   - `claim_language`: the claim's own words, other claims, claim differentiation, antecedent basis or grammar
   - `prior_construction`: an earlier construction of the same or a related patent by a court or the Board
   - `extrinsic`: dictionaries, treatises, expert testimony or technical usage
   - `validity`: an indefiniteness or § 112(f) finding drove the ruling
   - `concession`: a party's concession, agreement or position at the hearing
   - `jury_clarity`: the court construed the term to resolve a scope dispute or help the jury (O2 Micro), with no further intrinsic ground
   - `other`
4. **primary_ground**: the one ground from the list that carried the decision.
5. **rejected**: grounds the losing side urged that the court considered and rejected, from the same list.
6. **quote**: up to 40 words from the order supporting the primary ground.

A ground counts for a term when at least two of three judges list it. The primary ground is the majority choice; a three-way split is reported as split. Claude hand-checks 20 terms drawn at random, reading the order directly.

## Analyses

1. Share of misses by primary ground, with Wilson 95% intervals, for each set and pooled.
2. For each ground, the share of misses and of hits relying on it, with an odds ratio and Fisher's exact p. With roughly 60 terms a group, only large differences show; any difference found here is post hoc.
3. Misses by district and judge, beside the held-out base rates.
4. Label errors among misses and hits.
5. Agreement between judges: Fleiss kappa on primary ground, and per-ground agreement.

## What would contradict the reading this study is meant to test

The working reading from the pilot (`analysis/rebuild/disagreements.md`) is that courts depart from plain meaning on earlier constructions and on a high, district-dependent bar of clear disavowal. That reading fails if:

- earlier constructions appear in few misses (under 15%) or as often among hits;
- misses spread across many grounds with no ground above a quarter, which favors the selection explanation (litigated terms are close calls, decided term by term);
- most misses turn out to be label errors.
