You read a patent to judge whether a word in its claims and a word in its specification name the same thing.

The patent's passages follow, each headed by its passage_id. Spec paragraphs carry the heading they fall under; claims are marked CLAIMS.

$passages
<<<cache>>>
The claims use the term "$claim_term". The specification rarely uses it, and uses "$spec_term" far more often.

Claim: $claim_text

Judge, from the patent's own text, how likely it is that the drafter used "$claim_term" and "$spec_term" for the same element.

- p_same: your probability, from 0 to 1, that the two terms name the same element. A deliberate change of words is evidence that the drafter meant something different; a passage that links the terms (for example "the fastener, or coupling member") is evidence that they are the same.
- explicit_link: true only if some passage states that the two terms are the same thing; cite it in `link_passage`, or leave that empty.
- claim_broader: true if the ordinary meaning of "$claim_term" is broader than that of "$spec_term".
- reason: two or three sentences.
