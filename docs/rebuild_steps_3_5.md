# Rebuild steps 3 to 5: build, prior check and pilot rescore

2026-10-19. The analysis scripts (`compare.py`, `compare_plain.py`, `diagnose.py`, `prior_check.py`) and the data live in the project's shared folder under `analysis/rebuild/` and `data/pilot/rebuild*`; the commands that produced the data are `rebuild-pilot` with `configs/rebuild.yaml` (first rescore), `--reversed-priors` (step 4) and `configs/rebuild_plain.yaml` (second pass).

**Result.** The rebuilt scorer picks the court's side no better than its own prior or than always choosing the plaintiff. Passage evidence alone is at chance, which trips the rebuild plan's first falsifier. Giving plain-meaning proposals content did not change that. The prior check (step 4) passed.

## The run

141 terms, 50 patents, 13 of them long (ten agents). 1,760 Bayes factor requests in both orders, 1,760 prior requests, 315 channel requests, all on the Max plan; no extra usage. 48 priors (2.7%) came back with one candidate only and were dropped; every term keeps priors from at least five agents. Prosecution passages: 1,052 excerpts from 280 file-wrapper papers.

## Right picks between the two proposals

Terms where the court adopted one party's proposal. Two labels: the extractor's `adopted_from` (70 terms) and the coverage judges' verdict (56 terms).

| | Bayesian, extractor | Phillips, extractor | Bayesian, judges | Phillips, judges |
|---|---|---|---|---|
| Phase 2 as stored | 36 | 35 | 31 | 31 |
| Rebuild | 36 | 35 | 32 | 32 |
| Rebuild, every example counted | 36 | 36 | 31 | 33 |
| Rebuild, no prosecution passages | 39 | 35 | 35 | 32 |
| Rebuild prior alone | 41 | | 33 | |
| Always the plaintiff | 38 | | 30 | |
| Evidence alone, no prior (Phillips λ) | | 31 | | 27 |

With 70 terms, one standard error is about 4 picks, so no row differs from another by more than chance explains. The rebuild matches Phase 2 and trails its own prior.

## What each change did

- Counting each example once changed 7 Phillips picks and moved the count by one, either way.
- Prosecution passages changed 14 Phillips picks and left the Phillips count where it was under both labels; under the Bayesian regime they cost 3 picks under each label.
- The rebuild changed 37 of 141 Phillips picks from Phase 2, with no net gain.
- "Some other construction": median Phillips share 0.19 where the court chose neither proposal (22 terms), 0.12 where it chose one. The prior alone gives 0.23 and 0.16. The direction is right.

## Why: the passages do not predict the court

The passage evidence alone picks the court's side on 31 of 70 terms (extractor) and 27 of 56 (judges), no better than a coin. No channel does better alone: definitions 15 of 34, disclaimers 10 of 24, prosecution 25 of 51, embodiments 35 of 70. Strong evidence (|log odds| above 2 nats) does a little better, 14 of 26 and 13 of 21.

51 of the 70 terms pit a "plain and ordinary meaning" proposal against a specific construction. Courts chose the plain-meaning side on 27 of them; the passages favored it on only 22. A proposal that states no content gives a passage nothing to match, so a passage that describes the disputed feature reads as support for the side that names the feature. Under Phillips, a court does not import a feature from the specification without a definition or a disclaimer.

## What would show this reading wrong

- Rescoring with the plain-meaning proposals given content (what the claim's words cover without the specification) still leaves the evidence at chance.
- The evidence picks no better on the 19 terms with two substantive proposals once more cases add terms; today it gets 9 of 19 (extractor) and 7 of 12 (judges), too few to tell.
- The labels themselves: extractor and judges agree on 53 of 70 terms. Label noise lowers every row alike, so it cannot explain why the evidence trails the prior.

## Step 4: the prior check passes

Reversing each agent's candidate listing (1,760 priors; 53 named one candidate only and were dropped) moved the proposals' log-odds by a median 0.063 nats per term, under the plan's 0.22-nat bar, and by more than 0.5 nats on no term. The candidate shown first gains 0.021 nats [0.010, 0.031] over the one shown last: real, and too small to matter. Forward and reversed probabilities correlate at 0.94 (plaintiff), 0.92 (defendant) and 0.83 ("some other construction"). Five terms' prior picks flip. "Some other construction" takes a larger prior share where the court chose neither proposal (median 0.23) than where it chose one (0.16), as the plan required. The stated prior stays.

## Step 5, second pass: plain meaning with content

2026-10-19. 105 of 141 terms had a plain-meaning proposal; each got content from the term's feature list ("on the disputed features, …: the plain side's position"), the O2 Micro form Michael chose. Every Bayes factor prompt also gained the rule that a broader construction covers the narrower one's examples. The priors keep the parties' words, so the prior is unchanged. 1,760 Bayes factors, mostly on the plan's windows. 48 one-candidate priors dropped, as before.

| Right picks, Phillips | Extractor (70) | Judges (56) |
|---|---|---|
| Phase 2 as stored | 35 | 31 |
| First rescore | 35 | 32 |
| Plain meaning with content | 37 | 33 |
| Prior alone (Bayesian column) | 41 | 33 |
| Always the plaintiff | 38 | 30 |
| Evidence alone, first rescore | 32 | 28 |
| Evidence alone, plain meaning with content | 33 | 26 |

(Evidence alone here is the Phillips posterior under a flat prior, with the configuration's own λ; the 31 and 27 above used approximate λ.)

The fix changed 6 of 141 Phillips picks and gained 2, within one standard error. On the 50 terms with one plain-meaning proposal, evidence alone still picks the court's side on 22 and the plain side on 22, exactly as before. Per term, the mean log Bayes factor correlates 0.98 (Spearman) with the first rescore on plain-meaning terms and 0.96 on the others: the content barely moved what agents said the passages show.

**Reading.** The leading hypothesis fails: contentless plain-meaning proposals do not explain why the passages do not predict the court. The plan's first falsifier stands. The passage evidence, as these agents measure it, carries no information about which side the court adopts on this pilot.

**What would show this reading wrong.**

- The feature-list content was too weak to test the hypothesis: agents read "the plain side says: no limitation" as no content at all. A hand reading of the terms where the evidence and the court disagree would show this.
- Label noise hides real skill. The extractor and judges agree on 53 of 70 terms, and evidence alone stays at chance under both labels.
- The pilot is too small. 70 terms give a standard error of about 4 picks; a scorer at 60% would show 42 right picks, and the evidence shows 33.

## The holistic test

`rebuild-pilot --holistic` asks each of five agents, after it reads every passage the Bayes factor requests show, for the probability that the court adopts each proposal or "some other construction" (`prompts/holistic.md`). On the pilot (141 terms, 705 requests; 4 answers named one option and were dropped):

| Right picks between the proposals | Extractor (70) | Judges (56) |
|---|---|---|
| Holistic, whole patent | 41 | 33 |
| Prior, claim alone | 41 | 33 |
| Always the plain-meaning side (else plaintiff) | 41 | 32 |
| Always the plaintiff | 38 | 30 |
| Rebuild, Phillips (plain meaning with content) | 37 | 33 |

The holistic agents and the prior pick the same side on 62 of the 70 terms, and each is right on 4 of the 8 others. Both choose plain meaning on most plain-meaning terms (44 and 47 of 50). Their mean log score for the court's side, between the two proposals, is −0.731 and −0.687, against −0.693 for a coin.

Reading the whole patent adds nothing to reading the claim, and no forecaster beats the rule "pick plain meaning" on the pilot. Read by hand, the terms on which the passages contradicted the court most show agents reading each passage in the right direction. The courts followed earlier constructions, demanded a clear disavowal before narrowing, and read one background sentence differently for different terms. One explanation is selection (Priest and Klein): terms reach a ruling when the public evidence leaves them close. The pilot's 70 terms cannot tell a 60% forecaster from 50% with confidence; the held-out cases can.
