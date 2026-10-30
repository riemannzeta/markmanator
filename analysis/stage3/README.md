# Stage 3 under D3: the arm scripts

D3 (`docs/preregistration.md`) requires each arm's test script on main before any statement of
that arm is read. These scripts reuse the fixed development code in `../d3_fixed/` and change only
which set it reads and where it writes.

- `run_fixed.py` runs a fixed script on one arm. It checks the script's digest, swaps its list of
  development sets for the arm, and drops the development analysis that follows the measures.
  Each edit must match exactly once. Run on the extension set (`ARM=extension`), it reproduces the
  development measures exactly, column for column, on the 659 extension spans no earlier set read.
- `arm_cases.py` applies D3's admission rules to the finder's cases before any text is read.
- `segment_arm.py` (arm 3a) segments the claims and samples unflagged phrases with no reading.
- `export_unread.py` (arm 3a) builds the per-term table with empty reading columns.
- `d3_test.py` computes the registered tests for one arm, and Holm once both arms are in.
- `buy_post_cutoff.py` bought the 25 approved post-cutoff documents through CourtListener's
  RECAP fetch on 2026-10-25. `dev_dockets.json` lists the 84 development dockets.
- D4 (`docs/preregistration.md`) widens arm 3b to every technology field and to patents a
  statement names once in full; `configs/stage3b.yaml` carries both rules.

- `find_3c.py` (arm 3c) runs the finder's searches and screening on every docket, keeps cases
  whose patents an earlier case already holds, applies `arm_cases.py`'s exclusions, and pairs each
  serially asserted patent's first two cases with separate statements. `configs/stage3c.yaml`
  carries its rules.
- `p10_test.py` (arm 3c) computes P10, the cross-case kappa, with its registered choices in the
  docstring. It was merged to main before any arm 3c statement was read.

P6 (rulings, 2027-06-30) gets its script before its data are read.

## Run order

Every command runs from the repository root under `uv run`, with the registered overlay
`configs/dispersion_extension.yaml` for every request. `D=/mnt/project-files/markmanator/data`.
`SPACY` stands for `uv run --exclude-newer 2026-10-15 --with spacy --with "en_core_web_sm @ <wheel>"`.

**Arm 3b** (`ARM=stage3b`, `A=$D/stage3b/measures`):

1. `markmanator --config configs/stage3b.yaml find-pilot --section stage3b --out $D/stage3b`
   (after the purchases, so the bought documents are free on RECAP), then
   `python analysis/stage3/arm_cases.py stage3b $D exports/pilot_per_term_v2.csv`.
   Statements are first read in step 2.
2. `markmanator --config configs/dispersion_extension.yaml parse-pilot --data $D/stage3b --elicit`
3. `markmanator --config configs/dispersion_extension.yaml score-pilot --data $D/stage3b --out $D/stage3b/plan --dry-run`
4. `markmanator --config configs/dispersion_extension.yaml prosecution-pilot --scoring $D/stage3b/plan --out $D/stage3b/prosecution`
5. `markmanator --config configs/dispersion_extension.yaml contest-pilot --data $D/stage3b --scoring $D/stage3b/plan --prosecution $D/stage3b/prosecution/passages.parquet --out $D/stage3b/contest`
6. `python analysis/stage3/run_fixed.py dispersion/memory_probe.py stage3b $D configs/dispersion_extension.yaml $D/stage3b/contest`
7. `python analysis/stage3/run_fixed.py dispersion/combined_analysis.py stage3b $D $A`
8. `BOOT=10 python analysis/stage3/run_fixed.py absent/absent_terms.py stage3b $D $A/pilot_per_term_v2.csv $A`
9. `SPACY python analysis/stage3/run_fixed.py absent/followups.py stage3b $D $A analysis/d3_fixed/absent/absent_terms.py`
10. The claim spans go to `mismatch-spans` (five agents): write `$A/spans.parquet` (unit_id, patent_no, text = span, tier) from `$A/followups.parquet`, then
    `markmanator --config configs/dispersion_extension.yaml mismatch-spans --units $A/spans.parquet --out $A/mismatch`
    and `python analysis/stage3/run_fixed.py absent/mismatch_analysis.py stage3b $A/mismatch $A analysis/d3_fixed/absent/absent_terms.py`
11. `SPACY python analysis/stage3/run_fixed.py causal/heads.py stage3b $D $A src $A/heads.parquet`
12. `python analysis/stage3/run_fixed.py causal/stage0_measures.py stage3b $D $A $A/pilot_per_term_v2.csv $A/heads.parquet $A`
13. `python analysis/stage3/d3_test.py stage3b $A/measures.parquet analysis/d3_fixed/absent/absent_terms.py analysis/d3_fixed/causal/stage0.py $D/stage3/stage3b.json $D/stage3b`
    (the last argument adds D4's software-only report)

**Arm 3a** (`ARM=stage3a`, `A=$D/stage3a/measures`):

1. `markmanator --config configs/stage3a.yaml find-pilot --section stage3a --out $D/stage3a`, then
   `python analysis/stage3/arm_cases.py stage3a $D exports/pilot_per_term_v2.csv stage3b`,
   raising `target_cases` by 20 until the admitted cases hold 130 software patents or the
   searches run out.
2. Steps 2 and 3 as for 3b, in the finder's case order, until 100 patents count.
3. `python analysis/stage3/segment_arm.py configs/dispersion_extension.yaml $D/stage3a $D/stage3a/plan $D/raw $D/stage3a/contest`
4. `python analysis/stage3/export_unread.py stage3a $D $A`
5. Steps 8, 9, 11 and 12 as for 3b, with `stage3a`.
6. Petitions: `python analysis/d3_fixed/agreed/ptab_survey.py $A/pilot_per_term_v2.csv $D/stage3a/ptab`,
   then `python analysis/d3_fixed/agreed/petition_cc.py $D/stage3a/ptab $A/absent_terms.parquet $A/items.parquet $D/stage3a/ptab`.
7. `python analysis/stage3/d3_test.py stage3a $A/measures.parquet analysis/d3_fixed/absent/absent_terms.py analysis/d3_fixed/causal/stage0.py $D/stage3/stage3a.json $D/stage3a $D/stage3a/ptab`

**Arm 3c** (`ARM=stage3c`, `C=$D/stage3c`):

1. `python analysis/stage3/find_3c.py configs/stage3c.yaml $D/raw $D /mnt/project-files/markmanator/exports/pilot_per_term_v2.csv`
   (reads no statement's terms; writes `$C/pairs.parquet` and the cases to extract).
2. Steps 2 and 3 as for 3b, with `$C` (statements are first read here).
3. `python analysis/stage3/segment_arm.py configs/dispersion_extension.yaml $C $C/plan $D/raw $C/contest`
4. `python analysis/stage3/p10_test.py $C $C/plan $C/contest/phrases.parquet $D/raw $D/stage3/stage3c.json`

D5 widens the finder: after step 1, run `python analysis/stage3/find_3c_wide.py` with the same
arguments (it adds pairs and keeps step 1's tables as `*_d3.parquet`), then steps 2 to 4 again.
Extraction and segmentation reuse the first run's cached responses (unpack
`$C/contest/responses.tar.gz` first).

D5's purchase (changes 6 and 7) follows the wider finder and comes before steps 2 to 4:
`python analysis/stage3/buy_3c_pacer.py analysis/stage3/stage3c_purchase.csv $C/purchase_log.jsonl --go`
(without `--go` it prints the plan), then
`python analysis/stage3/pair_3c_pacer.py configs/stage3c.yaml $D/raw $D /mnt/project-files/markmanator/exports/pilot_per_term_v2.csv $C/purchase_log.jsonl`.
`price_3c_pacer.py` (same arguments as the finder) priced the purchase and buys nothing.
