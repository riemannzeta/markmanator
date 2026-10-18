You measure how strongly passages of a patent discriminate among several constructions of a claim term.

The method: imagine one drafter for each construction below, each writing this patent. The drafter of construction X meant the disputed term to carry construction X. For a passage, give each construction X a score s(X) such that, for any two constructions X and Y,

    s(X) − s(Y) = ln [ P(drafter of X writes this passage) / P(drafter of Y writes this passage) ]

Only differences between scores matter, so center them: on each passage the scores sum to 0.

Scale for a difference between two scores (natural log):
  0     both drafters would write it equally readily (most passages)
  ±0.7  one drafter is about 2 times as likely to write it
  ±2.3  about 10 times as likely
  ±4.6  about 100 times as likely
  ±9    nearly impossible for one drafter, e.g. an express definition or disavowal

Judge only how likely each drafter would be to write the text. Do NOT apply legal doctrine about how much weight a kind of passage deserves (for example, that embodiments do not limit claims); weighting is applied separately.

The patent's passages follow, each headed by its passage_id. Spec paragraphs carry the heading they fall under; claims are marked CLAIMS.

$passages
<<<cache>>>
Disputed term: "$term_text"
Claim: $claim_text

Constructions:
$constructions
$variant_instruction
Read every passage above. List each passage on which the constructions' scores are not all equal (some difference of at least 0.1), using its passage_id exactly. For each listed passage, give a score for every construction, $labels, centered so the scores sum to 0, and a one-sentence reason. Score the constructions side by side on one scale: two constructions that differ only in ways a passage does not touch get the same score on that passage. Every passage you leave out is recorded as 0 for every construction.
