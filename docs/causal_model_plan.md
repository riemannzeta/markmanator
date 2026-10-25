# Testing a causal model of claim-term disputes

Drafted 2026-10-25, after Task B and its follow-ups (`docs/absent_terms.md`). Michael asked on
2026-10-25 for a plan that tests the working causal model arrow by arrow. This plan revises the
rest of `docs/next_steps_2026-10-22.md`: Task C stays, reframed as a test of two arrows, and
D3 (Task A) is rebuilt around the model's predictions. Nothing is registered until Michael
merges a D3 that draws on it. `docs/plan.md` is unchanged; this plan can be folded into it once
the stages settle.

**Revised 2026-10-25, after Stages 0 and 1.** Stage 0 (`docs/stage0_results.md`, PR #22) and
Stage 1 (`docs/agreed_terms.md`, PR #21) have run. Michael approved Stage 0's five proposed
changes; Stage 1's implications are folded in beside them. The Stage 0 and Stage 1 sections keep
their predictions as first written, each with a line giving its outcome. The model, the arrow
table, the rivals, Stage 2, Stage 3 and the cost table carry the revisions, summarized here:

1. **P1 and P2 move to the naming outcome.** Both scores are stated for named (disputed or
   agreed) against unflagged, net of log length and of each other, the outcome arrows 3 and 5
   describe. T0 shows both survive that framing (closeness 2.78 [2.34, 3.38], validity exposure
   1.86 [1.64, 2.15] per SD). Disputed-against-unflagged AUCs stay as secondary reports, for
   comparison with the dispersion study.
2. **Arrow 2 is redrawn.** Mentions do not act through closeness (T6: share mediated −0.06
   [−0.18, 0.05]), so M → U leaves the model and M → N enters directly, perhaps standing for a
   centrality the proxies miss. X → U stays: closeness carries 38% [15%, 71%] of the explicit-link
   effect.
3. **P5 (a regex definition) is dropped.** The plan's regex does not measure definitions (T7: OR
   1.13 [0.77, 1.67]; about 1 marked sentence in 25 defines the span itself). Testing X on fresh
   data needs the `mismatch-spans` agents, which makes it model-read, so it moves from Stage 3a
   to 3b.
4. **Disputes split by type where the arrows differ.** Validity exposure predicts validity
   disputes (indefiniteness, § 112(f)) and not construction disputes (T4: 5.64 against 1.10);
   closeness predicts both, construction disputes more (4.00 against 1.78). P2 names naming, and
   a secondary prediction names the split. A third of disputes (32%) are validity disputes, and
   validity exposure separates them from unflagged phrases with AUC 0.92; Phase 5, which
   forecasts construction rulings, should take that into account.
5. **K reads as centrality, not stakes.** Uses in unasserted claims carry the claim-use effect
   (T5: 1.53 [1.30, 1.82] against 1.09 [0.80, 1.50] for asserted claims). Stage 3c's kappa test of
   stakes is unchanged.

From Stage 1: X → D and the IPR stakes proxy's S → D both fail their tests, and agreements rest
mostly on nothing in the intrinsic record (68%). The IPR petition proxy instead predicts naming,
even for petitions filed before the first joint filing (7.70 [3.49, 21.34], post hoc). It enters
as a model-free measure of N (variable I below) and as a proposed secondary prediction, which
awaits Michael's call. Stage 0 also found that closeness separates disputed from agreed terms
(1.82 [1.24, 2.62], post hoc) and that nonce words raise dispute odds net of both scores (4.9
[1.9, 12.7]); both enter as secondary predictions.

## The model

Sixteen variables describe a claim term within one patent. Two are latent.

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
| T | Dispute type, given disputed | validity (defendant says indefinite or invokes § 112(f)) or construction, coded from the defendant's proposal (T4) | yes |
| I | Named in an IPR petition | the span appears in the claim construction section of a petition on the same patent (Task C) | yes, where petitions exist |
| W | Nonce word | the span holds "module", "unit", "mechanism", "element" or "logic" (T3) | yes |

The arrows, and what supports each now:

| # | Arrow | Claim | Evidence now | Status |
| --- | --- | --- | --- | --- |
| 1 | C → M, C → X, C → K | central terms get described, defined and claimed more | T1: title, abstract and independent-claim proxies predict M and K; the first-claim proxy runs the other way, likely a sampling artifact | supported for 3 of 4 proxies, development |
| 2a | M → N | mentioned terms get named, by a path other than closeness | gradient survives the centrality proxies (T1: 15+ mentions 6.07 [4.15, 8.91] on naming) and closeness (T6); description mentions carry more than summary mentions (T2, narrowly) | supported, mechanism unknown |
| 2b | X → U | stated definitions make the call close | closeness carries 38% [15%, 71%] of the explicit-link effect (T6) | supported, post hoc |
| ~~2~~ | ~~M → U~~ | ~~mentions make the call close~~ | T6: share mediated −0.06 [−0.18, 0.05] | **removed** |
| 3 | U → N | close calls get named | T0: 2.78 [2.34, 3.38] per SD, net of length and V; AUC 0.80 on 169 new patents (disputed vs unflagged); survives lexical markers (T3) | supported, pre-cutoff only |
| 3b | U → D | close calls, once named, stay disputed | T0: 1.82 [1.24, 2.62] disputed vs agreed, 87 patents | supported, post hoc |
| 4 | C → K → N | terms the drafter repeats across the claims get named | follow-up 2, net of mentions; T5: unasserted-claim uses carry it | supported, post hoc |
| 5 | V → N | invalidity targets get named | T0: 1.86 [1.64, 2.15] per SD, net of length and U; runs through validity disputes (T4: 5.64 against 1.10) | supported, pre-cutoff only |
| 5b | V ↛ D | validity exposure does not decide whether a named term stays disputed | T0: 1.16 [0.88, 1.68] disputed vs agreed | supported (the arrow is absent), post hoc |
| 6 | V → L → A | invalidity targets run long; long phrases rarely recur verbatim | the 7+ word row; median 5 words disputed against 3 | supported, descriptive |
| 7 | A ↛ N | absence adds nothing once length is held | OR 0.49 [0.37, 0.64]; nothing added to closeness | supported (the arrow is absent) |
| 8 | C → N, S → N, S → D | central terms and high-stakes terms get named and fought over | S → D: IPR proxy 1.29 [0.56, 2.83] (Task C); C → N untested directly | S → D not supported; rest hypothesis |
| 8b | I → N | terms an IPR petition construes get named | Task C: 7.70 [3.49, 21.34] for petitions filed before the first joint filing, 28 patents | supported, post hoc |
| 9 | N → D → R | what is named and disputed reaches a ruling | by construction of the data | structural |
| 10 | G → R | courts follow defaults and earlier constructions more than the specification | D2: nothing beat "pick plain meaning"; rebuild: passage evidence at chance; Freeman following Gilstrap; Task C: 68% of agreements rest on nothing in the intrinsic record | supported, development |
| 11 | X ↛ D | the record does not sort named terms into agreed and disputed | Task C: availability 0.95 [0.58, 1.52]; definitions alone 0.56 [0.14, 1.69], 29 terms | supported (the arrow is absent), development |
| 12 | W → V, W → N | nonce words invite § 112(f) attacks, and get named beyond what V captures | T3: 4.9 [1.9, 12.7] net of U, V and length; most disputed nonce spans are validity disputes | supported, post hoc |

Every supported arrow above rests on data the project has already read. None has met a test it
could fail on fresh data. Stage 0 tested arrows 1 to 5 on that data and Stage 1 tested 8 and
X → D; the arrows marked post hoc were found, not predicted.

## Rivals the model must beat

- **R1, lexical vagueness.** Closeness only detects words that sound contestable (terms of
  degree, "configured to", nonce words such as "module"). The specification's content does no
  work. *Stage 0:* rejected as an account of closeness on development data (T3: closeness keeps
  99% of its log odds ratio with markers in; AUC 0.786 among unmarked spans). Nonce words carry a
  separate effect (arrow 12).
- **R2, stakes alone.** Parties name what bears on the accused product. Mentions, definitions and
  claim uses predict naming only because central terms also carry stakes (C → S, not drawn).
  *Stages 0 and 1:* the centrality proxies leave the mention gradient intact (T1), and asserted
  claims do not carry the claim-use effect (T5). The IPR petition result (8b) fits R2 as well as
  the model, since the accused infringer usually files the petition. Stage 3c remains the test.
- **R3, echo.** The agents remember the litigation, so closeness and validity exposure restate
  the outcome. The memory screen removed recalled terms without changing the result, but only
  post-cutoff cases rule this out. *Stage 0:* T0 and T6 hold without the recalled terms; R3 is
  still open, and only Stage 3b answers it.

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

**Done 2026-10-25** (`docs/stage0_results.md`, PR #22). T0, T1, T3 and T4 passed; T6 failed for
the mention gradient (the link part passed) and T7 failed. T2 held on its point estimate, and T5
chose neither reading as stated. The predictions below stand as first written.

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

**Done 2026-10-25** (`docs/agreed_terms.md`, PR #21). Both predictions failed: the record does not
separate agreed from disputed terms, and the IPR proxy does not raise disputed against agreed
(1.29 [0.56, 2.83]). The proxy predicts naming instead (arrow 8b). The predictions below stand as
first written.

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

- **Primary family (Holm).** All three on naming: named (disputed or agreed) against unflagged,
  conditional logit stratified by patent, log length in. P1, closeness (arrow 3): odds ratio per
  SD above 1, net of validity exposure. P2, validity exposure (arrow 5): odds ratio per SD above
  1, net of closeness. P3, mention gradient (arrow 2a): odds ratio for 15+ mentions above 1, net
  of length and claim uses. Within-patent AUCs, named and disputed against unflagged, are
  reported beside P1 and P2 for comparison with the dispersion study.
- **Secondary.** P4, absence (arrow 7): odds ratio net of length below 1, reported against the
  brief's original prediction above 1. P5, dispute type (arrows 3 and 5, T4): validity exposure's
  log odds ratio is larger for validity disputes than for construction disputes, and closeness's
  is larger for construction disputes, each against unflagged phrases. P6, the court writes its
  own construction, as in the brief. P7, closeness among named terms (arrow 3b): odds ratio above
  1 for disputed against agreed. P8, nonce words (arrow 12): odds ratio above 1 net of both
  scores and length. P9, IPR petition naming (arrow 8b; Michael chose to include it on 2026-10-25):
  odds ratio above 1 for named against unflagged, counting only petitions filed before the
  statement.
- **Dropped.** The regex definition (old P5): T7 showed it does not measure definitions.
- **Conditions from Stage 0, now settled.** T3 passed, so P1 stays primary; T1 passed, so P3
  stays.
- **Power.** Simulate interval widths at 25, 40 and 60 patents for P1 to P3 from the pre-cutoff
  per-patent effects, on the naming outcome, and state the minimum sample in D3. P5 and P7 need
  the type split and the agreed tier, which have fewer units, so state their power separately.

This answers Task B's open question on P4 by keeping it as a secondary prediction in its
observed direction. Michael's choice on P4 still governs.

## Stage 3: fresh data

**3a, model-free arm (arrows 2a, 4, 6, 7, 8b, 12; P3, P4, P8, P9).** Mentions, claim uses,
absence, length, nonce words, IPR petition naming and the centrality proxies need no model, so
agent memory cannot inflate them. Regex definitions no longer belong here (T7).
Any unread pre-cutoff case with a free joint statement on RECAP will serve. Two parts still
touch a model: extracting the statement's terms (the extractor reads the statement, not the
ruling), and cutting unflagged phrases, which here comes from spaCy noun chunks instead of a
model. Target: 100 patents (D3 raised it from 60 for power), at least 60, found by `find-pilot` and counted before any statement is read.
Cost: one extraction request per statement on the Max plan.

**3b, model-read arm (arrows 2b, 3, 3b, 5; P1, P2, P5, P7).** Closeness, validity exposure and
the agents' explicit links (`markmanator mismatch-spans`, five agents per span) on post-cutoff
statements only: the 26 listed documents (at most $78, after Michael approves) plus any found
before D3's collection date. Minimum 25 patents. This arm alone answers R3.

**3c, stakes (arrow 8).** The model says the specification sets which terms are contestable and
the accused product sets which of those get named. It predicts that when one patent is asserted
in several cases with separate statements, the cases name overlapping but different terms:
agreement (kappa on spans) clearly above 0 and clearly below 1. R2 predicts kappa near 0; a
specification-only model predicts near 1. Our set has only 2 such patents, so this arm samples
serially asserted patents (common in E.D. Tex. and W.D. Tex.), at least 20 with two or more
statements. T5 read claim uses as centrality rather than stakes, which leaves this arm as the
model's only direct test of stakes. *Falsifier:* kappa's interval sits within 0.15 of either end.

## Stage 4: rulings (arrow 10)

On post-cutoff terms that reach an order, the model predicts two results. Specification-based
forecasts do no better than the plain-meaning rule, as in D2. Where another court has already
construed the same term in the same patent family, the ruling follows that construction more
often than the plain-meaning rule picks the winner (one-sided McNemar). *Falsifier:* earlier
constructions do no better than the rule.

## Order and cost

| Stage | Tests | Data | Model time | Money |
| --- | --- | --- | --- | --- |
| 0 | T0–T7 (done) | 219 patents already read | none | none |
| 1 | Task C (done) | 255 agreed terms, their patents | 1,642 requests | none |
| 2 | D3 drafted and merged | none new | power simulations only | none |
| 3a | P3, P4, P8, P9 | about 60 new pre-cutoff patents | extraction only | none |
| 3b | P1, P2, P5, P7 | post-cutoff statements | roughly 1,000 requests, plus explicit links (estimate) | up to $78, with approval |
| 3c | stakes | 20+ serially asserted patents | extraction, contest | none if free on RECAP |
| 4 | rulings | post-cutoff orders as they arrive | small | none |

Stages 0 and 1 ran in parallel. Each stage ends with a report under `docs/` and a PR. Stage 2 (drafting D3) starts on Michael's word.

## What the model leaves out

Prosecution history (disclaimer, estoppel) enters only through Task C's P basis, and the
doctrine of equivalents not at all. Both bear on which terms matter to the accused product, so
they belong under S. A later version of the model should give them their own nodes once a
measure exists. IPR petitions now enter as a measure of N (variable I), not of S, since Task C
found they predict naming and not dispute.
