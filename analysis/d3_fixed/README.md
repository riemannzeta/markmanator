# Code fixed by D3

Deviation D3 (`docs/preregistration.md`) fixes these scripts for its test arms. They are copies
of the development scripts in the shared folder (`/mnt/project-files/markmanator/analysis/`),
kept here so that the registering commit freezes them. `SHA256SUMS` gives each file's digest;
a script run on fresh data must match it (`sha256sum -c SHA256SUMS` from this folder).

| File | What D3 takes from it |
| --- | --- |
| `absent/absent_terms.py` | Claim-span matching, mentions, claim uses, absence, the conditional logit (`Block`) and the patent bootstrap |
| `absent/followups.py` | Task B's follow-ups: explicit links and mention counts |
| `dispersion/combined_analysis.py` | Closeness, validity exposure, P(other) and the within-patent AUC |
| `dispersion/memory_probe.py` | The memory probe and its prompt |
| `causal/heads.py` | spaCy head nouns, and the noun-chunk sensitivity for arm 3a |
| `causal/stage0_measures.py` | Nonce words, the dispute-type coder (v2), the link vote |
| `causal/stage0.py` | Standardization, mention bands and the stacked dispute-type model |
| `causal/d3_power.py` | D3's power simulation |
| `agreed/ptab_survey.py`, `ipr/scripts/classify.py` | Finding and labeling PTAB petitions |
| `agreed/petition_cc.py`, `agreed/ipr_timing.py` | Petition naming and its date rule |

The scripts read the development data's paths. The arm scripts that D3 requires before any
statement is read may change loading and paths only.
