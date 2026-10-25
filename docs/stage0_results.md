# Stage 0: model-free tests of the dispute causal model

2026-10-25. Stage 0 of `docs/causal_model_plan.md`, tests T0 to T7. Development evidence on the 219 patents already read; nothing is registered. No model time was spent: every new measure comes from the grant text, the extracted statements, or scores the dispersion runs had already stored.

**Result.** Four of the six tests in the Holm family pass, and two fail. Closeness and validity exposure both keep clear effects on naming once length enters (T0). The mention gradient survives the centrality proxies (T1). Lexical markers leave closeness untouched (T3). Validity exposure drives validity disputes and closeness drives construction disputes (T4). The mention gradient does not run through closeness (T6), and the plan's regex for definitions measures almost nothing (T7). Of the two tests outside the family, T2 favors the fuel reading on its point estimate, with an interval that touches zero, and T5 finds that uses in unasserted claims, not asserted ones, carry the claim-use effect.

| Test | Arrow | Falsifier | Estimate | p | Holm | Verdict |
|---|---|---|---|---|---|---|
| T0 | 3, 5 | either naming OR's interval includes 1 | closeness 2.78 [2.34, 3.38], validity 1.86 [1.64, 2.15] per SD | 0.0001 | 0.0006 | passes |
| T1 | 1, 8 | 15+ mentions OR < 2 or interval reaches 1 | 6.17 [4.06, 9.61]; keeps 106% of its log OR | 0.0001 | 0.0006 | passes |
| T3 | R1 vs 3 | AUC among unmarked < 0.70, or < half the log OR kept | AUC 0.786 [0.751, 0.818]; keeps 99% | 0.0001 | 0.0006 | passes |
| T4 | 3, 5 | both type-by-score interactions include 0 | V: +1.63 [1.23, 2.17]; U: +0.81 [0.33, 1.31] | 0.0002 | 0.0006 | passes |
| T6 | 2 | a share mediated includes 0 | mentions −0.06 [−0.18, 0.05]; link 0.38 [0.15, 0.71] | 0.26 | 0.52 | **fails** (mentions) |
| T7 | 2 | regex OR's interval includes 1 | 1.13 [0.77, 1.67] | 0.54 | 0.54 | **fails** |
| T2 | 2 | front-matter coefficient ≥ description's | 0.16 against 0.45; difference 0.29 [−0.003, 0.57] | — | outside | holds on the point estimate |
| T5 | 4, 8 | (chooses a reading) | asserted 1.09 [0.80, 1.50], other 1.53 [1.30, 1.82] | — | outside | neither reading as stated |

p is the two-sided bootstrap p of the falsifier's interval; T0 and T6 take the larger of two p's, since both parts must hold, and T4 takes twice the smaller, since either interaction suffices. With 10,000 resamples the smallest reportable p is 0.0001.

## Data and methods

The units are Task B's 3,084 terms with a claim span on 219 patents: 993 disputed, 234 agreed, 1,857 unflagged (`analysis/absent/followups.parquet`). Every regression is Task B's conditional logit stratified by patent, with log span length always in. Intervals come from resampling patents: 10,000 resamples for each model or AUC that a falsifier names, and 2,000 for the side checks, which kept the run near two hours on four cores. Every comparison of two models draws the same resampled patents for both, so a difference or a share has a valid interval. Closeness (−|mean logit P(owner wins)|) and validity exposure (mean logit P(indefinite or § 112(f))) enter per standard deviation across all spans.

Three outcomes appear. *Named* is disputed or agreed against unflagged, the outcome arrow 3 and arrow 5 describe. *Disputed against agreed* stays within named terms. Tests built on an earlier result (T1, T2, T3, T5, T6, T7) keep that result's outcome, disputed against unflagged, and report named against unflagged beside it; the choice was fixed before the full run.

New measures, all on the span's normalized words (`analysis/causal/stage0_measures.py`):

- **Centrality proxies (T1).** The span, or its syntactic head noun, appears in the title, the abstract, or the first independent claim; the number of independent claims that contain the span. spaCy finds the head in the parsed claim (`heads.py`); 2,757 of 3,084 spans have a noun head.
- **Sections (T2).** Mentions in the detailed description, in the front matter (field, background, summary, related applications, and the abstract), and in the brief description of the drawings. A paragraph belongs to the detailed description from the first heading that is neither front matter nor the drawings' description. Eight patents have no such heading and drop out of T2.
- **Lexical markers (T3).** The plan's lists: "substantially", "about", "approximately"; "configured to", "adapted to", "operable to"; "module", "unit", "mechanism", "element", "logic". They mark 11.9% of disputed spans, 5.6% of agreed and 3.4% of unflagged.
- **Dispute type (T4).** A disputed term is a *validity* dispute when the defendant's proposal says indefinite, invokes § 112(f) or ¶ 6, or names a function and a structure; otherwise a *construction* dispute. 315 are validity disputes, 664 construction disputes, and 14 have no proposal.
- **Asserted and other claim uses (T5).** Uses in the claims the plans and contest phrases came from, against uses in the patent's other claims.
- **Regex definition (T7).** The span shares a sentence of the description or abstract with "as used herein", "means", "refers to", "is defined as" or "the term", counting only cue words outside the span.

### Hand checks

**T4's coder** needed two rounds. The first version, applied to 50 terms (25 of each type), misread 3: a defendant's "Not indefinite" counted as a validity challenge, and two proposals that gave a function and a structure without citing § 112 counted as construction disputes. The second version strips "not indefinite" and "not subject to § 112(6)" and counts a function-and-structure proposal as § 112(f). A fresh sample of 50 found one more error of the same kind (a proposal reading "Not subject to 35 U.S.C. §112(6)"), fixed before the run. The two versions disagree on 21 of 993 disputed terms; I read all 21, and the second version codes each correctly. Every count above uses the second version. One judgment call remains: a § 112(f) dispute where the defendant names a structure, and so concedes definiteness, still counts as a validity dispute, as the plan specifies.

**T7's regex** fails at measurement. Of 25 sentences it marked, one defines the span itself ("the term redirector file is not limited to ..."). The rest define a neighboring term ("as used herein biological data means ..." for the span "data"), use "means" in claim-style language ("means for placing said test cells"), or use "by means of". The sample's other 25 spans are ones that three or more agents linked to a definition and the regex missed; the regex offers no sentence for them, and this check did not read the agents' reasons (`data/absent/mismatch/reports.parquet`). Overall the regex marks 259 spans and the agents 343, and they share only 65. A post hoc version that attaches the cue to the span itself ("the term X", "X refers to", "as used herein X") marks 12 spans, 9 of them true definitions on reading: too few to test.

## T0: the dispersion result, restated

| Contrast | Units (patents) | Closeness | Validity exposure | Log length |
|---|---|---|---|---|
| **Named vs unflagged, joint (falsifier)** | 3,084 (219) | **2.78 [2.34, 3.38]** | **1.86 [1.64, 2.15]** | 1.21 [1.06, 1.37] |
| Named vs unflagged, each alone with length | 3,084 (219) | 3.55 [2.98, 4.34] | 3.38 [2.83, 4.15] | |
| Disputed vs agreed, joint | 679 (87) | 1.82 [1.24, 2.62] | 1.16 [0.88, 1.68] | 1.09 [0.87, 1.37] |
| Disputed vs unflagged, joint (the study's contrast) | 2,850 (219) | 3.22 [2.66, 3.93] | 1.97 [1.69, 2.34] | 1.25 [1.08, 1.44] |

Odds ratios per standard deviation. Within-patent AUCs, named against unflagged: closeness 0.771 [0.732, 0.804], validity exposure 0.751 [0.714, 0.785], length 0.636 [0.595, 0.674].

Both scores keep a clear effect on naming net of length and net of each other, so the dispersion result does not reduce to length. The joint model holds on the 211 pre-cutoff patents (2.96 and 1.89), without the 41 terms the memory probe recalled (2.82 and 1.87), on all 3,138 terms with the term's own length (2.78 and 1.74), and with log mentions and log claim uses added (2.55 and 2.19).

The model predicted nothing for disputed against agreed, and the data show something: among named terms, closeness still separates the disputed from the agreed (1.82 [1.24, 2.62]), while validity exposure does not (1.16 [0.88, 1.68]). A close call gets named and then stays in dispute; an invalidity target gets named, and whether it stays disputed depends on something the score does not see. The contrast rests on 87 patents with both tiers and is post hoc.

## T1: centrality as a confounder

Arrow 1 holds for three of the four proxies. Within a patent, a span whose head appears in the title or abstract, or which more independent claims use, has more mentions and more claim uses (OLS on patent-demeaned values, log scale: title +0.37, abstract +0.57, independent claims +0.59 for mentions). Appearing in the first independent claim predicts *fewer* of both, and it lowers dispute odds (0.47 [0.33, 0.67]). That proxy is likely an artifact of sampling: unflagged phrases come from the asserted claims, which usually include claim 1, while statements name terms from any claim.

| Model, disputed vs unflagged | 15+ mentions | 5–14 | 2–4 |
|---|---|---|---|
| Mention bands and log length (Task B) | 5.60 [3.70, 8.51] | 2.79 | 1.88 |
| **With the four centrality proxies (falsifier)** | **6.17 [4.06, 9.61]** | 2.92 | 1.97 |
| With span-only proxies | 6.08 [3.83, 9.79] | 2.95 | 2.07 |
| With the proxies and log claim uses | 3.54 [2.15, 5.66] | 2.36 | 1.92 |
| Named vs unflagged, with the proxies | 6.07 [4.15, 8.91] | 2.98 | 1.79 |

The gradient keeps 106% of its log odds ratio [97%, 116%], so these proxies do not confound it. R2 predicted a collapse and gets none. Claim uses take more of the gradient than the proxies do, which fits arrow 4 sharing a cause with arrow 2. The test is only as strong as its proxies: title, abstract and claim counts are crude markers of what the invention is about, and stakes go unmeasured.

## T2: where the mentions sit

On 211 patents with a detailed description, disputed against unflagged: description mentions 1.56 [1.34, 1.82] per log count, front matter 1.17 [0.99, 1.39], drawings 0.69 [0.50, 0.96]. The description's coefficient is larger by 0.29 [−0.003, 0.57]; 2.5% of resamples reverse the order. Named against unflagged gives the same picture (difference 0.27 [0.02, 0.52]). The falsifier for the fuel reading does not trigger, since the summary's coefficient falls short of the description's, but the margin is narrow. Mentions in the figure descriptions lower dispute odds, perhaps because a term the drawings label is a concrete component that parties rarely contest.

## T3: lexical vagueness against closeness

Closeness keeps its effect almost exactly when the markers enter (log OR kept 99% [97.5%, 101%]; OR 4.12 [3.41, 5.06] against 4.16), and among unmarked spans its within-patent AUC is 0.786 [0.751, 0.818], against 0.797 on all spans. R1 does not explain closeness. Markers do carry their own effect: a nonce word raises dispute odds sevenfold net of closeness and length (7.08 [3.34, 16.1]), while functional language and terms of degree add nothing measurable. With validity exposure also in, the nonce word's odds ratio falls to 4.9 [1.9, 12.7] (1,000 resamples, a check run after the report): the agents already score part of what makes "module" or "unit" a § 112(f) target, and part escapes them. Most disputed nonce-word spans are validity disputes (three quarters of "unit" and "element" spans, 42% of "module" spans). Terms of degree are rare here (10 spans), so their interval is uninformative. Task B's broader lists give the same result (AUC 0.796 among unmarked spans).

## T4: two routes to naming

A stacked conditional logit compares each dispute type with the patent's unflagged spans, fitting closeness, validity exposure, log mentions, the agents' explicit link and log length for each type, with patents resampled together.

| Score | Validity disputes (315) | Construction disputes (664) | Difference |
|---|---|---|---|
| Validity exposure | 5.64 [3.95, 9.58] | 1.10 [0.84, 1.45] | +1.63 [1.23, 2.17] log OR, validity minus construction |
| Closeness | 1.78 [1.13, 2.77] | 4.00 [3.17, 5.21] | +0.81 [0.33, 1.31], construction minus validity |
| Log mentions | 1.37 [1.02, 1.88] | 1.64 [1.44, 1.89] | +0.18 [−0.15, 0.50] |
| Explicit link | 3.39 [1.47, 7.89] | 1.65 [1.10, 2.41] | −0.72 [−1.52, 0.09] |
| Log length | 3.12 [2.18, 4.74] | 1.65 [1.33, 2.04] | |

Both interactions run the predicted way with intervals well clear of 0, so the two routes separate. Net of closeness, validity exposure predicts validity disputes and nothing else; the within-patent AUC of validity exposure for validity disputes is 0.915 [0.884, 0.941]. The plan's third prediction fails: mentions and explicit links predict validity disputes too, and the link more strongly than for construction disputes. A term the specification defines or equates with something else invites both kinds of attack, perhaps because a stated definition gives an indefiniteness argument something to criticize. A third of all disputes (32%) are validity disputes, a share relevant to Phase 5, whose forecasts concern construction.

## T5: claim uses in asserted and other claims

| Contrast | Asserted-claim uses | Other-claim uses | Asserted minus other |
|---|---|---|---|
| Disputed vs unflagged | 1.09 [0.80, 1.50] | 1.53 [1.30, 1.82] | −0.35 [−0.76, 0.09] |
| Named vs unflagged | 1.00 [0.75, 1.34] | 1.59 [1.36, 1.87] | −0.46 [−0.85, −0.07] |

With log mentions and log length in. Stakes predicted that asserted uses carry the effect, and centrality predicted equal effects; the data show uses in *unasserted* claims carrying all of it. That fits centrality better than stakes: a term the drafter repeated across the claim set marks what the invention is about. The design limits the test. Unflagged phrases are drawn from asserted claims, so nearly every unit has at least one asserted use, and "asserted" means only the claims our plans and contest phrases came from, not the complaint's full list.

## T6: mediation through closeness

| Effect | Without closeness | With closeness | Share mediated |
|---|---|---|---|
| 15+ mentions | 5.60 [3.70, 8.67] | 6.21 [3.91, 10.4] | −0.06 [−0.18, 0.05] |
| Explicit link (eligible spans) | 2.82 [1.94, 4.08] | 1.90 [1.24, 2.93] | 0.38 [0.15, 0.71] |

Dropping the recalled terms changes nothing (−0.06 and 0.39). The link effect passes: closeness carries about two fifths of it. The mention gradient fails: it does not shrink at all when closeness enters, and grows slightly, as conditional logits do when an independent predictor joins. Mentions and closeness predict disputes separately, so arrow M → U finds no support, and mentions must reach naming by another path, through centrality the proxies missed, through stakes, or directly, by giving each side material to brief. Because the conditional logit is non-collapsible, this test leans toward finding mediation, which makes the null harder to explain away.

## T7: a model-free definition measure

| Model | Units (patents) | Regex definition |
|---|---|---|
| **Disputed vs unflagged, with mention bands and log length (falsifier)** | 2,850 (219) | **1.13 [0.77, 1.67]** |
| Strict cues (no "means for", "means of") | 2,850 (219) | 1.05 [0.65, 1.74] |
| Named vs unflagged | 3,084 (219) | 1.28 [0.90, 1.84] |
| Disputed vs agreed | 679 (87) | 0.58 [0.24, 1.22] |
| Eligible spans, with the agents' link and log length, no mention bands | 1,868 (196) | 1.64 [1.09, 2.47]; link 2.69 [1.83, 3.90] |

The regex marks 8.6% of disputed spans, 15.4% of agreed and 7.4% of unflagged, against the agents' 15.7%, 17.5% and 7.9%. Net of mentions it adds nothing, and the hand check explains why: it marks sentences that mention the span near some definition, which mostly measures how often the span appears. Its effect in the last row, without mention bands, fits that reading. The falsifier triggers, so Stage 3 cannot test X without a model.

The agreed column hints at the Task C reading: both the regex and the agents mark agreed terms most often, and the regex odds ratio for disputed against agreed falls below 1. That contrast rests on 87 patents and is left to Task C.

## What this changes

The plan's conditional rules leave D3's primary family in place: T3 passed, so P1 (closeness) stays primary, and T1 passed, so P3 (the mention gradient) stays. The results suggest five changes before D3 is drafted.

1. **State P1 and P2 on the naming outcome, net of length and of each other.** T0 shows the scores survive that framing, and named against unflagged is what arrows 3 and 5 claim. The disputed-against-unflagged AUCs can stay as secondary for comparison with the dispersion study.
2. **Redraw arrow 2.** Mentions do not act through closeness (T6), though explicit links partly do. The model should carry M → N directly, or through an unmeasured centrality, and keep X → U.
3. **Drop P5 as drafted.** The plan's regex does not measure definitions (T7), so Stage 3a cannot test X without a model. Testing X on fresh data means running the `mismatch-spans` agents, which counts as model-read and belongs with 3b, not 3a.
4. **Split disputes by type where the arrows differ.** Validity exposure predicts validity disputes and not construction disputes (T4); closeness predicts both, construction more. P2 should name validity disputes or naming, not construction disputes. Phase 5, which forecasts construction rulings, should know that a third of disputes are validity disputes and that validity exposure tells them apart (AUC 0.92).
5. **Read K as centrality, not stakes.** Uses in unasserted claims carry the claim-use effect (T5). Stage 3c's kappa test of stakes stands; T5 does not reach it.

One new result needs a prediction: closeness separates disputed from agreed terms (T0), so a close call stays disputed once named. It could enter D3 as a secondary prediction.

## What would overturn these readings

- T0 and T3 rest on model-read scores. If the agents remember these cases in ways the memory probe misses, both restate the outcome (R3). Only post-cutoff statements (Stage 3b) answer that.
- T1's proxies are weak markers of centrality. A proxy that captures it better (the inventive concept as the examiner's reasons for allowance state it, say) could still collapse the mention gradient, and T6 leaves room for exactly that.
- The first-claim proxy and T5's asserted-use split both inherit the sampling design that drew unflagged phrases from asserted claims. A design that samples unflagged phrases from all claims would test both cleanly.
- T4's coding turns on the defendant's proposal alone. A plaintiff's proposal that concedes § 112(f), or a defendant who argues indefiniteness only in briefing, escapes it.
- All of this is development evidence on data read before: the plan's ground rules send the confirmatory tests to fresh data.

## Files

In `/mnt/project-files/markmanator/analysis/causal/`:

- `heads.py`, `heads.parquet`: head nouns (spaCy pinned with `uv run --exclude-newer 2026-10-15`, since the current spaCy stack fails to load its English model).
- `stage0_measures.py`, `measures.parquet`, `measures_output.txt`: all new measures, one row per span.
- `stage0.py`, `stage0_output.txt`: tests T0 to T7 and the Holm table.
- `t4_handcheck_v1.csv`, `t4_handcheck_v2.csv`, `t7_handcheck_v1.csv`, `t7_handcheck_adjacent.csv`: the hand-check samples.
