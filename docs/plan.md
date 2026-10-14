# Markmanator: Project Plan

Oct 13, 2026 · @Michael Frank Martin

## Purpose and scope

The Markmanator ranks competing constructions of a disputed claim term and reports which is most probable, with an honest measure of how much that ranking can be trusted. It treats claim construction as Bayesian updating: ordinary meaning supplies the prior odds, the intrinsic record supplies Bayes factors, and a policy parameter λ sets how much weight each kind of evidence receives.

The Markmanator produces four outputs for each disputed term:

1. A posterior distribution over candidate constructions, including constructions neither party proposed.
2. The posterior's sensitivity to λ, showing whether doctrine determines the answer or leaves it open.
3. Flags for terminology mismatch between claims and spec, and for noisy Bayes factor estimates.
4. When a litigated outcome exists, a comparison against the court's actual construction.

Scope for version 1: software patents litigated in U.S. district courts, with Federal Circuit review where available. The tool is a research instrument, not a litigation oracle. Its probabilities mean "predicted odds under stated doctrinal weights," not "what the drafter actually meant."

## The model

The tool starts from the meaning a claim term carries in ordinary usage, then adjusts it by how strongly the specification favors one construction over another. In proportional form:

```latex
P(m \mid \text{claim}, \text{spec}) \propto P(m \mid \text{claim}, \text{ordinary usage}) \times P(\text{spec} \mid m)^{\lambda}
```

Comparing two constructions m1 and m2 cancels the normalizing constant and gives the odds form, following Grant Sanderson's presentation of Bayes' rule:

```latex
O_{\text{post}} = O_{\text{ord}} \times B^{\lambda}, \qquad B = \frac{P(\text{spec} \mid m_1)}{P(\text{spec} \mid m_2)}
```

Read B aloud as: how much more likely a drafter who meant m1 would be to write this spec than a drafter who meant m2. Passages both drafters would write equally readily cancel, so only discriminating passages move the odds.

In log odds, updates add, and each kind of passage k gets its own weight:

```latex
\log O_{\text{post}} = \log O_{\text{ord}} + \sum_k \lambda_k \log B_k
```

**Prior.** The ordinary-usage prior comes from what a language model learned in training, elicited with the claim language but without the spec. The legal standard is meaning to a person of ordinary skill at the filing date, and model training postdates most filings. Version 1 accepts that gap and records it; later versions can substitute period dictionaries or date-restricted technical corpora.

**Normalization.** For a set of candidates, posterior probabilities come from normalizing prior × likelihood^λ over the set, computed in log space with log-sum-exp. Every construction is scored against the same full spec, so pairwise odds stay coherent: the odds around any loop multiply to 1.

**Signs.** A Bayes factor below 1 has a negative log and lowers the odds of m1. Probabilities stay between 0 and 1; a negative log posterior odds means only that m1 is now less probable than m2.

## Who controls what: drafters move B, policy sets λ

The drafter of the spec controls the evidence; the court controls the weight. The two levers are independent, and the posterior must reflect both.

| Lever | Who sets it | How it moves | Effect on posterior |
| --- | --- | --- | --- |
| Prior odds | Drafter, by choosing claim words | Broad or narrow ordinary meaning | Sets the starting point |
| Bayes factor B | Drafter, by writing the spec | Definitions and disclaimers push log B toward ±∞; consistent ordinary usage keeps B near 1 or aligned with the prior | Moves the odds by the evidence |
| Weight λ\_k | Court, by doctrine | Fixed per regime and passage type | Scales each kind of evidence |

An express definition makes the spec nearly impossible under the rival construction. Log B grows so large that λ log B swamps the prior for any λ above zero. The result resembles a high λ, but the drafter achieved it by producing an extreme Bayes factor, not by changing the weight. A disclaimer works the same way in the opposite direction.

Conversely, a choice of λ leaves the drafter's choices untouched. Whether a spec contains a definition or disclaimer is a fact about the text, and B records it under any regime.

The drafter's one indirect influence on weight is channel selection. Writing "as used herein, X means…" routes evidence into the definition channel, which doctrine weights most heavily. The drafter cannot set any λ\_k but can choose which λ\_k applies.

**Implementation rule.** The pipeline computes and stores B for every passage before any λ is applied. λ enters only at aggregation, so the same Bayes factors can be re-weighted under every regime without re-querying models.

**Stated assumption.** Independence holds within a single case. Across time, drafters adapt to the regime in force, so specs written after Phillips (2005) may differ systematically from earlier ones. The validation set records filing dates so this can be tested.

## λ: regimes, channels, and suggested defaults

λ is an independent parameter the user can set directly, with defaults indexed on two axes. The **regime** is the doctrinal framework: Phillips, Texas Digital, or plain Bayesian. The **channel** is the kind of passage the evidence comes from. The regime chooses a table of weights; each passage's channel chooses the row.

The regimes differ in rationale as well as weight. Texas Digital (Fed. Cir. 2002) began from dictionaries, aiming at cheap, predictable public notice; the spec could override only through clear definition or disclaimer. Phillips (Fed. Cir. 2005, en banc) rejected that approach because dictionaries detach terms from the invention and invite overbroad claims. In transaction-cost terms, low λ lowers the public's cost of reading claims; high λ ties scope to disclosure and discourages overclaiming.

Suggested defaults. These are starting hypotheses, not values derived from precedent; the validation phase estimates revealed weights and revises them.

| Channel | Bayesian | Phillips | Texas Digital |
| --- | --- | --- | --- |
| Express definition (lexicography) | 1.0 | 1.0 | 1.0 |
| Clear disclaimer or disavowal, spec or prosecution | 1.0 | 1.0 | 1.0 |
| "The present invention is…" characterizations | 1.0 | 0.8 | 0.3 |
| Other claims (differentiation, consistency) | 1.0 | 0.7 | 0.5 |
| Prosecution history, other statements | 1.0 | 0.6 | 0.4 |
| Background and problem solved | 1.0 | 0.5 | 0.2 |
| Preferred embodiments and examples | 1.0 | 0.3 | 0.1 |
| Extrinsic: dictionaries, treatises, experts | 1.0 | 0.2 | 0.8 |

Under Texas Digital, dictionary definitions also shape the prior itself. The tool supports this with a dictionary-anchored prior option.

**Ordinal constraints.** Precedent fixes orderings more firmly than numbers. For each regime the tool stores the constraints, for Phillips roughly λ\_def ≈ λ\_disclaimer > λ\_present-invention > λ\_embodiment > 0. A sensitivity sweep samples every λ vector satisfying them.

**Doctrinal determinacy.** If the top-ranked construction holds across the whole admissible region, the tool reports the term as doctrinally determined. If the ranking flips inside it, the tool reports the term as open and shows the λ boundary where it flips.

**Passage classification.** An agent ensemble tags each discriminating passage with its channel. Disagreement about the channel is itself recorded, since a passage tagged "definition" by some agents and "embodiment" by others can swing the result.

## Candidate generation

The tool scores the parties' proposals against an expanded set of alternatives, because courts often adopt neither party's construction. Normalizing over only two proposals would force all probability onto options the court may reject.

**Seed set.** Each party's proposed construction, taken from the joint claim construction statement, plus "plain and ordinary meaning, no construction needed" when either party asks for it.

**Generated alternatives.** An agent ensemble proposes further constructions along deliberate axes:

- Broadest reasonable reading of the claim language alone.
- Narrowest reading tied to the preferred embodiment.
- Intermediate readings that keep one limitation from the spec but not another.
- A reading built from the spec's own terminology, where it differs from the claims.
- A dictionary-anchored reading, for the Texas Digital regime.
- Constructions a neutral court might write, prompted without the parties' briefs.

**Deduplication.** Agents judge pairwise semantic equivalence between candidates; candidates judged equivalent by a clear majority merge. Equivalence judgments carry their own dispersion score, since "same meaning" is itself contestable.

**Stopping rule.** Generation continues in rounds until adding candidates changes no existing candidate's posterior by more than a set tolerance, default 0.02. If posteriors keep shifting after five rounds, the tool flags the candidate set as incomplete.

**Residual mass.** The tool reports an estimate of probability left to unlisted constructions, from how much each round's new candidates absorbed. Reported probabilities are labeled as conditional on the listed set.

**Validation hook.** For litigated terms, the tool records whether the court's adopted construction falls within the candidate set, judged by equivalence. Coverage below about 80% would mean the generator, not the scorer, limits accuracy.

## Terminology mismatch and bifurcated Bayes factors

When the claims use one term and the spec consistently uses another, the spec speaks to the claim term only through a hidden judgment: are the two terms the same? The tool makes that judgment an explicit variable s and computes the Bayes factor under each branch:

```latex
B = \frac{P(\text{spec} \mid m_1, \text{same})\,p + P(\text{spec} \mid m_1, \text{diff})\,(1-p)}{P(\text{spec} \mid m_2, \text{same})\,p + P(\text{spec} \mid m_2, \text{diff})\,(1-p)}
```

where p is the probability that the claim term and its spec counterpart are synonymous.

**Detection.**

1. Extract each disputed claim term and count its literal occurrences in the spec.
2. If the term is absent or rare, propose parallel spec terms by embedding similarity and by asking agents which spec term describes the same element.
3. Flag the term as mismatched when a parallel term occurs far more often than the claim term, default ratio 5:1.

**Branch scoring.** Each agent states its own p and computes B under both branches. The "diff" branch scores only passages that bear on the claim term directly, which usually yields a Bayes factor near 1.

**Bifurcation flag.** Readers tend to settle s one way rather than holding it at 50/50, so the distribution of agent judgments should be checked for two camps. The tool flags a term as bifurcated when at least 25% of agents fall on each side of p = 0.5 and the two branch Bayes factors differ by more than one natural-log unit. A dip test on the per-agent log B values supplements the threshold rule.

**Reporting.** For a bifurcated term, the tool reports three posteriors: conditional on "same," conditional on "diff," and mixed. A single mixed number would hide the fact that the answer turns on one contestable judgment.

**Evidence about s itself.** A deliberate change of words is evidence that the drafter meant something different, the logic of claim differentiation. Agents record whether the spec ever links the terms explicitly, for example "the fastener, or coupling member." An explicit link pushes p toward 1; unexplained switching leaves p open.

**Strategic breadth.** The tool records whether the claim term's ordinary meaning is broader than the spec term's. Systematic breadth gaps would signal correlation between prior and Bayes factor, which the multiplicative model ignores.

## Measurement noise: dispersion and coherence

Every Bayes factor is measured several times, by different agents and prompts, so the tool can report how noisy each measurement is. Four diagnostics run on every term.

| Diagnostic | What it measures | Flag when (default) |
| --- | --- | --- |
| Agent dispersion | Spread of log B across agents for the same pair and passages | SD of log B exceeds half of \|mean log B\|, or exceeds 1.0 |
| Paraphrase stability | Spread of log B across equivalent restatements of the same construction | Paraphrase SD exceeds the gap between rival constructions |
| Loop coherence | Sum of log odds around each three-construction loop; zero if coherent | \|sum\| exceeds 0.5 |
| Channel disagreement | Share of agents assigning a passage to a different channel | More than 30% disagree |

**Ensemble design.** At least five agents per measurement, varying model, prompt template, and passage order. Agents score independently, with no access to one another's outputs.

**Signal-to-noise.** For each term, the tool reports the ratio of |mean log posterior odds| to its standard error across agents. Terms below 2 are reported as noisy, whatever their point estimate.

**Incoherence sources.** When loops fail to close, the tool reports which cause fits: different evidence across pairs, inconsistent pairwise prompting, or synonym branches resolved differently per pair. Coherent individual agents with cycling majority votes indicate Condorcet-style aggregation, not measurement error.

**Correlated errors.** Agents sharing training data err together, so agreement overstates reliability. The tool tracks dispersion separately within and across model families, and treats across-family agreement as the stronger evidence.

**Reliability is not validity.** Low dispersion means the agents agree with one another. Whether they agree with courts is tested separately, in validation.

## Validation against litigated software patent cases

The tool is tested against constructions that judges actually adopted, with λ fixed from doctrine rather than fitted to outcomes. Outcomes then serve as a test of the model, not as its training target.

**Sources to ingest.** Claude Code should verify current access terms, API versions, and rate limits before building each connector.

| Material | Primary source | Fallback |
| --- | --- | --- |
| District court dockets, joint claim construction statements, Markman briefs and orders | CourtListener REST API and RECAP archive (Free Law Project) | PACER, per-page fees; budget cap required |
| Federal Circuit opinions reviewing constructions | CourtListener opinions; Federal Circuit website | Google Scholar case law, manual |
| Patent text and claims | USPTO Open Data Portal; Google Patents | Full-text PDFs |
| Prosecution histories | USPTO Patent Center file wrappers | Omit channel if unavailable |

**Case selection.**

1. Software patents, identified by CPC classes such as G06F, G06Q, H04L, and G06N, then confirmed by agent review.
2. Districts with patent local rules requiring joint claim construction statements, starting with N.D. Cal., E.D. Tex., D. Del., and W.D. Tex. These statements list each disputed term with both parties' proposals in structured form.
3. Version 1 target: about 200 cases and 800 disputed terms, split before and after Phillips (2005).

**Ground truth.** Each term records the district court's construction and, where reviewed, the Federal Circuit's. The final construction is the reference. District-versus-Federal Circuit disagreement provides a human baseline: the tool's accuracy at predicting the Federal Circuit is compared against the district judge's.

**Easy cases.** Terms the parties agreed on appear in the same statements. They form a calibration set for unlitigated, easy constructions, offsetting selection bias: parties litigate the terms they cannot predict, so disputed terms cluster near 50/50.

**Training contamination.** Models may have read the Markman orders in training. The primary test set uses decisions issued after each model's training cutoff. A secondary check compares accuracy before and after the cutoff; a large drop signals memorization.

**Metrics.**

- Top-1 match: whether the highest-posterior candidate is equivalent to the adopted construction.
- Log loss and Brier score on the posterior assigned to the adopted construction.
- Calibration curve: predicted probability against observed frequency, by decile, with recalibration by isotonic regression.
- Candidate coverage: share of adopted constructions present in the candidate set.
- Flag value: whether bifurcated and noisy terms show higher reversal rates and lower accuracy.

**Revealed λ.** For each ruling, compute the range of λ vectors consistent with the adopted construction, holding prior and Bayes factors fixed. Overlapping ranges across cases support one doctrinal λ. Empty intersections mean the court departs from its stated weights or the weights were never coherent. Ranges clustering by judge or panel mean λ belongs to judges rather than doctrine.

## Architecture, repo layout, and data schema

The tool is a Python library with a command-line interface, managed with uv, using Pandas for analysis and Matplotlib for figures. A Django front end can follow once the pipeline is validated.

**Pipeline.** Each stage writes its results to disk, so later stages rerun without re-querying models.

1. Ingest: fetch the patent, claims, prosecution history, and joint claim construction statement.
2. Segment: split the spec into passages and tag each with a channel.
3. Generate: build the candidate set and deduplicate it.
4. Detect: flag terminology mismatches and propose parallel spec terms.
5. Score: elicit priors and per-passage Bayes factors from the agent ensemble.
6. Aggregate: apply λ by regime and channel, normalize, and run the sensitivity sweep.
7. Diagnose: compute dispersion, paraphrase stability, loop coherence, and bifurcation flags.
8. Validate: compare against adopted constructions and estimate revealed λ.

**Two scoring backends.** As far as I know, the Claude API does not expose token log probabilities; Claude Code should verify this first.

- *Likelihood backend:* an open-weight model run locally scores log P(passage | "the drafter meant m") directly. It yields true likelihood ratios, from a weaker reader.
- *Elicitation backend:* Claude agents estimate log B for each passage on a stated scale, with reasons. It yields stronger legal reading, from judgments rather than likelihoods.

Running both on the same terms tests whether elicited and computed Bayes factors agree.

**Repo layout.**

```text
claim-ranker/
  pyproject.toml          # uv-managed
  src/claim_ranker/
    ingest/               # courtlistener.py, uspto.py, jccs_parser.py
    segment/              # passages.py, channels.py
    candidates/           # generate.py, dedupe.py, stopping.py
    mismatch/             # detect.py, branches.py
    scoring/              # prior.py, bayes_factor.py, backends/
    aggregate/            # regimes.py, lambda_tables.yaml, sweep.py
    diagnostics/          # dispersion.py, paraphrase.py, loops.py, bimodality.py
    validate/             # metrics.py, calibration.py, revealed_lambda.py
    cli.py
  data/raw/  data/interim/  data/processed/
  notebooks/  tests/  reports/figures/
```

**Core tables.**

| Table | Key fields |
| --- | --- |
| cases | case\_id, court, judge, filing\_date, patent\_no, cpc\_classes, phillips\_era |
| terms | term\_id, case\_id, claim\_text, disputed, agreed\_construction, mismatch\_flag, parallel\_spec\_term |
| candidates | cand\_id, term\_id, text, source (party\_a, party\_b, generated, court), axis, cluster\_id |
| passages | passage\_id, patent\_no, text, channel, channel\_agreement |
| measurements | meas\_id, term\_id, cand\_a, cand\_b, passage\_id, agent\_id, model\_family, prompt\_id, paraphrase\_id, synonym\_branch, p\_same, log\_bf |
| priors | term\_id, cand\_id, agent\_id, log\_prior, prior\_source |
| posteriors | term\_id, cand\_id, regime, lambda\_vector\_id, log\_odds, probability, determinate\_flag |
| outcomes | term\_id, district\_construction, cafc\_construction, final\_cand\_id, equivalence\_score |

**Configuration.** λ tables, ordinal constraints, and every threshold in this plan live in versioned YAML. Each run records the configuration hash, model versions, and prompts, so any result can be reproduced.

## Build phases

The build starts by testing the assumptions most likely to kill the project, then widens. Each phase ends at a gate that must pass before the next begins.

1. **Phase 0: Scaffold and check fatal assumptions.** Set up the uv project and configuration. Confirm data access through CourtListener and USPTO, and whether any available model exposes log probabilities. Pre-register the falsification criteria in the final section. *Gate: data reachable for 20 pilot cases; scoring backends chosen.*
2. **Phase 1: Pilot corpus.** Ingest 20 software cases with joint claim construction statements and adopted constructions. Hand-check parsing of disputed terms and proposals. *Gate: 95% of terms parsed correctly.*
3. **Phase 2: Core scoring.** Elicit priors and passage-level Bayes factors for party proposals only. Implement regimes, λ tables, normalization, and the sensitivity sweep. *Gate: posteriors reproduce exactly from stored measurements under every regime.*
4. **Phase 3: Diagnostics first.** Run paraphrase stability and agent dispersion on the pilot before adding features. *Gate: paraphrase SD smaller than the gap between rival constructions on most terms. If this fails, stop and redesign the scoring prompts.*
5. **Phase 4: Candidates and mismatch.** Add candidate generation, deduplication, the stopping rule, mismatch detection, and branch scoring. *Gate: adopted construction falls in the candidate set for at least 80% of pilot terms.*
6. **Phase 5: Full validation.** Scale to about 200 cases with a post-training-cutoff test split. Compute accuracy, calibration, coverage, and flag value. *Gate: results written up against the pre-registered criteria, whether favorable or not.*
7. **Phase 6: Revealed λ and reporting.** Estimate revealed weights, test for panel clustering, compare eras, and revise default λ tables. Produce per-term reports and, optionally, a Django interface.

Each phase should give Claude Code a fresh session with this plan, the configuration, and the prior phase's gate report.

## Risks, assumptions, and falsification criteria

The highest-impact risk is that the tool produces confident numbers that carry no information. The plan therefore names in advance the results that would show the approach fails.

**Results that would falsify the approach.**

- Paraphrase instability swamps differences between constructions on most terms. Then model-derived Bayes factors carry no usable signal, not even ordinal.
- Recalibrated posteriors still show a flat calibration curve. Then the rankings do not track judicial outcomes.
- Low agent dispersion fails to predict accuracy. Then the agents agree with one another without agreeing with courts.
- Accuracy collapses on post-cutoff cases. Then apparent skill on older cases was memorization.
- The tool predicts the Federal Circuit no better than the district judge does. Then it adds nothing to the human baseline.

**Results that would falsify parts of the model.**

- Revealed λ ranges have empty intersections across cases: no single doctrinal weighting exists.
- Revealed λ clusters by panel: weights belong to judges, and doctrine-fixed defaults mislead.
- Implied weights treat mild spec hints and express definitions alike once B is accounted for, or behave as a threshold: the power-law form of λ is wrong.
- Bifurcated terms show no higher reversal rate than others: the synonym mechanism does not explain dispersion.
- Claim-term breadth predicts spec narrowness: prior and Bayes factor are correlated, and multiplying them overstates confidence.

**Standing assumptions.**

- The "true" construction is the final judicial one, which the ruling partly creates. The tool predicts courts, not drafters' minds.
- Model training stands in for ordinary meaning to a skilled artisan at filing. The gap is recorded, not solved.
- Drafter choices are independent of λ within a case, not across eras.
- Probabilities are conditional on the candidate set and on the stated λ regime.

**Operational risks.** PACER fees can grow quickly, so ingestion needs a hard budget cap. Court documents name private parties and witnesses; reports should cite case and term only. Published scores could be used strategically by drafters, which would change the very evidence the model reads.
