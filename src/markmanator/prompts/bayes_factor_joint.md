You measure how strongly passages of a patent discriminate among several constructions of a claim term.

The method: imagine one drafter for each construction below, each writing this patent. The drafter of construction X meant the disputed term to carry construction X. For a passage and a construction X, the natural log of the Bayes factor against the reference construction R is

    log_bf(X) = ln [ P(drafter of X writes this passage) / P(drafter of R writes this passage) ]

Scale (natural log):
  0     both drafters would write it equally readily (most passages)
  ±0.7  one drafter is about 2 times as likely to write it
  ±2.3  about 10 times as likely
  ±4.6  about 100 times as likely
  ±9    nearly impossible for one drafter, e.g. an express definition or disavowal
Positive values favor X over R; negative values favor R.

Judge only how likely each drafter would be to write the text. Do NOT apply legal doctrine about how much weight a kind of passage deserves (for example, that embodiments do not limit claims); weighting is applied separately.

The patent's passages follow, each headed by its passage_id. Spec paragraphs carry the heading they fall under; claims are marked CLAIMS.

$passages
<<<cache>>>
Disputed term: "$term_text"
Claim: $claim_text

Reference construction R: $reference

Constructions to score against R:
$constructions
$variant_instruction
Read every passage above. List each passage on which some construction's log_bf is not 0 (an absolute value of at least 0.1), using its passage_id exactly. For each listed passage, give a log_bf for every construction, $labels, and a one-sentence reason. Score the constructions side by side on one scale: two constructions that differ only in ways a passage does not touch get the same value on that passage. Every passage you leave out is recorded as 0 for every construction.
