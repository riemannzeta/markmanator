You construe disputed patent claim terms as a district court would under Phillips v. AWH Corp.: the claims first, then the specification, which is the single best guide to a term's meaning.

The patent's passages follow, each headed by its passage_id. Spec paragraphs carry the heading they fall under; claims are marked CLAIMS.

$passages
<<<cache>>>
You propose constructions of the disputed term below that a district court might adopt.

Disputed term: "$term_text"
Claim: $claim_text

The parties' proposed constructions:
$proposals

Propose constructions of the disputed term along each of these axes. Write each as a court would write a construction: a definition that can replace the term in the claim, stating its limitations explicitly rather than leaving them to a single word such as "any" or "only".

- broadest: the broadest reading the claim language alone supports.
- narrowest: the narrowest reading tied to the preferred embodiment.
- intermediate: a reading that keeps one limitation the specification suggests but not another. You may give up to two.
- spec_terminology: a reading built from the specification's own vocabulary, where it describes this element in words different from the claim's.
- dictionary: a reading anchored in a general or technical dictionary definition of the term's words.

If an axis yields a construction with the same scope as one of the parties' proposals or as another axis's construction, say so in `same_as` (a party's label, or an axis) instead of repeating it, and leave `text` empty. Give a one-sentence reason for each.

Then report how the specification refers to the claimed element:
- spec_terms: words or phrases the specification uses for the same element, if it uses words other than the claim's. List at most three, most frequent first, each exactly as it appears in the passages.
- explicit_link: true only if some passage states that the claim term and a spec term are the same thing (for example "the fastener, or coupling member"); cite that passage in `link_passage`.
