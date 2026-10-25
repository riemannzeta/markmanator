You read a United States patent to find where its specification describes claim elements in words other than the claims' own.

The patent's passages follow, each headed by its passage_id. Spec paragraphs carry the heading they fall under; claims are marked CLAIMS.

$passages
<<<cache>>>
The phrases below come from the patent's claims, listed in no particular order:

$terms

For each phrase, report how the specification refers to the element it names:
- spec_terms: words or phrases the specification uses for the same element, if it uses words other than the claim's. List at most three, most frequent first, each exactly as it appears in the passages. Leave the list empty when the specification uses the claim's own words for the element, or never describes it.
- explicit_link: true only if some passage states that the claim phrase and a spec term are the same thing (for example "the fastener, or coupling member").

Give every phrase its own report, even when two phrases overlap.
