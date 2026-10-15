# Phase 0 gate report

Date: 2026-10-14. Configuration hash: run `markmanator config`.

**Gate:** data reachable for 20 pilot cases; scoring backends chosen.
**Status:** data access passed on 2026-10-14; the backend choice stands as in section 3, with the likelihood model still open. `markmanator find-pilot` found 20 software cases whose statement, order, and patent text are all free to fetch.

## 1. Scaffold

| Item | Status |
| --- | --- |
| uv project, Python 3.13, `markmanator` CLI | Done |
| Versioned YAML holding every λ table, constraint, and threshold | Done: `src/markmanator/config/default.yaml` |
| Configuration hash, model, and prompt ids in each run manifest | Done: `run.json` beside each output |
| Core tables from the plan, stored as Parquet | Done: `src/markmanator/tables.py` |

## 2. Data access

### Sources, as checked on 2026-10-14

| Source | What it supplies | Access | Limits |
| --- | --- | --- | --- |
| CourtListener v4 REST API | RECAP search, dockets, filing metadata | `Authorization: Token <key>`; `COURTLISTENER_API_TOKEN` or `COURTLISTENER_API_KEY` | Free accounts: 5 a minute, 50 an hour, 125 a day, on rolling windows (CourtListener API docs). Members get more. |
| CourtListener storage bucket | PDFs of filings already in RECAP | Public; no key | Not counted against API limits |
| USPTO Open Data Portal | CPC classes, filing and grant dates; grant full-text XML (claims and description); file-wrapper document lists with PDF links | `X-API-KEY`; `USPTO_ODP_API_KEY` | None published that we found; the configuration assumes 60 a minute, the limit on USPTO's other keyed APIs |
| PACER | Filings not in RECAP | Disabled | `budget_cap_usd: 0` |

The free CourtListener allowance shapes the design. Its 125 daily requests would not stretch to Phase 5's 200 cases if every docket cost a request, so the connector leans on the search engine, which nests each docket's matching filings under one result: a page of 20 dockets costs one request. Every response is cached on disk and every request time is logged, so reruns cost nothing and separate runs share one budget. The minute window is set one under the published five, because the server's window ran ahead of ours and returned a 429 at four requests; the client also backs off and retries on a 429. A paid membership would lift the limits; `rate_limits` in an overlay should then match the account.

Google Patents answered 503 and the CourtListener help wiki was unreachable from this environment; neither is needed, since the USPTO serves the full text and the API limits are quoted above from CourtListener's documentation.

### Pilot cases

`markmanator find-pilot` searched RECAP in each of the four districts for joint claim construction statements and claim construction orders that are free to download, four pages of 20 dockets per query. It paired the two on 49 dockets and screened them in turn, alternating districts and taking the most recent orders first:

| Outcome | Dockets |
| --- | --- |
| Kept | 20 |
| Asserted patents not in a software CPC subclass (G06F, G06Q, H04L, G06N, first-listed symbol) | 21 |
| No cited patent number matched a USPTO record | 4 |
| Statement or order unreadable as text (likely scans) | 3 |
| Same patent as a case already kept | 1 |

For each kept case, the finder downloaded the statement (main filing and any exhibits the search returned), the order, and the grant XML of every asserted software patent: 28 statement filings, 22 orders, and full text for 59 of 60 patents. The one gap, U.S. 6,697,861 (granted 2004), has no grant XML in the ODP record. A patent counts as asserted when the filings refer to it by short form ("the '814 patent") at least three times; this keeps prior art that an order merely cites out of the table.

| Case | Name | Software patents | Order date |
| --- | --- | --- | --- |
| cand-5:18-md-02834 | In re PersonalWeb Technologies | 4 | 2019-08-16 |
| cand-4:22-cv-01490 | Valjakka v. Netflix | 2 | 2022-12-13 |
| cand-5:21-cv-03868 | 10Tales v. TikTok | 1 | 2023-08-14 |
| cand-3:14-cv-04908 | Finjan v. Palo Alto Networks | 4 | 2024-06-14 |
| cand-5:23-cv-03264 | Entangled Media v. Dropbox | 2 | 2024-09-04 |
| cand-5:25-cv-00860 | VirtaMove v. Google | 3 | 2026-10-13 |
| ded-1:21-cv-00461 | IBM v. Rakuten | 5 | 2023-06-01 |
| ded-1:20-cv-01707 | Koninklijke Philips v. Quectel Wireless | 1 | 2026-02-25 |
| txed-2:23-cv-00129 | MOSAID Technologies v. MediaTek | 1 | 2024-07-31 |
| txed-2:23-cv-00454 | Cobblestone Wireless v. Cisco | 1 | 2024-12-06 |
| txed-4:23-cv-01147 | R2 Solutions v. Databricks | 1 | 2024-12-10 |
| txed-2:23-cv-00352 | Headwater Research v. Verizon | 3 | 2025-01-21 |
| txed-2:23-cv-00521 | Barco v. Yealink | 5 | 2025-03-25 |
| txed-2:24-cv-00124 | Adaptive Spectrum and Signal Alignment v. Charter | 6 | 2025-03-31 |
| txed-2:24-cv-00093 | VirtaMove v. Hewlett Packard Enterprise | 4 | 2025-07-23 |
| txed-2:25-cv-00700 | NovaCloud Licensing v. IBM | 6 | 2025-10-08 |
| txed-2:24-cv-00637 | Cloud Byte v. Dell | 4 | 2025-11-10 |
| txwd-1:25-cv-00236 | K.Mizra v. Google | 2 | 2025-10-28 |
| txwd-7:25-cv-00222 | Malikie Innovations v. MARA Holdings | 6 | 2026-03-12 |
| txwd-7:25-cv-00184 | Redstone Logics v. NVIDIA | 1 | 2026-04-06 |

Outputs, all under the git-ignored `data/`: `data/pilot/cases.parquet` (the plan's cases table, plus docket id, name, order date, and other cited patents), `pilot_documents.parquet`, `pilot_patents.parquet`, `pilot_screen.parquet` (why each docket was kept or dropped), and `run.json`. Building and running the finder cost 34 CourtListener requests (33 search pages and one retry after a 429) and about 220 USPTO requests; a rerun from the cache costs none.

### What the pilot does not yet cover

1. **Every order postdates Phillips.** RECAP holds few free filings from before 2005, so the plan's split before and after Phillips cannot come from this source without PACER purchases. The pre-Phillips half of the Phase 5 corpus needs a budget, or opinions that quote the parties' proposals.
2. **E.D. Texas dominates** (9 of 20), and its cases mostly carry Judge Gilstrap's name although Magistrate Judge Payne writes many of the orders. Revealed-λ clustering by judge (criterion B2) must read the judge from the order, not the docket.
3. **Statements may be incomplete.** The search returns at most three matching filings per docket, so some statement exhibits, which often hold the disputed-term chart, may be missing. Phase 1 should list each docket's entries for the statement and fetch its attachments.
4. **Most orders are recent.** Eleven of the 20 issued in 2025 or 2026, which favors a post-training-cutoff test split but leaves few older cases for the memorization check.
5. **CPC is a coarse screen.** Some kept patents (for example, processor power management) are hardware-adjacent; the plan's agent review should confirm "software."

## 3. Scoring backends

**Claude exposes no token log probabilities.** The Messages API documentation available to this build describes structured outputs, effort, and refusal handling but no log-probability output. Claude therefore cannot compute P(passage | m) directly.

**Elicitation backend (built).** Claude agents state ln B for every passage of a pair on an anchored scale, with a reason for each, under a JSON schema enforced by structured outputs (`claude-opus-5-5`, effort `high`). Each agent sees passages in its own order, and half the agents see the pair reversed; the stored value is re-oriented. The prompt tells agents to judge only how likely each drafter would be to write the text, never how much doctrine weights it, so that B stays separate from λ.

Server-side refusal fallback is on by default. Because a fallback substitutes a different model for the agent, every measurement records the model that served it. Setting `scoring.elicitation.fallbacks: null` records refusals as missing measurements instead.

**Likelihood backend (not built).** An open-weight model scored locally would yield true likelihood ratios from a weaker reader. Hugging Face is now reachable, but the container has 4 CPUs and no GPU, so only a small model could run here. Choosing the model is still open; a useful model must run on available hardware and must have a training cutoff that can be dated, since the contamination test depends on it.

**Model-family diversity.** With only Claude available, every agent belongs to one family, so the across-family dispersion that the plan treats as the stronger evidence cannot yet be measured. The likelihood backend, or a second provider, would supply a second family.

**Credentials for scoring.** The cloud environment holds no `ANTHROPIC_API_KEY`, so the elicitation backend cannot run there yet.

## 4. Pre-registration

A draft of the falsification criteria, with proposed thresholds, is in `docs/preregistration.md`. The thresholds are proposals awaiting sign-off. They should be committed before any outcome data from Phase 1 is examined.

The pilot's claim construction orders are now on disk. The finder read them only for patent numbers; nobody has read the adopted constructions. Phase 1's hand check of term parsing reads the statements, not the orders, but matching terms to adopted constructions will expose outcomes, so the sign-off should come first.

## 5. Built ahead of later phases

These parts need no data, so they were built and tested now on a synthetic term:

- Phase 2: per-channel scores fitted from pairwise Bayes factors, regimes, normalization, the λ sweep, and doctrinal determinacy computed exactly by linear programming. A test confirms that posteriors reproduce exactly from stored Parquet tables, which is the Phase 2 gate on synthetic data.
- Phase 3: agent dispersion within and across model families, paraphrase stability with the gate summary, loop coherence (including Condorcet-style majority cycles), channel disagreement, and signal-to-noise.

## 6. Decisions for review

1. **Definition and disclaimer pinned at λ = 1** in every regime. The plan's constraint "λ\_def > … > 0" admits weights arbitrarily close to zero, so even an express definition would never make a term doctrinally determined. Pinning follows the rule that lexicography and disavowal govern (Phillips, 415 F.3d at 1316; Texas Digital, 308 F.3d at 1204). Under the Bayesian regime every channel is tied to that pin, so its admissible region is one point.
2. **Texas Digital ordinal constraints** (definition ≈ disclaimer > extrinsic > embodiment) are proposed here; the plan gives constraints only for Phillips.
3. **Pairwise measurements become per-candidate scores by least squares** (HodgeRank). With coherent measurements this matches the plan's "score every construction against the same spec"; with incoherent ones it projects onto the nearest coherent set and reports the residual.
4. **Priors pool geometrically**: each agent's log probabilities are averaged, then renormalized. Elicited probabilities below 10⁻⁴ are raised to that floor, since a zero prior lets no evidence revive a construction.
5. **Non-discriminating evidence is recorded as log B = 0**, never omitted. A missing measurement means "not measured," and the scorer rejects comparison graphs that leave candidates disconnected.
