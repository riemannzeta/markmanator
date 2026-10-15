# Phase 1 gate report

Date: 2026-10-15. Pre-registration committed first, at `b19bb64` (2026-10-15 03:59 UTC), before any adopted construction was read.

**Gate:** 95% of terms parsed correctly.
**Status:** passed. Two independent extraction passes agree on every field of 360 of the 372 terms in the 20 cases' final statements (96.8%), and no misreading turned up in the checks below. Five dockets screened for the pilot lacked a free term chart and were replaced (section 5).

## 1. What was ingested

For each of the 20 pilot cases, `markmanator parse-pilot` fetched every free statement and order filing on the docket, attachments included: the term chart usually sits in an exhibit or appendix that the Phase 0 search did not return.

| Table | Rows | Notes |
| --- | --- | --- |
| terms | 430 | 412 from the statements, 372 of them in each case's final statement; 269 disputed. 18 terms appear only in an order. |
| candidates | 548 | Each side's proposal. 510 come from the statements; 38 come from an order's restatement where the statement lacked them. |
| outcomes | 243 | The court's ruling, matched to a term: 94 construed, 52 agreed, 77 plain meaning, 11 means-plus-function, 6 indefinite, 3 not reached. |

## 2. How terms were parsed

Term charts vary by district, firm, and judge; many orders state their rulings only in prose; two orders are scans, and one carries handwritten edits. No fixed table parser could read them all. An agent therefore reads each case's filings and returns JSON under a schema (`ingest/constructions.py`), following the versioned prompts `extract_statement@0ea94d8d` and `extract_order@3899afbb`. The pipeline stores every extraction before it builds a table, so a rerun needs no model.

No `ANTHROPIC_API_KEY` is set in this environment, so the pilot's extractions came from Claude Code agents following the same prompts and schemas; each extraction records "claude-code-agent-a" or "-b" as its model. With a key, `markmanator parse-pilot --elicit` runs the same prompts through the elicitation backend.

The later statement supersedes the earlier. A term that appears only in an earlier statement is kept but marked `in_final_statement = False`; parties drop terms as they narrow the dispute.

## 3. The check

Three tests measured the parse of the 372 terms in the 20 cases' final statements (231 disputed, 141 agreed):

1. **Two independent passes.** A second agent, running a different model, re-extracted every statement. The passes found 362 of the 372 terms in common and agreed on every field of 360: the term, both proposals, the agreed construction, and whether the term is disputed. Every disagreement comes from splitting or naming a term, not from reading it: one pass split a row that pairs a short and a long phrase and the other did not, or one pass wrote "server (computer or system)" where the other wrote "server".
2. **Verbatim coverage.** Every term and proposal was split into overlapping four-word chunks and looked up in the filing's text. Coverage averaged 0.975 to 1.00 by field. All 15 fields below 0.8 were read against the filing, and every one was correct. Coverage fell because the extractor marked an alternative position with "ALTERNATIVELY:" as instructed, joined a row's several phrases with " / ", or copied a cell that ran across a page break. Six of the 15 are ParkerVision v. LG terms whose chart pages are rotated, so their text layer reads backward; both passes read those pages from the images and agree on all 30 terms.
3. **Hand check.** Every flagged field above was read against its filing. A 30-term random sample of disputed terms (25 from the original 17 cases, 5 from the replacements) with links to each PDF is in the project folder at `markmanator/phase1/handcheck_sample.csv`, for a human spot check.

Counting every term that either pass missed or disputed as an error gives 360 of 372 correct, or 96.8%. The verbatim check found no misreadings, so the true rate is likely higher.

## 4. Rulings

The court's construction was checked the same way against the order's text. Of the 229 rulings long enough to check, 21 fall below 0.8 coverage. Sixteen are from the In re Taasera opinion, whose rulings tables (30 of its 64 pages) carry no text layer; the extractor read them from the page images, and three checked against those images match word for word. The other five are short summaries or rulings that take their wording from a bracketed gloss. The `adopted_from` field (plaintiff, defendant, both, neither, none) is a judgment, and the extractors flagged a score of them as close calls; it should not be read as ground truth until Phase 4's equivalence judgments replace it.

Of the 231 disputed terms in the final statements, 180 have a matched ruling. Most of the other 51 the court never reached: the VirtaMove v. Google order decided only the dispositive terms, the IBM v. Rakuten opinion issued 29 rulings against a 55-term chart, and the Lexos Media v. Amazon order never mentions three of the charted terms. The rest miss because one document splits a term the other combines; Lexos charts four "modifying / transforming" terms that the court decided in one ruling, and the matcher pairs one to one.

## 5. Replaced cases

Five dockets the finder kept had no free term chart: the chart sat in an exhibit that no RECAP user had bought from PACER, so the parties' proposals could come only from the court's restatement. Each is now listed under `pilot.exclude_dockets` in the config, with its reason, and the finder passes over it.

| Excluded | What is missing | Replaced by |
| --- | --- | --- |
| 10Tales v. TikTok (cand-5:21-cv-03868) | Exhibit A, which lists the 10 disputed terms | ParkerVision v. LG (txwd-6:21-cv-00520) |
| Barco v. Yealink (txed-2:23-cv-00521) | Exhibits A and B | In re Taasera (txed-2:22-md-03042) |
| Koninklijke Philips v. Quectel (ded-1:20-cv-01707) | The joint chart (D.I. 90-2) | Lexos Media v. Amazon (txed-2:22-cv-00169) |
| Netlist v. Micron (txed-2:22-cv-00203), a first replacement | Exhibits A1 to A4 of the P.R. 4-5(d) chart | |
| Netlist v. Samsung (txed-2:22-cv-00293), a second replacement | Exhibit 1 of the P.R. 4-5(d) chart | |

The replacements shift the pilot toward Texas: it now holds 10 E.D. Tex., 5 N.D. Cal., 4 W.D. Tex., and 1 D. Del. case. The finder cannot see a missing chart, because its search returns the cover filing but not the exhibits; only `parse-pilot`'s attachment search shows it. Phase 3 needs that screen in the finder before it scales up (see section 6).

## 6. Notes for later phases

- Orders often restate proposals as amended at the hearing (PersonalWeb, for example). Candidates record `proposal_source`, so Phase 2 can prefer either source.
- The plan's `outcomes.final_cand_id` is filled only where the court adopted one party's proposal outright; `equivalence_score` waits for Phase 4.
- E.D. Tex. orders are written by Magistrate Judge Payne in most pilot cases, though the docket names Judge Gilstrap; the outcomes table carries the order, so Phase 6 can attribute rulings correctly.
- The finder should reject a docket whose statement filings, attachments included, carry no term chart. A cover filing of a few pages that names exhibits missing from RECAP is the pattern to catch; five of the first 25 kept dockets had it.
- Pilot data, extractions, and the API response cache are saved in the project folder under `markmanator/data/`, since `data/` stays out of git and this container is temporary.
