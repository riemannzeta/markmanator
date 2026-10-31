# Stage 3, arm 3c: do two cases on one patent name the same terms?

First run 2026-10-26 under D3 (`docs/preregistration.md`, changes 4, 5 and 7, and the note of 2026-10-26);
second run 2026-10-31 under D5, which widened the search and bought 20 statements from PACER. The test
script, `analysis/stage3/p10_test.py`, reached main through PR #28 before any arm 3c statement was read,
and ran unchanged both times. D5 reached main through PR #30 before anything was bought or read.
Results: `analysis/stage3/results/stage3c_d5.json` (pooled), `stage3c_d5_new.json` (D5's pairs alone)
and `stage3c.json` (first run), with their logs.

## Summary under D5

The arm still fell one patent short. D5 added 32 pairs to the first run's 28, and 10 of them reached
the test, so it ran on 19 patents against D3's minimum of 20. On those 19 patents the two cases' marks
agree with a kappa of 0.38 [0.16, 0.57]. The interval lies more than 0.15 from both 0 and 1, which
meets P10's pass rule, but the arm misses the minimum, so P10 is **not shown as registered: the
interval passes on 19 patents, one short**. D5 lets the arm grow no further.

The estimate moved toward the causal model's prediction. The 10 new patents alone, unseen when D5 was
drafted, give 0.48 [0.26, 0.65]; the first run's 9 gave 0.24 [−0.06, 0.55]. Both lie between the
rivals' predictions of 0 (stakes alone choose the terms) and 1 (the specification alone does). The
interval from resampling case pairs, which the 19 patents share in 14 pairs, reaches down to 0.13,
just under the 0.15 line.

## The test under D5

| | Estimate | 95% interval | Patents | Result |
| --- | --- | --- | --- | --- |
| **P10, kappa (registered)** | **0.38** | **[0.16, 0.57]** | **19** | **interval passes; one below D3's minimum of 20** |
| Same, resampling case pairs | 0.38 | [0.13, 0.57] | 19 (14 pairs) | reported beside |
| D5's patents alone | 0.48 | [0.26, 0.65] | 10 | reported beside (D5, consequences) |
| First run's patents alone | 0.24 | [−0.06, 0.55] | 9 | the first run, unchanged |
| Disputed terms only | 0.39 | [0.21, 0.57] | 19 | reported beside |
| Claims either case asserts | 0.14 | [−0.01, 0.29] | 48 | reported beside |

The 19 patents hold 915 claim phrases. The first case named 39% and the second 39%; the two agreed on
70%, against 52% expected by chance. By court of the first case, kappa is 0.43 in D. Del. (5 patents),
0.22 in E.D. Tex. (8) and 0.51 in W.D. Tex. (6); none of these intervals is narrow.

D5's 10 patents:

| Patent | Cases | Phrases | Both / first only / second only / neither | Kappa |
| --- | --- | --- | --- | --- |
| 8,599,814 | Ozmo Licensing v. Acer; v. Dell (W.D. Tex.) | 77 | 35 / 0 / 9 / 33 | 0.77 |
| 7,000,125 | Power-One v. Artesyn (E.D. Tex., 2006); Bel Power v. Monolithic Power (W.D. Tex., 2022) | 38 | 13 / 6 / 0 / 19 | 0.68 |
| 6,949,916 | same two cases | 18 | 3 / 2 / 1 / 12 | 0.56 |
| 6,936,999 | same two cases | 85 | 37 / 12 / 8 / 28 | 0.53 |
| 10,873,906 | Ozmo Licensing v. Acer; v. Dell (W.D. Tex.) | 71 | 5 / 0 / 20 / 46 | 0.24 |
| RE47,905 | Capella Photonics v. Infinera (E.D. Tex.); Cisco v. Capella (N.D. Cal.) | 43 | 8 / 12 / 4 / 19 | 0.23 |
| 8,017,150 | Reckitt Benckiser v. Watson; Indivior v. Mylan (D. Del.) | 30 | 8 / 3 / 9 / 10 | 0.23 |
| 8,603,514 | same two cases | 48 | 5 / 25 / 0 / 18 | 0.13 |
| 7,293,291 | CDN Innovations v. Grande; v. Cequel (E.D. Tex.) | 32 | 0 / 8 / 2 / 22 | −0.11 |
| 11,285,129 | Vanda v. Teva; v. Apotex (D. Del.) | 32 | 32 / 0 / 0 / 0 | undefined |

The Vanda pair named every phrase in both cases, so its own kappa is undefined; it adds agreement to
the pooled cells. Without it, after the data, the pooled kappa is 0.34; dropping any one case pair
moves it between 0.33 and 0.45. The two Power-One cases, sixteen years apart and against different
defendants, named largely the same terms.

### Reading the result under D5

1. **P10 is not shown as registered.** Its interval meets the pass rule, but on 19 patents, and D3
   set the minimum at 20 before any data. A twentieth patent could as easily have lowered the bound
   as raised it; the pair-resampled interval already dips to 0.13.
2. **R2 fares worse than before.** If stakes alone chose the terms, kappa would sit near 0. The
   registered interval excludes values below 0.16, and D5's unseen patents alone exclude values below
   0.26.
3. **The specification-only model still fails.** No interval reaches 0.6; two cases on one patent
   name overlapping but clearly different terms, as the causal model's arrow from stakes to naming
   predicts.

### What would overturn this reading

- **Clustering.** The 19 patents share 14 pairs of cases, and the pair-resampled interval crosses
  0.15. If a larger arm resampled by pairs gave an interval reaching 0, R2 would survive.
- **Selection.** The union of claims either case asserts gives 0.14 [−0.01, 0.29]. If the plan's
  definition of assertion, which keeps only patents where both cases named a scorable term in a
  shared claim, explains most of the agreement, the registered kappa overstates it.
- **One owner on both sides of the pair.** In every pair the same patent owner, or its successor
  (Power-One and Bel Power, Reckitt Benckiser and Indivior), litigates against two different
  parties. Shared agreement could reflect the owner's counsel and claim-construction habits rather
  than the patent. Pairs whose owners differ do not occur here; if such pairs gave kappa near 0, this
  reading would weaken.

### What D5 bought and found

| Step | Count |
| --- | --- |
| Wider free search (586 patents): new pairs | 1 (RE39,942) |
| PACER candidates priced (no statement read) | 167 patents in 71 dockets, at most $211 |
| Bought (20 listed filings and 8 exhibits or charts) | 28 documents, $38.60 |
| Bought dockets that became cases | 18 of 20 (2: no patent number USPTO confirmed) |
| New patents with separate statements in two cases | 31 |
| D5 pairs that reached the test | 10 of 32 |

Twenty-two of D5's 32 pairs dropped, as 19 of the first run's 28 did, because one case had no planned
term on the patent. In 14 of them a case named terms, but none that the plan could score on that
patent (indefiniteness only, a missing proposal, or terms on its other patents). In 8, a free partner
case's "statement" yielded no term at all: the finder's classifier had taken a joint appendix or a
scheduling order for a statement (Cisco v. Ramot and Hera v. Lenovo, D. Del.), or kept only the main
filing of a chart whose terms sat in an attachment (IpLearn v. Ultimate Software). Those filings came
from the free supply under D3's unchanged finder; D5 fixed the purchase list against the same
misclassification but not the free cases.

### Deviations and notes under D5

- **Buyer fix, during the purchase.** CourtListener answered 502 while `buy_3c_pacer.py` polled its
  first fetch, and the script stopped after the PDF had arrived ($0.90). The fix retries server
  errors, ends a wait once the PDF is on RECAP, and logs a listed filing found already on RECAP; the
  first purchase was logged by hand. Nothing else was bought, and the list did not change.
- **Grants.** `score-pilot --dry-run` cached two new grants in the repository's local folder; they
  were copied to the shared raw folder before segmentation, as in arm 3a.

## The first run (2026-10-26, under D3)

### Summary

The arm fell short. D3 asks for at least 20 serially asserted patents. The finder found 28, but only
9 reached the test, because on 19 of them one of the two cases named no disputed term that the plan
could score. On those 9 patents, the two cases' marks agree with a kappa of 0.24 [−0.06, 0.55]. The
interval neither clears 0.15 nor lies within 0.15 of an end, so P10 is **not shown**.

The estimate sits where the causal model predicts, between the rivals: two cases on one patent name
overlapping but different terms. Its interval still reaches 0, so it cannot rule out R2, under which
stakes alone choose the terms. Its upper bound of 0.55 is far from 1, which tells against a
specification-only model on these patents. Nine patents can say little more.

### The test

| | Estimate | 95% interval | Patents | Result |
| --- | --- | --- | --- | --- |
| **P10, kappa (registered)** | **0.24** | **[−0.06, 0.55]** | **9** | **not shown; below D3's minimum of 20** |
| Same, resampling case pairs | 0.24 | [−0.09, 0.54] | 9 (8 pairs) | reported beside |
| Disputed terms only | 0.27 | [0.03, 0.53] | 9 | reported beside |
| Claims either case asserts | −0.01 | [−0.17, 0.19] | 22 | reported beside |

The 9 patents hold 441 claim phrases. The first case named 32% of them and the second 37%; the two
agreed on 66%, against 55% expected by chance. Both named 76 phrases, one case alone named 151, and
neither named 214. A phrase counts as named when it overlaps a named term (`contest.overlaps`), and
that rule is generous: a long phrase that contains a named term counts. Both cases are held to the
same rule, so it raises the share named without favoring agreement.

Per patent, kappa runs from −0.01 to 0.73:

| Patent | Cases | Phrases | Both / first only / second only / neither | Kappa |
| --- | --- | --- | --- | --- |
| 7,620,327 | Oyster Optics v. Coriant (E.D. Tex.); v. Ciena (N.D. Cal.) | 43 | 11 / 0 / 5 / 27 | 0.73 |
| 8,819,120 | BCS Software v. Zoho; v. Open Text (W.D. Tex.) | 78 | 7 / 0 / 5 / 66 | 0.70 |
| 10,844,697 | DynaEnergetics v. GR Energy; v. Horizontal Wireline (W.D. Tex.) | 44 | 10 / 0 / 8 / 26 | 0.60 |
| 7,332,277 | Ravgen v. Quest (W.D. Tex.); v. Illumina (D. Del.) | 25 | 6 / 0 / 5 / 14 | 0.57 |
| 9,937,223 | Par v. Eagle; v. Amneal (D. Del.) | 52 | 7 / 5 / 5 / 35 | 0.46 |
| 9,744,239 | Par v. Eagle; v. Amneal (D. Del.) | 47 | 6 / 6 / 6 / 29 | 0.33 |
| 10,405,457 | Midas Green v. Rhodium; v. Green Revolution (W.D. Tex.) | 58 | 13 / 27 / 3 / 15 | 0.12 |
| RE43,633 | Sentius v. BlackBerry (E.D. Tex.); Zoho v. Sentius (N.D. Cal.) | 54 | 6 / 0 / 48 / 0 | 0.00 |
| 9,369,081 | Resonant v. Samsung; v. Sony (E.D. Tex.) | 40 | 10 / 27 / 1 / 2 | −0.01 |

The pattern on the first four rows deserves notice. There, the later case named every phrase the
earlier case named and added others. A later defendant seems to take up the terms an earlier case
fought over, then add terms its own product puts at stake. Four patents cannot establish this, and
the reading came after the data.

### Why 19 patents dropped

D3 defines a case's asserted claims as the claims its plan names on the patent, as in development.
The plan holds only disputed terms on which both sides proposed different constructions, so a case
with no such term on a patent asserts, by this definition, no claim of it. On all 19 dropped patents,
at least one case had no planned term there:

- 12 patents: a case named terms, but none planned on this patent. Its disputed terms fell on its
  other patents, proposed only indefiniteness (29 such terms across the arm), lacked a proposal
  from one side, or were tied to no patent (8 terms).
- 4 patents (Jazz v. Avadel, D. Del.): the second case's statement is the same consolidated joint
  brief as the first's, filed on both dockets, and no statement extraction was saved for it. The
  finder's wording test missed the duplicate because the two dockets carried different filings of
  the series. The pair dropped under the registered script, but it was never separate and would
  not have counted.
- 3 patents (Innovation Sciences v. Amazon, E.D. Tex.): the first case's statement yielded no terms.

The definition also biases kappa upward. Keeping only patents on which both cases named a disputed
term in a shared claim selects pairs that overlap. The union row avoids that selection: it counts
every claim either case asserts. Its kappa near 0 is no cleaner, though, because a case naming
nothing in claims it did not assert counts as disagreement. The truth for these 9 patents likely
lies between the union's −0.01 and the registered 0.24.

### The arm

| Step | Count |
| --- | --- |
| Dockets screened (arm 3a's and 3b's cached searches) | 560 |
| Cases with a readable statement and a confirmed patent | 279 |
| Cases left after D3's exclusions | 202 |
| Patents asserted in two or more of them | 37 |
| Patents whose first two cases have separate statements (finder) | 28, in 31 cases |
| Patents whose two cases share a planned claim (test) | 9 |

Courts of the 9: W.D. Tex. 4 (by first case), E.D. Tex. 3, D. Del. 2. Fields span pharmaceuticals
(Par), prenatal testing (Ravgen), optical networking, oil-field perforating guns, crypto-mining
cooling, haptics and software. Extraction ran 30 statements and 12 orders on the Max plan; the
segmentation asked 75 requests. No extra usage was spent, and nothing was bought.

### Reading the result

1. **P10 is not shown.** The point estimate fits the causal model's partial overlap, but the interval
   includes 0. R2 survives this arm.
2. **The specification-only model fares worse.** Fewer than 1% of resamples put kappa above 0.6.
   If the
   specification alone fixed the contestable terms, two cases on one patent should name nearly the
   same ones; on these patents they did not.
3. **The arm cannot carry the model's only direct test of stakes.** T5 read claim uses as centrality,
   not stakes, so arm 3c was the remaining test. At 9 patents it leaves arrow 8 untested.

### What would overturn this reading

- **A larger arm with kappa near 0.** If 20 or more patents gave an interval wholly below 0.15, R2
  would win and the model's arrow from specification to contestability would weaken.
- **A larger arm with kappa near 1.** An interval wholly above 0.85 would favor the
  specification-only model.
- **Selection.** If kappa fell well below 0.24 once patents where one case named no scorable term
  were kept (for instance by counting agreed and indefiniteness-only terms as assertions), the
  registered estimate would be an artifact of the plan's definition.

### How the arm could grow

Arm 3a's and 3b's searches return only the first 25 pages per court, so serially asserted patents
outside them went unseen. A wider finder would search RECAP for each of the 279 cases' patent numbers
across the four courts, which costs CourtListener requests but no money, and would raise the count
of candidate pairs. Each new statement costs one extraction request on the Max plan. Defining
assertion more broadly, or adding the four Jazz patents, would change D3's registered test and needs
a new deviation before any new statement is read.

### Deviations and notes

- **2026-10-26, before reading.** The finder ran after arms 3a and 3b were read; the preregistration
  note of that date records why this costs the arm no eligible patent and the choices change 4 left
  open.
- **After extraction, before the test.** The Jazz v. Avadel pair turned out to share one consolidated
  brief. It dropped under the registered script, and no rule changed.
