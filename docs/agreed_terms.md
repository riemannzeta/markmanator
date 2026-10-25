# Agreed terms: what did the parties' agreements rest on?

2026-10-25. Task C of `docs/next_steps_2026-10-22.md`, as Stage 1 of `docs/causal_model_plan.md` reframes it: a test of the arrow from stated definitions to dispute (X → D) and of a stakes proxy (S → D). Development evidence, not registered. It read the 91 patents that carry an agreed term among the 219 already studied, and it spent 1,642 Max-plan requests and no extra usage.

**Result.** Both predictions fail. Parties rarely agreed because the intrinsic record settled a term: judges traced 6% of the 255 agreements to an express definition and 7% to a prosecution or IPR statement, while 68% rest on nothing in that record and 17% on plain meaning. Read blind, the record holds a definition or a prosecution statement as often for disputed terms as for agreed ones (58% against 60%; odds ratio 0.95 [0.58, 1.52] net of length). Only express definitions lean the way the selection reading predicts, and too few exist to settle it (agreed 6.7%, disputed 2.5%; odds ratio 0.56 [0.14, 1.69]). The stakes proxy fails its falsifier too: a term in an IPR petition's claim construction section is no more likely to be disputed than agreed (1.29 [0.56, 2.83]). The same proxy, however, predicts which terms parties *name*, and it does so even when the petition predates the litigation's first joint filing (7.70 [3.49, 21.34]). That result was not predicted, and it belongs to arrow N, not D.

## What was measured

The 255 agreed terms sit on 91 patents with 477 disputed terms. For every one of these 732 named terms, model-free code assembled what a judge reads:

- **The joint filing's text** around the agreed construction (found for all 255 agreed terms).
- **Definitional sentences** in the description and abstract: sentences holding the term and one of the brief's cues ("as used herein", "means", "refers to", "is defined as", "the term"), sentences that quote the term, and glossary entries that open with it. The brief's cues miss glossary entries ("User mode: The context in which applications execute."), the commonest form of express definition here, so the code adds them.
- **Prosecution and IPR statements.** The earlier prosecution run listed only disputed terms, so agreed terms had no excerpts at all. A fresh run read all 514 file-wrapper papers of these patents and the 88 patent-owner IPR papers filed before each patent's first joint filing, listing every named term as "named for construction" (`prosecution_named`, `ipr_named`), so both tiers face the same reader. It produced 4,443 excerpts; 84% of agreed and 85% of disputed terms have at least one.

Two kinds of request then read these inputs (Opus 5.5 at effort medium, three judges each):

- **Basis.** Each judge reads one agreed term with its construction and assigns D (express definition), P (prosecution or IPR statement), C (earlier construction cited), O (plain meaning) or S (anything else). Majority label; a three-way split goes to S.
- **Record check, blind.** Each judge reads every named term of a patent, shuffled and unlabeled, and says whether the listed sentences expressly define it and whether a listed statement says what it means.

The stakes proxy is model-free: whether the term (its claim span or any slash-separated form, plurals folded) appears in the claim construction section of an IPR petition on the same patent. A survey of the Open Data Portal found 259 trials on 118 of the 219 patents; 189 of the 231 petitions on file have a claim construction section that the parser could find.

## What the agreements rest on

| Basis | Terms | Share |
|---|---|---|
| D, express definition | 16 | 0.06 |
| P, prosecution or IPR statement | 19 | 0.07 |
| C, earlier construction cited | 3 | 0.01 |
| O, plain and ordinary meaning | 43 | 0.17 |
| S, none of these | 174 | 0.68 |

The three judges agreed unanimously on 97% of terms (Fleiss kappa 0.96). Claude coded 30 sampled terms blind to the judges and matched the majority on 29; the one difference ("plurality" as "more than one") sits on the O/S line.

Much of S is procedural. A model-free reading of each agreed construction sorts the 255 terms:

| Kind of agreement | Terms | D | P | C | O | S |
|---|---|---|---|---|---|---|
| Substantive construction | 154 | 16 | 18 | 3 | 12 | 105 |
| Plain meaning | 34 | 0 | 0 | 0 | 31 | 3 |
| Antecedent basis | 30 | 0 | 0 | 0 | 0 | 30 |
| Preamble limits | 23 | 0 | 1 | 0 | 0 | 22 |
| § 112(f) function and structure | 14 | 0 | 0 | 0 | 0 | 14 |

Even among substantive constructions, two thirds rest on nothing the parties cite or the record states. The definitions behind D look like the doctrine's model of lexicography ("The term 'within a container', used within this specification, is to mean 'associated with a container'"). The three C terms are one agreement repeated on three patents: to be bound by the court's construction of "transceiver" in a related family.

## The selection reading, in the brief's form

The brief compares the share of agreed terms whose basis is D or P with the share of disputed terms whose record holds a definition or prosecution statement. It predicts the first exceeds the second. Differences below have 95% intervals from 10,000 resamples of the 91 patents.

| Comparison | Agreed | Disputed | Difference |
|---|---|---|---|
| Basis D or P, against D or P available | 0.137 | 0.581 | −0.44 [−0.53, −0.35] |
| Basis D, against a definition available | 0.063 | 0.025 | +0.04 [+0.00, +0.08] |
| Basis P, against a prosecution statement available | 0.075 | 0.574 | −0.50 [−0.59, −0.42] |
| Substantive agreements only, D or P | | | −0.36 [−0.46, −0.25] |

The falsifier set in the brief is met: D plus P among agreed terms falls far below the availability of either among disputed terms.

The comparison is lopsided, though, and the lopsidedness favors failure. A basis requires that the agreement *track* a source; availability requires only that a source exist. The record check also reads "prosecution" generously. Claude checked 20 terms it flagged and found a statement bearing on the term's meaning in 12 (7 of 12 disputed, 5 of 8 agreed). Discounting availability by that rate leaves about 35% of disputed terms with a prosecution statement, still well above the 7.5% of agreements that rest on one. Only definitions run the predicted way, and the interval barely clears 0.

## Availability on both tiers, blind (X → D)

The symmetric test asks whether the record differs between terms that end up agreed and terms that end up disputed, measured the same way for both. Conditional logit of disputed against agreed, stratified by patent, log length in, 10,000 patent resamples:

| Measure | Agreed | Disputed | Odds ratio [95%] |
|---|---|---|---|
| Definition or prosecution statement available | 0.604 | 0.581 | 0.95 [0.58, 1.52] |
| Definition available | 0.067 | 0.025 | 0.56 [0.14, 1.69] |
| Prosecution statement available | 0.580 | 0.574 | 1.07 [0.66, 1.70] (with definition in) |
| Agents' explicit link, 3+ of 5 (Task B follow-up) | | | 1.33 [0.75, 2.35] |
| Definition or statement, spans the specification uses, log mentions in | | | 0.62 [0.32, 1.16] |

No measure separates the tiers. Definitions point toward agreement, but only 29 named terms on these patents have one (17 agreed, 12 disputed), and the interval spans a fourfold range either way. The agents' explicit link points the other way, also without precision.

## Stakes proxy: IPR petitions (S → D)

On the 41 patents that carry both an agreed term and a petition's claim construction section:

| Model | Terms (patents) | Odds ratio, in the section [95%] |
|---|---|---|
| **Disputed against agreed, log length in (main)** | 308 (41) | **1.29 [0.56, 2.83]** |
| Same, without length | 308 (41) | 1.12 [0.51, 2.34] |
| Same, petitions filed before the term's joint filing | 178 (29) | 0.45 [0.16, 1.29] |
| Same, with D or P available | 308 (41) | 1.30 [0.57, 2.73] |

The interval includes 1, so the plan's falsifier is met. Raw shares even run the other way: 57% of agreed terms appear in a petition's section against 45% of disputed ones, and among petitions that came before the joint filing, 48% against 34%.

The same proxy separates named terms from unflagged ones sharply (secondary, not in the plan's family):

| Model | Terms (patents) | Odds ratio [95%] |
|---|---|---|
| Named against unflagged, all petitions, log length in | 1,251 (89) | 9.71 [6.24, 16.41] |
| Named against unflagged, petitions filed before the patent's first joint filing | 375 (28) | 7.70 [3.49, 21.34] |

A petition filed before any joint filing cannot have copied the litigation's list, so the second row rules out the simplest echo. It does not rule out a common cause: the accused infringer usually files the petition, and it may flag the same terms in its infringement contentions that later reach the joint statement. Either way, the petition marks terms someone cared about before the parties exchanged lists. That fits arrow 8 (C → N or S → N), not S → D.

## What this means for the model

- **X → D: not supported.** The intrinsic record does not sort named terms into agreed and disputed, except perhaps through the rare express definition. The selection reading cannot explain why passage evidence failed to predict courts (rebuild steps 3–5, D2): disputed terms are not the ones the record left open, because agreed terms had no clearer record.
- **Agreements are mostly bargains, not readings.** Two thirds of agreements, and two thirds of substantive ones, rest on nothing either side cites. Antecedent, preamble and § 112(f) agreements are housekeeping. This fits the rest of the project's evidence that courts and parties follow defaults and prior positions more than the specification (arrow 10).
- **S → D: not supported by this proxy.** The petition proxy predicts naming (N), not dispute once named (D). A term the accused infringer singled out in an IPR is, if anything, more likely to end up agreed, perhaps because the Board's institution decision has already construed it. The judges found only three agreements that cite an earlier construction, so the filings do not say so.
- **A new measure for N.** Petition naming is model-free and immune to agent memory (rival R3). Stage 3a could test it on fresh patents, restricted to petitions that predate the joint filing.

For D3 (Stage 2): Task C supplies no prediction about D. If Michael wants petition naming in D3, it would enter as a secondary prediction on N against unflagged phrases, with petitions dated before the statement; it is post hoc here.

## What would overturn these readings

- **Same-model judges.** Three Opus 5.5 judges agreeing at kappa 0.96 shows consistency, not accuracy; a shared blind spot would pass unseen. Claude's 30-term hand check matched 29, but Claude shares the model family. A human check of 30 terms by Michael would test this.
- **Definitions the cues miss.** Definitions phrased without a cue, a colon or quotation marks ("A widget is a ...") never reach the judges. If such definitions cluster among agreed terms, the definition channel is stronger than measured. Reading whole specifications for a sample of agreed and disputed terms would show it.
- **A lenient prosecution check.** The record check's "prosecution" flag held up in 12 of 20 cases. The blind comparison treats both tiers alike, so leniency adds noise rather than bias, but a stricter check might separate them. The basis judges' own flag ("prosecution in record") is stricter (25% of agreed terms).
- **Section parsing.** Five petitions' sections ran to the 40,000-character cap, and 42 petitions had no section the parser found; some hold one under an unusual heading. Petitions on related family members were not searched.
- **Small strata.** The main stakes test rests on 41 patents and the before-filing version on 29.

## Changes to the code

- `markmanator agreed-terms` (`src/markmanator/scoring/agreed.py`, `configs/agreed_terms.yaml`): assembles each named term's filing text, definitional sentences and statements; reads file wrappers and IPR papers for all named terms; runs the basis judges and the blind record check. Prompts `agreed_basis`, `record_check`, `prosecution_named`, `ipr_named`.
- `prosecution.elicit_excerpts` and `elicit_ipr_excerpts` take a prompt name; the defaults leave earlier runs' requests unchanged.
- Model-free scripts and outputs in the project folder, `analysis/agreed/` (README there gives the order of runs); data in `data/agreed/`.

Cost: 514 file-wrapper and 88 IPR papers at effort high, 765 basis and 273 record-check requests at medium, plus 2 test requests. The five-hour window peaked at 42% and the weekly window rose from 46% to 53%. The extra-usage ledger did not move.
