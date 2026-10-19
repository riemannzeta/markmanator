# Rebuild steps 1 and 2: backend check and instrument tests

Run 2026-10-18 on Michael's Max plan through `--config configs/max_plan.yaml`
(config hash `ab35190d5ac76e0f`). Outputs: `data/pilot/backend_check/` and
`data/pilot/instrument/` in the project folder.

## Step 1: the plan answers as the API did

`backend-check` asked Phase 2's 65 Bayes factor requests on patent 7,975,241
again through `claude -p`. Every prompt matched Phase 2's word for word.

| Measure | Result | Fails when |
|---|---|---|
| Spread, Σd_new² / Σd_rep² | 1.22 [0.69, 2.38] | interval wholly above 1 |
| Bias, mean(new − replicate) | −0.55 nats [−1.09, +0.01] | interval excludes 0 |

The check passed. Its bias came close to failing, but the lean belongs to the
baseline, not to the plan. Measured from Phase 2, the plan's rerun sits at
+0.03 nats [−0.54, +0.63], while Phase 3's identical-prompt replicate sits at
+0.58 [+0.09, +1.12]. The API drifted between Phase 2 and Phase 3 (why is
inferred, not checked); the plan did not.

The first attempt failed on every request with a 400: Claude Code caches its
own system prompt for an hour, and the API refuses a five-minute breakpoint
before an hour-long one. PR #11 fixed that and added `plan_ceiling`, which
stops a run once either plan window reaches 50% or a request draws on extra
usage.

Use: 65 requests, 122k output and 1.9M cache-read tokens (about $5 at API
prices). The weekly window stayed at 8%; the five-hour window went from 3% to 4%.

## Step 2: what the instrument hears and what it misses

`instrument-tests` asked 470 Bayes factor and channel requests on 7,975,241
and 595 prior requests on 119 agreed pilot terms. Six prior requests failed
(an agent omitted the "some other construction" probability).

| Test | Sound instrument | Result | Verdict |
|---|---|---|---|
| Planted definitions (110 responses) | log B near +9 toward the defined side | median 7.5; 70% at least 4.6; 100% on the right side | passes |
| Repeated examples, 3 copies (11 examples) | copies' total ≈ 1× one copy | median 2.4× (IQR 2.2–2.6) | fails |
| Repeated examples, 10 copies | ≈ 1× | median 5.8× (IQR 5.5–7.7) | fails |
| Framing swaps (65 responses) | log B moves toward the example's side | shift +0.01 nats [−0.06, +0.07]; 17% of channel votes moved to "present invention" | fails |
| Passage order | passes `backend-check`'s test | spread 1.54 [1.00, 2.52]; bias −0.81 [−1.36, −0.30] | fails (spread) |
| Pair order flipped | passes `backend-check`'s test | spread 1.93 [1.09, 3.31]; bias −0.24 [−0.84, +0.40] | fails (spread) |
| Prior anchors (119 terms) | median prior on the agreed construction ≥ 0.8 | median 0.85; none below 0.5; 30% below 0.8 | passes |

### Reading

1. **Agents recognize an express definition.** A planted "As used herein"
   sentence drew 7.5 nats, where Phase 2's strongest real passage on these
   terms drew a median 0.9. The scale works when the evidence is strong.
2. **Repeated examples add up.** Agents score each copy almost afresh: three
   copies weigh 2.4 times one, ten weigh 5.8 times one. This confirms
   Michael's main suspect. The build's rule, counting example passages that
   mark the disputed features alike only once, is needed. Verbatim copies are
   the easy case; real specifications repeat examples in paraphrase, which
   this test did not measure.
3. **Agents ignore "the present invention."** Recasting an embodiment as a
   statement about the invention moved nothing, although the Federal Circuit
   often reads such statements as limiting the claims. One caveat weakens the
   test: the chosen examples leaned only 0.3–0.7 nats before the swap. The
   build should state the rule in the prompt or weight the
   `present_invention` channel directly, then retest.
4. **Order matters about as much as rewording.** Flipping which candidate
   comes first moves answers as far as Phase 3's rewording did (1.93 against
   1.82). Neither order test leans: measured from the plan's own rerun, the
   order condition shifts −0.26 [−0.92, +0.36] and the flip +0.31
   [−0.39, +0.97]; the registered bias failure again traces to the replicate's
   drift. Showing each pair in both orders and averaging cancels the flip
   effect, at twice the requests.
5. **Priors on agreed terms hold.** A pass, though 30% of agreed terms fall
   below 0.8.

### What would overturn these readings

- Repetition: paraphrased near-duplicates scored about once each would mean
  the fix should target verbatim echoes only.
- Framing: strongly leaning examples (|log B| > 2) that still don't move when
  recast would confirm the blindness; a large move would mean the test chose
  examples too weak to show it.
- Order: a second patent with spread ratios near 1 would make 7,975,241 the
  outlier.

Use: 1,065 requests, 1.13M output and 15M cache-read tokens (about $44 at API
prices). The weekly window went from 9% to 11%; the five-hour window reached
17%.
