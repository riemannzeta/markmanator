# Testing a causal model of claim-term disputes

Drafted 2026-10-25, after Task B and its follow-ups (`docs/absent_terms.md`). Michael asked on
2026-10-25 for a plan that tests the working causal model arrow by arrow. This plan revises the
rest of `docs/next_steps_2026-10-22.md`: Task C stays, reframed as a test of two arrows, and
D3 (Task A) is rebuilt around the model's predictions. Nothing here has been run, and nothing
is registered until Michael merges a D3 that draws on it. `docs/plan.md` is unchanged; this
plan can be folded into it once the stages settle.

## The model

Thirteen variables describe a claim term within one patent. Two are latent.

| Symbol | Variable | Measure now | Observed? |
| --- | --- | --- | --- |
| C | Centrality to the invention | proxies only (Stage 0, T1) | latent |
| M | Mentions in the specification | count of the span in the description (Task B follow-up 2) | yes |
| X | Stated definition or equivalence | 3+ of 5 agents report an explicit link (follow-up 3); a regex version in T7 | yes |
| K | Uses across the claims | count of claims containing the span | yes |
| U | Closeness of the call | dispersion study's closeness, from P(owner wins) | yes, model-read |
| V | Validity exposure | P(indefinite or § 112(f)) from the dispersion agents | yes, model-read |
| L | Length | words in the span | yes |
| A | Absent from the specification | `absent_exact` | yes |
| S | Stakes for the accused product | none yet | latent |
| N | Named by a party | disputed or agreed, against unflagged | yes |
| D | Disputed, given named | disputed against agreed | yes |
| R | Court's ruling | side adopted (D2 labels) | yes |
| G | Court defaults and earlier constructions | earlier rulings on the same term; the plain-meaning rule | partly |

The arrows, and what supports each now:

| # | Arrow | Claim | Evidence now | Status |
| --- | --- | --- | --- | --- |
| 1 | C → M, C → X, C → K | central terms get described, defined and claimed more | none | hypothesis |
| 2 | M → U, X → U | text to argue from makes the call close | none; mentions and closeness both predict N | hypothesis |
| 3 | U → N | close calls get named | AUC 0.80 [0.77, 0.83], 169 new patents; 0.74–0.85 by district | supported, pre-cutoff only |
| 4 | K → N | terms used in many claims get named | follow-up 2, net of mentions | supported, post hoc |
| 5 | V → N | invalidity targets get named | AUC 0.79 [0.76, 0.83], 169 new patents | supported, pre-cutoff only |
| 6 | V → L → A | invalidity targets run long; long phrases rarely recur verbatim | the 7+ word row; median 5 words disputed against 3 | supported, descriptive |
| 7 | A ↛ N | absence adds nothing once length is held | OR 0.49 [0.37, 0.64]; nothing added to closeness | supported (the arrow is absent) |
| 8 | C → N, S → N, S → D | central terms and high-stakes terms get named and fought over | none | hypothesis |
| 9 | N → D → R | what is named and disputed reaches a ruling | by construction of the data | structural |
| 10 | G → R | courts follow defaults and earlier constructions more than the specification | D2: nothing beat "pick plain meaning"; rebuild: passage evidence at chance; Freeman following Gilstrap | supported, development |

Every supported arrow above rests on data the project has already read. None has met a test it
could fail on fresh data.

## Rivals the model must beat

- **R1, lexical vagueness.** Closeness only detects words that sound contestable (terms of
  degree, "configured to", nonce words such as "module"). The specification's content does no
  work.
- **R2, stakes alone.** Parties name what bears on the accused product. Mentions, definitions and
  claim uses predict naming only because central terms also carry stakes (C → S, not drawn).
- **R3, echo.** The agents remember the litigation, so closeness and validity exposure restate
  the outcome. The memory screen removed recalled terms without changing the result, but only
  post-cutoff cases rule this out.

## Ground rules

- Each test below states its prediction and its falsifier now, before it runs. The commit that
  adds this file fixes them.
- The 219 patents already read give development evidence only. Confirmatory tests use fresh data
  under D3 (Stage 3).
- Unless a test says otherwise: conditional logit stratified by patent, log length always in,
  95% intervals from 10,000 patent resamples, the Task B code (`analysis/absent/absent_terms.py`).
- Holm correction within each stage's family. Development stages report all results, not only
  those that pass.
- Spending follows the project rule: Max plan limits first, then prepaid credits, nothing beyond
  without asking. Any PACER purchase needs Michael's approval first.

## Stage 0: model-free tests on the 219 patents

No model time. Each test adds a measure computed from the grant text or the statements already
extracted.

**T0, the dispersion result restated (arrows 3, 5, and N against D).** The dispersion study
reported closeness (AUC 0.80) beside length (0.67), not net of it, and compared disputed terms
with unflagged ones, which mixes two arrows: being named, and being disputed once named. Refit
closeness and validity exposure jointly with log length, once for named (disputed or agreed)
against unflagged and once for disputed against agreed. The model predicts both scores keep a
clear effect on naming net of length; it predicts nothing yet for disputed against agreed.
*Falsifier:* either score's odds ratio on naming has an interval that includes 1 once length
enters. T0 runs first, because D3's P1 and P2 depend on it.

**T1, centrality as a confounder (arrows 1, 8).** Proxies for C: the span (or its head noun)
appears in the title, in the abstract, in the first independent claim; the number of
independent claims that use it. Prediction: the proxies predict M and K (arrow 1), and the
mention gradient survives them, keeping at least two thirds of its log odds ratio for 15+
mentions. R2 predicts the gradient collapses. *Falsifier:* the 15+ mentions odds ratio falls
below 2 or its interval reaches 1 once the proxies enter.

**T2, where the mentions sit (arrow 2).** Split M into detailed-description mentions and
summary, background and abstract mentions. Fuel for argument predicts the detailed description
carries the effect, because embodiments supply narrowing arguments. Centrality predicts the
summary carries as much. *Falsifier for the fuel reading:* the summary coefficient matches or
exceeds the description coefficient.

**T3, lexical rival (R1 against arrow 3).** Flag spans holding a term of degree
("substantially", "about", "approximately"), functional language ("configured to", "adapted to",
"operable to") or a nonce word ("module", "unit", "mechanism", "element", "logic"). Prediction:
closeness keeps a within-patent AUC of at least 0.70 among unmarked spans, and its odds ratio
keeps at least half its log value with the markers in. *Falsifier:* either condition fails.

**T4, two routes to naming (arrows 3, 5).** Code each disputed term's dispute type from the
defendant's proposal in the extracted statements: validity (proposal says indefinite, or invokes
§ 112(f) or "means-plus-function") or construction (any other proposal). A regex does the coding,
with a hand check of 50 terms. Prediction: V separates validity disputes from unflagged spans
better than it separates construction disputes; U does the reverse; M and X predict construction
disputes and not validity disputes. *Falsifier:* the type-by-score interactions have intervals
that include 0 for both U and V.

**T5, claim uses: stakes or centrality (arrows 4, 8).** Split K into uses in asserted claims and
uses in unasserted claims. Stakes predicts asserted uses carry the effect; centrality predicts
equal effects. Either answer refines the model; this test chooses between two readings of K and
cannot sink it.

**T6, mediation through closeness (arrow 2).** Add U to the mention model and to the
explicit-link model. Prediction: the mention gradient and the link effect each shrink by at least
a fifth of their log odds ratio (the share mediated, with its bootstrap interval). *Falsifier:*
the interval for the share mediated includes 0, which leaves M and X acting through some other
path, such as stakes. This test uses model-read U, so it runs once with and once without the
terms the memory probe recalled.

**T7, a model-free definition measure (arrow 2).** Mark spans that share a sentence with
"as used herein", "means", "refers to", "is defined as" or "the term" (Task C's pattern). Hand
check 50 against the agents' explicit links. Prediction: the regex measure raises naming net of
length and mentions, as the agents' links did (OR 2.82, post hoc). *Falsifier:* its interval
includes 1. If it passes, Stage 3 can test X without a model.

Family for Holm: T0, T1, T3, T4, T6, T7. T2 and T5 choose between readings and stay outside it.

## Stage 1: Task C, reframed (arrows 8 and X → D)

Task C runs as the brief describes it, with two additions. First, the model draws X into N
(definitions invite naming) and asks what X does after naming. The agents' links already hint
at a small negative arrow into D: agreed terms 23%, disputed 20%. Task C's selection reading
predicts a clear one: definitions and prosecution statements settle named terms, so D and P bases
among agreed terms exceed the availability of definitions and prosecution statements for
disputed terms. Second, a term-level stakes proxy enters: whether the term appears in an IPR
petition's claim construction section on the same patent (`analysis/ipr`), where petitions exist.
The model predicts that appearing there raises disputed against agreed. *Falsifier:* the IPR
coefficient's interval includes 1. Cost: about 800 Max-plan requests, as in the brief.

## Stage 2: register D3 around the model

D3 keeps the brief's form (status, reason, what was seen, changes, thresholds, limits) and its
fixed items (prompts, agents, sampling rule, memory screen, closeness and AUC code by hash). The
predictions change to follow the arrows:

- **Primary family (Holm).** P1, closeness (arrow 3): within-patent AUC above 0.5. P2, validity
  exposure (arrow 5): within-patent AUC above 0.5. P3, mention gradient (M → N net of length and
  claim uses): odds ratio for 15+ mentions above 1.
- **Secondary.** P4, absence (arrow 7): odds ratio net of length below 1, reported against the
  brief's original prediction above 1. P5, definition (T7's regex measure): odds ratio above 1.
  P6, the court writes its own construction, as in the brief.
- **Conditional on Stage 0.** Any Stage 0 test that fails changes D3 before it is drafted: T3
  failing demotes P1; T1 failing replaces P3 with a centrality-proxy prediction.
- **Power.** Simulate interval widths at 25, 40 and 60 patents for P1 to P3 from the pre-cutoff
  per-patent effects, and state the minimum sample in D3.

This answers Task B's open question on P4 by keeping it as a secondary prediction in its
observed direction. Michael's choice on P4 still governs.

## Stage 3: fresh data

**3a, model-free arm (arrows 4, 6, 7; P3 to P5).** Mentions, regex definitions, claim uses,
absence, length and the centrality proxies need no model, so agent memory cannot inflate them.
Any unread pre-cutoff case with a free joint statement on RECAP will serve. Two parts still
touch a model: extracting the statement's terms (the extractor reads the statement, not the
ruling), and cutting unflagged phrases, which here comes from spaCy noun chunks instead of a
model. Target: 60 patents, found by `find-pilot` and counted before any statement is read.
Cost: one extraction request per statement on the Max plan.

**3b, model-read arm (arrows 3, 5; P1, P2).** Closeness and validity exposure on post-cutoff
statements only: the 26 listed documents (at most $78, after Michael approves) plus any found
before D3's collection date. Minimum 25 patents. This arm alone answers R3.

**3c, stakes (arrow 8).** The model says the specification sets which terms are contestable and
the accused product sets which of those get named. It predicts that when one patent is asserted
in several cases with separate statements, the cases name overlapping but different terms:
agreement (kappa on spans) clearly above 0 and clearly below 1. R2 predicts kappa near 0; a
specification-only model predicts near 1. Our set has only 2 such patents, so this arm samples
serially asserted patents (common in E.D. Tex. and W.D. Tex.), at least 20 with two or more
statements. *Falsifier:* kappa's interval sits within 0.15 of either end.

## Stage 4: rulings (arrow 10)

On post-cutoff terms that reach an order, the model predicts two results. Specification-based
forecasts do no better than the plain-meaning rule, as in D2. Where another court has already
construed the same term in the same patent family, the ruling follows that construction more
often than the plain-meaning rule picks the winner (one-sided McNemar). *Falsifier:* earlier
constructions do no better than the rule.

## Order and cost

| Stage | Tests | Data | Model time | Money |
| --- | --- | --- | --- | --- |
| 0 | T0–T7 | 219 patents already read | none | none |
| 1 | Task C | 255 agreed terms, their patents | about 800 requests | none |
| 2 | D3 drafted and merged | none new | power simulations only | none |
| 3a | P3–P5 | about 60 new pre-cutoff patents | extraction only | none |
| 3b | P1, P2 | post-cutoff statements | roughly 1,000 requests (estimate) | up to $78, with approval |
| 3c | stakes | 20+ serially asserted patents | extraction, contest | none if free on RECAP |
| 4 | rulings | post-cutoff orders as they arrive | small | none |

Stages 0 and 1 can run in parallel. Each stage ends with a report under `docs/` and a PR.

## What the model leaves out

Prosecution history (disclaimer, estoppel) enters only through Task C's P basis, and the
doctrine of equivalents not at all. Both bear on which terms matter to the accused product, so
they belong under S. A later version of the model should give them their own nodes once a
measure exists.
