# Phase 4 gate report

Date: 2026-10-16. Code: `markmanator candidates-pilot` (generation, merging, coverage, mismatch) and `markmanator rounds-pilot` (round-by-round scoring, the stopping rule, branch scoring).

**Gate:** the adopted construction falls in the candidate set for at least 80% of pilot terms.
**Status:** passed, narrowly. The candidate sets contain the court's construction for 136 of the 167 pilot terms that have a ruling to check (81%). On the 115 terms whose patent the generator could read, the figure is 79%, one term short. Constructions that neither party proposed are the weak point: the sets contain only 11 of 27 (41%).

The phase also produced two results that matter more for Phase 5 than the gate does. Generated candidates take most of the posterior, and on a sample of 19 terms the court's construction ranked first less often after the sets grew (5 terms) than with the parties' proposals alone (8 terms). And the pairwise Bayes factors are incoherent: around loops of three candidates they sum to a median of 1.8 log units instead of zero. Sections 5 and 6 set out what these do and do not show.

## 1. What was built

For every disputed term in a case's final joint statement (231 terms), the pipeline:

1. **Seeds** the set with each party's proposal from the statement, less any proposal that the term is indefinite, and with "plain and ordinary meaning; no construction necessary." The plan seeds plain meaning only when a party asks for it. Courts gave that ruling on terms where neither party did, so the pilot seeds it everywhere; the report shows coverage without it.
2. **Generates** candidates on the 172 terms with grant text. Two agents each propose constructions along the plan's axes (broadest, narrowest, up to two intermediate, spec terminology, dictionary), reading the claim, the patent, and both proposals (`generate_candidates@` prompt). Each agent also writes the construction a neutral court would adopt and its closest alternative, without seeing either proposal (`generate_neutral@`). Following the Phase 3 report, the prompts ask for constructions that state their limitations rather than leave them to one word such as "any".
3. **Merges** equivalent candidates. Verbatim repeats yield to the seed. Three judges then each sort a term's candidates into groups of equal scope, seeing them in their own order (`dedupe@`). Two candidates merge when more than half the judges group them, and merged pairs link into clusters. Every pair keeps its vote share, and every cluster records its weakest link.
4. **Checks coverage.** Three judges compare the court's ruling with each cluster's representative (`coverage@`). A term is covered when a majority of judges find a candidate of the same scope. Generation never sees the order; only this check reads the rulings.
5. **Flags terminology mismatch** (section 4), and scores flagged terms under both synonym branches.

Judging (merging and coverage) ran at medium effort, generation at high.

| Count, terms with grant text | |
| --- | --- |
| Candidates before merging | 2,755 (median 16 per term) |
| Generated | 2,270 |
| Clusters after merging | 1,677 (median 10 per term) |
| Candidate pairs judged | 21,036; 1,783 merged |
| Pairs on which judges split | 940 (one or two of three judges) |

The split votes show that "same meaning" is contestable, as the plan expected. Of 708 multi-member clusters, 162 hang together by a two-of-three link.

## 2. Coverage

| Terms with a ruling to check | Covered |
| --- | --- |
| All 167 | 136 (81%) |
| 115 with grant text (generator ran) | 91 (79%) |
| 52 without grant text (seeds only) | 45 (87%) |

The terms without grant text score higher because 32 of their 52 rulings are plain meaning, which the seed always covers.

On the 115 terms the generator read:

| Ruling | Terms | Covered |
| --- | --- | --- |
| Plain meaning | 39 | 100% |
| Construed | 69 | 70% |
| Means-plus-function | 7 | 57% |

| Court adopted | Terms | Covered | By a party's proposal | By a generated candidate |
| --- | --- | --- | --- | --- |
| Plaintiff's construction | 51 | 94% | 86% | 78% |
| Defendant's construction | 37 | 86% | 73% | 41% |
| Neither | 27 | 41% | 7% | 37% |

The seeds alone cover 69% of these terms; generation adds 12 more. A generator matched the ruling on 18 covered terms that no party's proposal matched. The plain-meaning seed never covered a term by itself: on every plain-meaning ruling, a party or a generating agent had proposed plain meaning too.

The uncovered terms are mostly constructions that add a specific limitation from the order's reasoning, such as "percentage that represents the loading at which the network considers the service saturated," or that rewrite a clause, such as "the virtual files indistinguishable from the local files to the user and the local file system." Four of the 24 uncovered terms come from cand-5:23-cv-03264, where the court rewrote the disputed phrases, and four from the txed-2:22-md-03042 MDL.

Extra rounds did not raise coverage. On the 19-term sample of section 3, three more generators covered the same 17 terms that two generators had.

## 3. The stopping rule

`rounds-pilot` grows each term's set one generating agent per round. Round 0 holds the seeds; round r adds the r-th of the five configured agents' candidates and merges again. Each round's set is scored as in Phase 2: the five scoring agents elicit priors over the whole set and measure Bayes factors for every pair of seeds and for each generated candidate against both parties' proposals. Each generated candidate thus closes a triangle with the two parties' proposals, so loop coherence stays measurable. A term settles when no candidate already listed moves by more than 0.02 in the Phillips posterior.

Scoring every term would have cost about $1,100, so the rounds ran on a sample: the first ruled term of each of the 19 cases with grant text.

| Round | Terms still open | Median candidates | Median mass the new candidates absorbed | Median largest shift | Settled |
| --- | --- | --- | --- | --- | --- |
| 1 | 19 | 7 | 0.78 | 0.59 | 1 |
| 2 | 18 | 9 | 0.15 | 0.08 | 2 |
| 3 | 16 | 10.5 | 0.20 | 0.06 | 2 |
| 4 | 14 | 12 | 0.21 | 0.06 | 3 |
| 5 | 11 | 14 | 0.06 | 0.05 | 1 |

Nine of the 19 terms settled; ten were still moving after five rounds and are flagged incomplete. Most terms that settled did so because a round added nothing new: its candidates all merged into existing clusters.

The mass absorbed by each round does not decay geometrically, so the residual-mass estimate the plan proposes is unreliable here. Each new agent finds a few new readings, and each takes a share of the posterior. At a tolerance of 0.02, the set rarely closes. Two explanations fit. Either the space of plausible constructions is large, or the scorer gives any carefully written construction a share whatever its source. Section 5 bears on which.

## 4. Terminology mismatch

The detector counts the claim term in the spec, takes the spec term most agents named as describing the same element, and flags the term when that spec term appears at least five times as often.

The first run flagged 61 of 172 terms, nearly all falsely. Many disputed "terms" are clauses or means-plus-function limitations ("means for adjusting the risk indicator"), whose literal count in any spec is zero. Agents also named the claim term's own words ("saturation threshold" for "saturation threshold value") or its initials ("SC" for "session controller"). The detector now reads only noun terms of five words or fewer and ignores spec terms built from the claim's own words or initials. It flags 27 of 111 eligible terms, including a textbook case: In re PersonalWeb's "content-dependent name," "name for a data file," and "part value," which the spec calls the "True Name" over 200 times. Agents found an explicit link (a passage equating the terms) for 5 of the 27.

Branch scoring ran on the one flagged term in the 19-term sample. All five agents judged the terms likely the same (p above 0.5), so the term is not bifurcated. One term cannot test the bifurcation flag; the full pilot's 27 flagged terms can.

The posterior mixes the branches by the agents' mean p, P(m | spec) = p̄ P(m | spec, same) + (1 − p̄) P(m | spec, diff). The plan mixes likelihoods instead, which would need each branch's absolute likelihood of the spec; pairwise Bayes factors do not supply it. `mismatch/branch.py` records this choice.

## 5. Generated candidates take most of the posterior

On the 19 sampled terms, after the last round:

| Share of Phillips posterior (median) | Generated | Plaintiff | Defendant | Plain meaning |
| --- | --- | --- | --- | --- |
| Posterior | 0.85 | 0.05 | 0.04 | 0.00 |
| Ordinary-meaning prior | 0.64 | 0.17 | 0.10 | 0.00 |
| Evidence alone (flat prior) | 0.92 | 0.02 | 0.02 | 0.00 |

Generated candidates make up 80% of the scored sets, and the prior gives them about that share; per candidate, the prior slightly favors the parties' proposals. The evidence does the rest: the spec's passages favor generated constructions heavily. The generators wrote those constructions after reading the spec, so the spec fits them. A construction tailored to the data explains the data well, which is overfitting, not evidence that a court would adopt it.

Against the courts' rulings, on the same 19 terms:

| Set scored | Court's construction ranked first | Chance (mean 1/n) | Skill |
| --- | --- | --- | --- |
| Seeds (round 0) | 8 | 0.51 | −0.09 |
| After round 1 | 3 | 0.15 | 0.01 |
| Final round | 5 | 0.09 | 0.17 |

The preregistered skill measure rises as the sets grow, because chance falls faster than accuracy. But the courts adopted a party's proposal on 17 of these 19 terms, and the scorer ranked a generated candidate first on 12 of those 17.

This is not a validation result. Nineteen terms give no useful interval; the pilot's orders mostly predate the models' knowledge cutoff; and coverage judging read the same rulings. It is a design warning for Phase 5: if generated candidates win because they fit the spec rather than because courts would adopt them, top-1 accuracy will suffer, and the preregistered skill measure can still look good.

## 6. Loops do not close

The triangles make loop coherence measurable for the first time. Around each loop of three candidates, the log Bayes factors should sum to zero: log B(a, b) + log B(b, x) + log B(x, a) = 0. On the 182 loops of the 19 sampled terms (`diagnose --data data/pilot/rounds`), the median absolute sum is 1.79, and 82% exceed the plan's threshold of 0.5. Noise does not explain sums this large. Phase 3 put the paraphrase SD of a pair's total at a median of 0.5, so the sum of three totals would have an SD of about 0.9 at most, half the median sum observed.

The diagnostic points to one cause. Every loop's three pairs cite the same passages, and the individual agents' own loops fail to close as often as the ensemble's (on the median loop, no agent is coherent). The agents therefore judge each pair on its own terms, so a passage's weight depends on which rival it is read against; this is the plan's "inconsistent pairwise prompting." Only 5 loops show a majority cycle, which rules out Condorcet-style aggregation as the main cause.

The least-squares fit absorbs this incoherence as residual, so the posteriors still exist, but their per-candidate scores carry error of the same order as the gaps between candidates. Phase 5 should report the fit's residual beside each posterior, and a scoring prompt that measures each candidate against a fixed reference would make the scores coherent by construction.

## 7. What would overturn these results

- **Coverage judges from the same model as the generators.** Judges that share the generators' reading could match a generated candidate to a ruling too readily. Party proposals carry most matches, which limits the effect, but a sample checked by a person would settle it.
- **Leniency in "same scope."** Judges split on 940 pairs; a stricter majority would merge less and might cover less. Coverage at a unanimous threshold is a cheap offline check from the stored votes.
- **The 79% figure.** One term decides whether the gate passes on the terms the generator read. A third generator on all terms (about $90 with merging and coverage) would show whether coverage rises or, as on the sample, stays flat.
- **The generated-candidate advantage.** If a court adopted generated-style constructions as often as party proposals, the advantage would be evidence, not overfitting. The sample says otherwise, but 19 terms cannot rule it out.

## 8. Cost and reproducibility

| Run | Requests | Cost |
| --- | --- | --- |
| `candidates-pilot` (231 terms) | 1,880 | about $87 |
| `rounds-pilot --ruled-only --limit 1` (19 terms) | 3,874 new | about $197 |

Bayes factors dominate the rounds run: 2,300 requests at about $0.06 each. Scoring a term through five rounds cost about $10. Both commands rebuild their tables from stored responses with `--offline`; the rounds tables in the project folder are that rebuild. Responses and tables are in the project folder at `markmanator/data/pilot/candidates/` and `markmanator/data/pilot/rounds/`.

## 9. Notes for Phase 5

- **Cost.** At $10 a term, scoring 800 validation terms through five rounds would cost about $8,000. Cheaper designs: fewer rounds (most of the mass arrives in round 1), three scoring agents on generated pairs, or one hub instead of two.
- **Which candidates to score.** Section 5 suggests scoring generated candidates against party proposals inflates them. Options to weigh before Phase 5: report accuracy on the seeds and on the expanded set separately; have generators write in the register of parties' proposals; or treat the generators' fit to the spec as a complexity cost, much as a model-selection penalty does.
- **The validation corpus is short.** The finder's searches yielded only 177 paired dockets, from which it kept 63 cases. Only 2 fall in the test split (orders from July 2026 on). Phase 5 needs wider searches before parsing.
- **Pilot outcomes.** Phase 4 read the pilot's rulings to check coverage. The pilot's cases should stay out of Phase 5's test metrics; two of them (txed-2:25-cv-00700 and cand-5:25-cv-00860) have post-cutoff orders.
