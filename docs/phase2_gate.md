# Phase 2 gate report

Date: 2026-10-16. Code: draft PR #3 (`markmanator score-pilot`) with the fixes in PR #4.

**Gate:** posteriors reproduce exactly from stored measurements under every regime.
**Status:** passed. Rebuilt offline from the stored responses alone, every input table matches the original byte for byte, and all 846 posterior rows (141 terms, 2 candidates, 3 regimes) match to the last bit. The first attempt failed on 10 rows by one unit in the last place; section 3 explains why and how the fix works.

## 1. What was scored

`score-pilot` scored every disputed term in the 20 pilot cases whose two party proposals each state a meaning and whose patent text could be found.

| | Terms | Notes |
| --- | --- | --- |
| Scored | 141 | 19 cases, 50 patents |
| Passed over | 90 | 50 where one side proposes only indefiniteness; 14 whose patent the filings do not identify; 26 on six patents with no USPTO grant text |

Five agents (`claude-a` to `claude-e`, all `claude-opus-5-5` at high effort) read each term. Three use the plain Bayes factor prompt and two the adversarial one, and each sees the patent's passages in its own fixed order. Every agent stated an ordinary-usage prior and a dictionary prior for both proposals, then listed the passages it found discriminating, each with a log Bayes factor and a reason. A passage an agent left unlisted counts as log B = 0. Agents then tagged the channel of every passage that any agent had listed.

| Requests | Count |
| --- | --- |
| Bayes factor | 705 |
| Prior (ordinary and dictionary) | 1,410 |
| Channel | 250 |

No request was refused, so the fallback model never served one. The run cost $111.95: $54 for writing patents into the prompt cache, $38 for output, $17 for uncached input, and $3 for cache reads. Each agent writes a patent's passages to the cache once, and later terms on that patent read them back for a tenth of the price, so a patent with one term costs far more per term than a patent with ten. The run stopped once at the account's monthly spend limit and resumed after it was raised; stored responses meant the rerun paid only for what was missing.

## 2. The check

The gate asks whether anyone holding the stored measurements gets the same posteriors. Two tests answer it.

1. **Same tables, run twice.** `markmanator aggregate --data data/pilot/scoring --check` recomputes the posteriors from the stored tables and compares them with `aggregate/posteriors.parquet`. All 846 rows match, `probability` compared with `np.array_equal`.
2. **Tables rebuilt from responses.** Every model response sits on disk under a hash of its agent and request. `score-pilot --offline`, run without an API key on a copy of the responses, rebuilt the five input tables (`candidates`, `passages`, `measurements`, `priors`, `channel_votes`), and each matches the original file byte for byte. `aggregate --check` on the rebuilt tables then matches the stored posteriors in all 846 rows.

Under each regime the sweep draws 4,000 λ vectors from a fixed seed (20051005), so the determinacy flags and win shares reproduce as well.

## 3. What the check caught

The first offline rebuild failed. The rebuilt tables held the same rows as the originals, but in a different order: the scorer ran requests on a thread pool and assembled the tables in whatever order the requests finished. Floating-point addition depends on order, so 10 of the 846 posteriors differed by 2.2 × 10⁻¹⁶. The scorer now sorts results by job label before it builds a table. A test that failed five times out of five without the sort passes with it.

Two faults in the elicitation itself also turned up. Both are fixed, and neither changed the price of the run.

- **Dropped patent prefixes.** Passage ids take the form `9198042:p0062`. In 14 of the 705 Bayes factor responses (2%), the agent dropped the `9198042:` prefix from every id it cited. Before the fix, the scorer discarded all 163 of those citations and recorded the passages as log B = 0, so the agent appeared to find no evidence at all for that term. The scorer now restores a prefix when exactly one listed id ends with the cited id. Thirty channel requests were added for the 12 passages this recovered.
- **Broken streams.** Nine requests failed when the server closed a response stream partway through. The SDK retries failed requests but not broken streams, so the backend now retries those up to three times.

## 4. What the posteriors look like

The adopted constructions were not read in Phase 2. Accuracy waits for Phase 5 and its pre-registered criteria. Read the figures below as descriptions of the measurements, not as evidence that they track courts.

| Regime | Median top posterior | Top ≥ 0.9 | Top < 0.6 | Ranking determinate across λ |
| --- | --- | --- | --- | --- |
| Bayesian | 0.88 | 46% | 11% | 100% (a single λ point) |
| Phillips | 0.73 | 22% | 25% | 46% |
| Texas Digital | 0.68 | 12% | 28% | 48% |

All three regimes rank the same proposal first on 101 of the 141 terms (72%). Phillips and Texas Digital pull posteriors toward 0.5 because they discount the embodiment passages that make up most of the evidence.

- **Evidence per term.** Each term kept 5 to 66 discriminating passages (median 14). Agents' log Bayes factors are small: the median magnitude is 0.3, a fifth exceed 0.5, and only eight of the 8,071 nonzero measurements exceed 5.
- **Agreement among agents.** Of the 2,498 term-passage pairs that any agent listed, all five agents listed 906 and only one agent listed 593. When several agents list a passage, 96% of them agree on which proposal it favors.
- **Channels.** Agents tagged 961 of the 1,762 discriminating passages as embodiments, 405 as other claims, 178 as describing the present invention, 115 as background, and 97 as definitions. Five were disclaimers and one extrinsic. The five agents' tags agree on 98% of votes on average.
- **Priors.** Ordinary and dictionary priors look alike, ranging from 0.12 to 0.88 with an interquartile range of 0.35 to 0.65. No agent gave a prior near the 10⁻⁴ floor.

## 5. Notes for Phase 3

- Paraphrase stability and agent dispersion are the next gate. The median |log B| of 0.3 sets a low bar for noise to overwhelm, and the 593 passages that only one agent listed are where dispersion should show first.
- Embodiment passages dominate the evidence, so the λ weight on embodiments decides most rankings under Phillips and Texas Digital. The revealed-λ estimates in Phase 6 will test that weight directly.
- Under Phillips, 54% of rankings flip somewhere in the admissible λ region. That share is a property of the constraints as much as of the evidence, and it belongs in any report of a Phillips ranking.
- The prefix fault suggests listing passages under ids an agent cannot shorten (plain sequence numbers per request, mapped back afterwards) the next time the prompt changes. The prompt was left alone here to keep `bayes_factor@5487e78c` fixed for the gate.
- A full rerun costs about $110 at current prices, and a rerun from stored responses costs nothing. Responses, tables, and aggregates are saved in the project folder at `markmanator/data/pilot/scoring/`; `data/` stays out of git.
