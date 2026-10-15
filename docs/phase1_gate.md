# Phase 1 gate report

Date: 2026-10-15. Pre-registration committed first, at `b19bb64` (2026-10-15 03:59 UTC), before any adopted construction was read.

**Gate:** 95% of terms parsed correctly.
**Status:** passed for the 17 pilot cases whose term charts are in RECAP (at least 97.3%; see below). Three cases lack their charts, and for them the parties' proposals come only from the court's restatement. A decision on those three is open (section 5).

## 1. What was ingested

For each of the 20 pilot cases, `markmanator parse-pilot` fetched every free statement and order filing on the docket, attachments included: the term chart usually sits in an exhibit or appendix that the Phase 0 search did not return. Thirty-three CourtListener requests covered all 20 dockets.

| Table | Rows | Notes |
| --- | --- | --- |
| terms | 395 | 357 in each case's final statement; 232 disputed. 44 terms appear only in an order. |
| candidates | 447 | Each side's proposal. 397 come from the statements; 50 come from an order's restatement where the statement lacked them. |
| outcomes | 218 | The court's ruling, matched to a term: 83 construed, 66 agreed, 49 plain meaning, 9 means-plus-function, 4 indefinite, 7 not reached. |

## 2. How terms were parsed

Term charts vary by district, firm, and judge; many orders state their rulings only in prose; two orders are scans, and one carries handwritten edits. No fixed table parser could read them all. An agent therefore reads each case's filings and returns JSON under a schema (`ingest/constructions.py`), following the versioned prompts `extract_statement@0ea94d8d` and `extract_order@3899afbb`. The pipeline stores every extraction before it builds a table, so a rerun needs no model.

No `ANTHROPIC_API_KEY` is set in this environment, so the pilot's extractions came from Claude Code agents following the same prompts and schemas; each extraction records "claude-code-agent-a" or "-b" as its model. With a key, `markmanator parse-pilot --elicit` runs the same prompts through the elicitation backend.

The later statement supersedes the earlier. A term that appears only in an earlier statement is kept but marked `in_final_statement = False`; parties drop terms as they narrow the dispute.

## 3. The check

Three tests measured the parse of the 17 cases with charts, covering 291 terms in their final statements (162 disputed, 129 agreed):

1. **Two independent passes.** A second agent, running a different model, re-extracted every statement. The passes found 285 of the 291 terms in common and agreed on every field of 283: the term, both proposals, the agreed construction, and whether the term is disputed. The two disagreements are rows that pair a short and a long phrase, which one pass split and the other did not.
2. **Verbatim coverage.** Every term and proposal was split into overlapping four-word chunks and looked up in the filing's text. Coverage averaged 0.94 to 1.00 by field. All nine fields below 0.8 in the 17 cases were read against the filing; every one was correct, and coverage fell only because the extractor marked an alternative position with "ALTERNATIVELY:" as instructed, or because a cell ran across a page break.
3. **Hand check.** Every flagged field above was read against its filing. A 25-term random sample with links to each PDF is in the project folder at `markmanator/phase1/handcheck_sample.csv`, for a human spot check.

Counting every term that either pass missed or disputed as an error gives 283 of 291 correct, or 97.3%. The verbatim check found no misreadings, so the true rate is likely higher.

## 4. Rulings

The court's construction was checked the same way against the order's text. Most rulings are verbatim; 25 of 198 fall below 0.8 coverage, nearly all short summaries ("Plain-and-ordinary meaning, disjunctive meaning"), scanned or hand-edited orders, or rulings that take their wording from a bracketed gloss. The `adopted_from` field (plaintiff, defendant, both, neither, none) is a judgment, and the extractors flagged a score of them as close calls; it should not be read as ground truth until Phase 4's equivalence judgments replace it.

Of the 162 disputed terms in the 17 cases' final statements, 123 have a matched ruling. Most of the other 39 the court never reached: the VirtaMove v. Google order decided only the dispositive terms, and the IBM v. Rakuten opinion issued 29 rulings against a 55-term chart. A few miss because one document splits a term the other combines ("periodically monitor / periodically monitored"); the matcher pairs one to one.

## 5. Three cases without charts

| Case | What is missing | What the pipeline used |
| --- | --- | --- |
| 10Tales v. TikTok (cand-5:21-cv-03868) | Exhibit A, which lists the 10 disputed terms | The order's 12 rulings and the proposals it restates |
| Barco v. Yealink (txed-2:23-cv-00521) | Exhibits A and B; the cover filing names different terms from those the court construed | The order's rulings; the statement's six terms carry no defendant proposal |
| Koninklijke Philips v. Quectel (ded-1:20-cv-01707) | The joint chart (D.I. 90-2); only the 113-page joint brief is free. The order also covers a related case whose filings were not fetched | Proposals pieced together from the brief, several paraphrased; adopted_from often undeterminable |

Counted as failures, these three cases bring the pilot-wide rate to about 90%. The choice is between replacing them with cases whose charts are free, which the finder can do from the dockets it already screened, or keeping them with proposals sourced from the orders, which state the proposals in the court's words rather than the parties'.

## 6. Notes for later phases

- Orders often restate proposals as amended at the hearing (PersonalWeb, for example). Candidates record `proposal_source`, so Phase 2 can prefer either source.
- The plan's `outcomes.final_cand_id` is filled only where the court adopted one party's proposal outright; `equivalence_score` waits for Phase 4.
- E.D. Tex. orders are written by Magistrate Judge Payne in most pilot cases, though the docket names Judge Gilstrap; the outcomes table carries the order, so Phase 6 can attribute rulings correctly.
- Pilot data, extractions, and the API response cache are saved in the project folder under `markmanator/data/`, since `data/` stays out of git and this container is temporary.
