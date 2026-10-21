# Dispersion as a litigation signal

2026-10-20. Michael asked whether the project can test if dispersion in model readings predicts which claim terms parties litigate or which constructions the Federal Circuit reverses, and whether the data on hand support a pilot. This note answers both questions, reports a check run on readings already on hand, and proposes a pilot. Nothing here was registered; every number below is development evidence. The check's script is `analysis/dispersion/dispersion.py` in the project's shared folder.

**Short answer.** For the litigation half, half the data exist: five-agent readings on 672 disputed terms (141 pilot, 531 held-out), but none on terms the parties left alone, so a pilot needs one new scoring run. For the reversal half, almost nothing exists: `cafc_construction` is empty, and few of our 64 cases reached the Federal Circuit, so a pilot needs an appellate set built from the Federal Circuit's side. The check on existing readings also changes the question. The spread among five agents running the same prompt is mostly sampling noise and not a stable property of a term; the agents' *mean* reading carries the signal.

## What the data hold

| Need | On hand | Missing |
|---|---|---|
| Readings on litigated terms | Holistic and prior readings, 5 Opus agents each: 531 held-out terms (35 cases), 141 pilot terms (19 cases) | Nothing |
| Readings on terms not litigated | 308 terms the parties flagged and then agreed on (161 pilot, 147 held-out), with the agreed text; full grant XML with every claim | Any reading. The instruments so far need two proposals, which these terms lack |
| District outcomes | Rulings, coverage-judge labels | Nothing |
| Appellate outcomes | None (`cafc_construction` is empty in both outcome tables) | Federal Circuit decisions, matched to terms |

A CourtListener search for Federal Circuit opinions issued after each case's construction order is in [the appendix](#appendix-federal-circuit-opinions-in-our-cases).

## What the readings on hand already show

Each disputed term carries five agents' probabilities for the plaintiff's proposal, the defendant's, and "some other construction." For each term the check computed the agents' **spread** (standard deviation of the plaintiff-against-defendant log-odds across agents), the forecast's **closeness** (how near the mean log-odds sits to even), and the mean **P(other)**. It then asked how well each measure sorts what happened to the term. The table reports the area under the ROC curve (0.5 is no signal) with 95% intervals that resample cases.

| What happened (held-out unless noted) | Terms | Spread | Closeness | P(other) |
|---|---|---|---|---|
| Court adopted neither proposal | 94 of 339 | 0.58 [0.49, 0.66] | 0.64 [0.53, 0.73] | **0.73 [0.65, 0.80]** |
| Same, pilot (extractor label) | 22 of 92 | 0.51 [0.38, 0.68] | 0.49 [0.37, 0.64] | **0.75 [0.63, 0.87]** |
| Plaintiff did not win | 136 of 339 | 0.60 [0.51, 0.67] | 0.71 [0.61, 0.79] | 0.72 [0.62, 0.79] |
| Holistic forecast missed the court's side | 30 of 245 | 0.56 [0.44, 0.67] | 0.76 [0.66, 0.85] | 0.54 [0.40, 0.66] |
| Dispute dissolved before a ruling (agreed later or not reached) | 19 of 378 | 0.56 [0.42, 0.73] | 0.52 [0.37, 0.67] | 0.47 [0.30, 0.71] |

Three facts follow.

1. **Spread is not yet a property of the term.** Agents round their answers (80 distinct probabilities across 7,866 readings), and the median spread is 0.20 log-odds, about five points of probability near even odds. A term's spread under the holistic prompt correlates with its spread under the prior prompt at only ρ = 0.13, while the two prompts' closeness correlates at ρ = 0.76. A measure that two instruments cannot agree on mostly measures the sampler. D2's criterion A3 found the same thing from another side (spread against a hit, ρ = −0.03).
2. **The agents' mean carries the signal.** When agents expect the court to write its own construction, courts more often do, on held-out and pilot cases alike (AUC 0.73 and 0.75). That replication is the one result here worth registering as a prediction.
3. **Within litigated terms, the room is small.** Only 19 disputes dissolved before a ruling, and the plaintiff side won most of the rest, so tests that stay inside the set of litigated terms have little variation to explain.

## A simple model

Let *q* be the probability that a competent reader of the patent, a judge, adopts the narrower construction.

- **Reversal.** If the district judge and the panel read the term as two independent draws, they disagree with probability 2*q*(1 − *q*), largest at *q* = ½. Agents who estimate *q* well predict reversal through closeness. Reader noise adds to it: noisier readers disagree more at every *q*.
- **Litigation** (Priest and Klein's divergent expectations). Each side estimates *q* with error, *p*ᵢ = *q* + *e*ᵢ, *e*ᵢ ~ N(0, σ²). A party fights for a term when the gap between the estimates, times what the term is worth to the case, exceeds the cost of fighting. Fights grow more likely as σ grows. If σ is a property of the term — its text leaves readers uncertain — then readers' spread should predict which terms get litigated.

The model says which spread matters: the spread among readers who differ the way opposing counsel differ, not the sampling spread of one prompt. It also names the omitted variable, the term's worth to the case (does it decide infringement?), which no reading of the patent can see.

## How D2's selection argument bears on this

D2 found that no textual forecast beat "pick plain meaning," and the rebuild thread explained the failure by selection: parties litigate the close calls, so the text cannot separate winners from losers among them. The litigation half of this study tests that explanation's premise directly. If the terms parties fought over do not look closer or more contested than the terms they left alone in the same claims, selection on closeness cannot explain D2's ceiling, and the explanation moves to the instrument (the model does not read as courts do) or to things outside the text (stakes, a judge's habits, prior constructions).

Selection also explains why tests inside litigated terms keep coming back flat. Selection truncates the range of contestedness, and truncation attenuates any correlation; A3 and the table above are what truncation predicts, so their nulls say little. The test must cross the selection boundary and compare terms fought over with terms not fought over.

One fact cuts against the selection story. On the held-out cases plaintiffs won 88% of decided terms, far from the even split that Priest and Klein predict when stakes are symmetric. Many disputes look like cheap options rather than close calls: a third of the held-out test terms are indefiniteness or § 112(f) challenges, which courts rejected on 50 of 54. The design therefore predicts in advance that the selection signal is stronger for construction disputes than for validity challenges.

## Pilot design

### Part L: which terms get litigated (runs on data on hand, one new scoring run)

**Units.** Claim terms from the asserted claims of the 19 pilot cases with readings (50 patents, 67 claims), in three tiers: *disputed* (141 terms), *agreed* (flagged then stipulated, 160 terms), and *unflagged* (phrases from the same claims that neither party named; one model pass segments each claim into terms, and the pilot samples two per disputed term, about 280).

**Instrument.** A new, uniform reading that needs no proposals. Each agent reads the whole patent, as the holistic forecast does, with all sampled terms from that patent listed in random order and no hint which were disputed. For each term it gives P(a court would give the term its plain meaning without further construction) and P(a court would find it indefinite or a means-plus-function element). Each of five Opus agents reads twice, once as the plaintiff's counsel and once as the defendant's. Per term this yields closeness, P(narrowing), and two spreads: across agents within a framing, and the gap between framings, which stands in for the parties' divergent expectations.

**Step 0, reliability gate.** A second full run on a quarter of the patents (about 13) measures test-retest correlation of each spread. A spread whose correlation falls below 0.5 is dropped as noise before any outcome is looked at; closeness and P(narrowing) go on.

**Baseline.** A within-claim logistic model on cheap features: length in words, functional or nonce words (means, module, unit, mechanism, configured to), terms of degree (substantially, about, approximately), whether the term appears verbatim in the specification and how often, and whether its claim is independent.

**Test.** Conditional logistic regression of disputed against unflagged, within claim, adding each reading measure to the baseline. The pilot estimates effect sizes and the cut-points; the registered test then runs on held-out cases (531 disputed, 106 agreed in scored cases, about 1,000 unflagged). By simulation, ignoring clustering within claims, the pilot's ~420 terms detect an AUC of 0.60 with over 90% power and an AUC of 0.55 with about 50%; the held-out set's ~1,600 terms detect 0.55 with over 80%.

**What would disprove it.**

- Disputed terms are no more contested than unflagged terms from the same claims: the increment over the baseline has an interval that includes zero on held-out cases. Spread then does not predict litigation, and closeness failing as well removes the premise of D2's selection explanation.
- The spread fails the reliability gate. Then "dispersion" is a property of the sampler, and this instrument cannot ask the question.
- The opposite hypothesis: parties litigate terms whose reading is clear to one side but valuable to it, such as indefiniteness challenges kept as options. It predicts disputed terms look *less* contested than unflagged ones, AUC below 0.5, mainly on validity disputes.
- Agreed terms sit between unflagged and disputed if the signal is real; agreed terms that look more contested than disputed ones would point to stakes, not text, as what drives the choice.

### Part R: which constructions the Federal Circuit reverses (needs data built first)

**Data.** An appellate set built from the Federal Circuit's side rather than from our district cases: CourtListener opinions from 2015 (after *Teva*) that review a district court's construction, coded per term as affirmed, reversed or modified, or not reached, with the district construction and the patent's grant text from USPTO. About 150 to 200 terms are needed: with a reversal rate near 25%, 60 terms detect an AUC of 0.65 only half the time, 150 terms 86% of the time and 200 terms 95%. Ingest is a few hundred CourtListener requests, a day or two under Tier 2, plus model-coded labels.

**Prediction.** Reversal rises with 2*p̄*(1 − *p̄*) and with any spread that passes Part L's reliability gate.

**Threats.** Memory is the main one: Federal Circuit opinions are far more memorable than district orders, and the patent text alone can cue recall. The set needs a D1-style recall probe aimed at reversals and should lean on opinions issued after the model's training cutoff, which are few. Selection recurs too: parties appeal the constructions that decided the case, often after stipulating to non-infringement, so the range is truncated again.

**What would disprove it.** On screened terms, reversal rates do not rise across thirds of closeness or spread, with the AUC interval including 0.5 at 150 terms or more.

## Cost and order

Part L's pilot is about 630 requests on the Max plan: 50 patents × 5 agents × 2 framings, plus the reliability rerun. Each request reads a whole patent, as the holistic forecast's did, but rates many terms at once. That is about 7% of the requests in the held-out run (about 9,000), which used most of a week's window; at API prices it would cost roughly $120. It needs Michael's approval before it runs. Part R costs no model time until its data are built, and building them is mostly CourtListener requests.

The order that answers the most for the least: run Part L's pilot; register what it shows together with the P(other) prediction; then decide whether Part R's data are worth building.

## Appendix: Federal Circuit opinions in our cases

A CourtListener search (`analysis/dispersion/cafc_search.py`) asked, for each of the 64 pilot and held-out cases, for Federal Circuit opinions whose caption names both parties and that issued after the case's construction order. Six cases returned opinions:

| Case | Federal Circuit opinions found | Reviews a construction from our order? |
|---|---|---|
| Apple v. Samsung, N.D. Cal. 5:12-cv-00630 | Panel 2016-02-26 and en banc 2016-10-07 (15-1171); others are injunction or sibling-case appeals | Yes, a few terms at most |
| Apple v. Samsung, N.D. Cal. 5:11-cv-01846 | Merits 2015-05-18 (14-1335); the rest are injunction appeals | Possibly, a few terms |
| Augme v. Yahoo, N.D. Cal. 3:09-cv-05386 | 2014-06-20 (13-1121) | Yes, a few terms |
| PersonalWeb MDL, N.D. Cal. 5:18-md-02834 | 2020-06-17, 2021-08-12, 2023-11-03 | Unclear; the 2020 and 2023 opinions turn on preclusion and fees |
| Cisco v. Arista, N.D. Cal. 5:14-cv-05344 | 2018-02-14; the 2018-11-09 opinion is an IPR appeal | Unlikely |
| Netflix v. Rovi, N.D. Cal. 4:11-cv-06591 | 2016-11-07 | Unlikely; the district court decided on eligibility |

The "yes" column comes from captions and dates, not from reading the opinions. The search matches captions, so it can miss an appeal filed under another name, and appeals still pending in recent cases (Headwater, Netlist) have no opinion yet. Neither gap changes the conclusion: our cases hold perhaps ten reviewed terms, too few for a pilot, so Part R needs its own appellate set.
