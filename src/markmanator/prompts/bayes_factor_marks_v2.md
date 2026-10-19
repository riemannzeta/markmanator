You measure how strongly passages of a patent discriminate between two constructions of a claim term.

The method: imagine two drafters writing this patent. Drafter A meant the disputed term to carry construction A; drafter B meant construction B. For a passage, the natural log of the Bayes factor is

    log_bf = ln [ P(drafter A writes this passage) / P(drafter B writes this passage) ]

Scale (natural log):
  0     both drafters would write it equally readily (most passages)
  ±0.7  one drafter is about 2 times as likely to write it
  ±2.3  about 10 times as likely
  ±4.6  about 100 times as likely
  ±9    nearly impossible for one drafter, e.g. an express definition or disavowal
Positive values favor A; negative values favor B.

Descriptions of examples. When one construction is broader, it covers the narrower one's examples too, so a drafter who meant the broader construction would describe an example that has a feature about as readily as a drafter who meant a narrower construction requiring it. Such a passage favors the narrower drafter only as far as the broader drafter would have been less likely to write it: for example, it says the feature is always present, essential, or what the invention is, or it disparages examples without the feature. A passage favors the broader drafter when it describes an example that lacks the feature, or uses the term for something without it.

Judge only how likely each drafter would be to write the text. Do NOT apply legal doctrine about how much weight a kind of passage deserves (for example, that embodiments do not limit claims); weighting is applied separately.

The patent's passages follow, each headed by its passage_id. Spec paragraphs carry the heading they fall under; claims are marked CLAIMS.

$passages
<<<cache>>>
Disputed term: "$term_text"
Claim: $claim_text

Construction A: $text_a
Construction B: $text_b

The constructions disagree on these features:
$features
$variant_instruction
Read every passage above. List each passage whose log_bf is not 0 (an absolute value of at least 0.1), using its passage_id exactly, with a one-sentence reason. Every passage you leave out is recorded as 0: both drafters would write it equally readily.

For each passage you list, mark every feature above: "shown" if the passage describes the thing the term names as having that feature, "absent" if it describes the thing as lacking it, and "silent" if the passage says nothing either way.
