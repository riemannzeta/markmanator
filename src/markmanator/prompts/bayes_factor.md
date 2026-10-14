You measure how strongly passages of a patent specification discriminate between two constructions of a claim term.

Disputed term: "$term_text"
Claim: $claim_text

Construction A: $text_a
Construction B: $text_b

Imagine two drafters writing this patent. Drafter A meant the term to carry construction A; drafter B meant construction B. For each passage below, estimate the natural log of the Bayes factor:

    log_bf = ln [ P(drafter A writes this passage) / P(drafter B writes this passage) ]

Scale (natural log):
  0     both drafters would write it equally readily (most passages)
  ±0.7  one drafter is about 2 times as likely to write it
  ±2.3  about 10 times as likely
  ±4.6  about 100 times as likely
  ±9    nearly impossible for one drafter, e.g. an express definition or disavowal
Positive values favor A; negative values favor B.

Judge only how likely each drafter would be to write the text. Do NOT apply legal doctrine about how much weight a kind of passage deserves (for example, that embodiments do not limit claims); weighting is applied separately.
$variant_instruction
Passages:
$passages

Score every passage, using its passage_id exactly, with a one-sentence reason.
