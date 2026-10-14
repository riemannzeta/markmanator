# Phase 0 gate report

Date: 2026-10-14. Configuration hash: run `markmanator config`.

**Gate:** data reachable for 20 pilot cases; scoring backends chosen.
**Status:** not passed. The scaffold and the scoring backend decision are done. This build environment could not reach the data sources, so data access is unconfirmed.

## 1. Scaffold

| Item | Status |
| --- | --- |
| uv project, Python 3.13, `markmanator` CLI | Done |
| Versioned YAML holding every λ table, constraint, and threshold | Done: `src/markmanator/config/default.yaml` |
| Configuration hash, model, and prompt ids in each run manifest | Done: `run.json` beside each output |
| Core tables from the plan, stored as Parquet | Done: `src/markmanator/tables.py` |

## 2. Data access

The environment's network policy refused tunnels to every data host (`CONNECT` returned 403):

| Source | Host | Result |
| --- | --- | --- |
| CourtListener REST API and RECAP | www.courtlistener.com | Blocked by network policy |
| USPTO Open Data Portal | api.uspto.gov, data.uspto.gov | Blocked by network policy |
| Google Patents | patents.google.com | Blocked by network policy |
| Hugging Face (open-weight models) | huggingface.co | Blocked by network policy |
| PyPI | pypi.org | Reachable |

Current API versions, access terms, and rate limits therefore remain unverified, and no ingestion connector has been written. The endpoints in the configuration reflect CourtListener's v4 REST API and the USPTO ODP search endpoint as last documented; `markmanator check-access` probes them and reports whether each accepts the configured credentials.

To finish this step:

1. Allow the hosts above in the cloud environment's network settings, or run the probe from a machine with open access.
2. Set `COURTLISTENER_API_TOKEN` and `USPTO_ODP_API_KEY`.
3. Run `uv run markmanator check-access`, then read each source's current terms and rate limits before building its connector.
4. Leave PACER disabled (`sources.pacer.budget_cap_usd: 0`) until a budget is set.

## 3. Scoring backends

**Claude exposes no token log probabilities.** The Messages API documentation available to this build describes structured outputs, effort, and refusal handling but no log-probability output. Claude therefore cannot compute P(passage | m) directly.

**Elicitation backend (built).** Claude agents state ln B for every passage of a pair on an anchored scale, with a reason for each, under a JSON schema enforced by structured outputs (`claude-opus-5-5`, effort `high`). Each agent sees passages in its own order, and half the agents see the pair reversed; the stored value is re-oriented. The prompt tells agents to judge only how likely each drafter would be to write the text, never how much doctrine weights it, so that B stays separate from λ.

Server-side refusal fallback is on by default. Because a fallback substitutes a different model for the agent, every measurement records the model that served it. Setting `scoring.elicitation.fallbacks: null` records refusals as missing measurements instead.

**Likelihood backend (not built).** An open-weight model scored locally would yield true likelihood ratios from a weaker reader. Two obstacles block it here: Hugging Face is unreachable, and the container has no GPU. Choosing the model is still open; a useful model must run on available hardware and must have a training cutoff that can be dated, since the contamination test depends on it.

**Model-family diversity.** With only Claude available, every agent belongs to one family, so the across-family dispersion that the plan treats as the stronger evidence cannot yet be measured. The likelihood backend, or a second provider, would supply a second family.

## 4. Pre-registration

A draft of the falsification criteria, with proposed thresholds, is in `docs/preregistration.md`. The thresholds are proposals awaiting sign-off. They should be committed before any outcome data from Phase 1 is examined.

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
