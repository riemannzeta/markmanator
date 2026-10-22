# Next steps, 22 October 2026: three tasks before the main agenda

Michael asked on 2026-10-22 to run three recommendations from the
[status report](https://claude.ai/artifact/51dYg8omEzqZzNfmnMgGcZ) before returning to the rest of
the agenda. This brief tells a session inside the Markmanator project, where the data folder
(`/mnt/project-files/markmanator/`) is mounted, what to run and in what order. Nothing here has
been run.

## Order

1. **Task B** (absent terms) and **Task C** (agreed terms) first. Both read only data that the
   pilot, held-out and extension runs have already read, so neither spends a test set.
2. **Task A** (deviation D3) last. It registers the term-selection predictions before any
   post-cutoff statement is bought or read. Running B and C first lets D3 add any prediction
   they support. D3 is registered only when Michael merges it.
3. Then recommendation 4: buy the post-cutoff statements and run D3's test. That step is outside
   this brief.

Stop at each task's end, write its report under `docs/`, and open a PR. Michael reviews each
before the next begins.

## Task B: are terms absent from the specification disputed more often?

**Question.** Within a patent, are claim terms whose words never appear in the specification
more likely to be disputed than terms that do? The terminology-mismatch mechanism (plan,
"Terminology mismatch and bifurcated Bayes factors"; criterion B4's premise) predicts yes.

**Data.** `exports/pilot_per_term_v2.csv` (3,138 terms on 219 patents: 1,026 disputed,
255 agreed, 1,857 unflagged), with grant XML under `data/raw/uspto/grants/`. No model time.

**Measure.** For each term, compute from the specification text alone (description and
abstract, not the claims), after `contest.normalize`:

- `absent_exact`: the normalized term never appears in the specification;
- `content_share`: the share of the term's content words (stopwords dropped) that appear in it.

Disputed terms were copied from the parties' statements and can carry brackets, ellipses and
paraphrase that unflagged phrases, cut from the claim itself, do not. That difference would
make disputed terms look "absent" for no reason. Match each named term to its span in the claim
text first (`contest.overlaps`), and compute both measures on the claim's own words. Report how
many named terms found no span; drop them from the main test and report them separately.

**Analysis.**

- Main: conditional logistic regression of disputed (versus unflagged) on `absent_exact` and
  log length in words, stratified by patent; odds ratio with a 95% interval from 10,000
  bootstrap resamples of patents.
- Secondary: the same with `content_share`; disputed against agreed; and whether adding
  `absent_exact` to the leave-one-patent-out baseline changes closeness's gain (does absence
  explain part of the closeness effect?).
- Descriptive: share of absent terms by tier and by district.

**What would show the mechanism wrong.** An odds ratio whose interval includes 1, or one that
vanishes once length enters.

**Report.** `docs/absent_terms.md`: result first, tables, falsifiers. Development evidence;
nothing registered.

## Task C: what did the parties' agreements rest on?

**Question.** When parties named a term and then agreed on its construction, did the agreement
rest on a clear intrinsic record? If so, the disputed set is selected for terms where the record
did not decide, which explains part of why passage evidence failed to predict courts, and it
supports a rule that makes applicants state meanings on the record.

**Data.** The agreed terms in `units.parquet` of each Part L run (pilot, held-out, extension:
255 terms), their agreed constructions from the extractions, the joint statements, the grant
XML, and the prosecution excerpts from `prosecution-pilot` where they exist.

**Coding.** Three judges (Opus 5.5, effort medium) read each agreed term with its agreed
construction, the statement's text about it, the specification's definitional sentences for the
term (any sentence containing the term and one of: "as used herein", "means", "refers to", "is
defined as", "the term"), and any prosecution excerpt naming it. Each assigns one basis:

| Code | Basis |
| --- | --- |
| D | The agreed construction tracks an express definition in the specification |
| P | It tracks a prosecution statement, amendment or disclaimer (IPR filings included) |
| C | The statement cites an earlier court's construction |
| O | Plain and ordinary meaning, with no further construction |
| S | A substantive construction with no definition, prosecution statement or earlier ruling behind it |

Majority label; ties go to "S". A hand check: Michael or Claude reads 30 terms against the
sources, and the report gives agreement with the judges.

**Comparison.** Run the D and P checks (does an express definition or prosecution statement for
the term exist?) on the disputed terms of the same patents. The selection reading predicts a
higher share of D or P among agreed terms than definitions or statements available for
disputed terms.

**What would show the selection reading wrong.** D plus P among agreed terms no higher than the
share of disputed terms with a definition or prosecution statement available, interval
including 0.

**Cost.** About 800 requests on the Max plan (255 terms × 3 judges, plus the disputed-term
checks), under `plan_ceiling`.

**Report.** `docs/agreed_terms.md`.

## Task A: deviation D3, registering the term-selection predictions

Draft D3 as a new section of `docs/preregistration.md`, in the form of D1 and D2: status, reason,
what was seen before drafting, changes, thresholds, limits. Michael's merge registers it.

**Predictions.**

- **P1 (closeness).** Within a patent, disputed terms read closer to even odds than unflagged
  phrases. Test: within-patent AUC, 95% interval resampling patents.
- **P2 (validity exposure).** Disputed terms carry a higher mean P(indefinite or § 112(f)).
  Same test.
- **P3 (court writes its own).** On terms with a ruling, a higher mean P(some other
  construction) marks terms where the court adopted neither proposal. Applies only to
  post-cutoff cases that reach an order by the analysis date.
- **P4, if Task B supports it.** Terms absent from the specification are disputed more often.

**Fix before any post-cutoff data are read:** the prompts (`contest@<hash>`,
`contest_terms@<hash>`) and agents claude-a to claude-e; the unflagged sampling rule (two per
disputed term, `sample_unflagged`, its seed); the normalization; the memory screen
(`memory_probe.py`, and the rule for dropping recalled terms); the closeness formula and AUC code
as they stand in `analysis/dispersion/combined_analysis.py`, by commit or file hash; the
falsification thresholds (proposed: P1 or P2 fail when the AUC interval includes 0.5);
and a Holm correction across P1 to P4.

**The test set.** Software-patent cases (CPC G06F, G06Q, H04L, G06N) whose joint claim
construction statement was filed on or after 2026-07-01: the 26 documents in
`data/extension/post_cutoff_statements.csv`, plus any found by `find-pilot --section extension`
before a fixed collection date that D3 names. D3 should state a minimum (proposed: 25 patents
with at least one disputed and one unflagged term) and say that the test waits until the
collection reaches it. The eight post-cutoff patents already read are development data and stay
out.

**PACER.** The 26 listed documents cost at most $78. Buying them needs Michael's approval, and
no one reads them until D3 is merged.

**Power.** Before drafting the threshold, simulate the AUC interval width at 25, 40 and 60
patents from the pre-cutoff per-patent effects, and state the result in D3.
