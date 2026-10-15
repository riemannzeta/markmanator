You extract the disputed claim terms from the parties' claim construction filings in a U.S. patent case. The filings are below, each headed by its docket entry number and date. They may include a joint claim construction statement, its exhibits or appendices, a later joint claim construction chart, or a joint claim construction brief. Columns from tables may arrive side by side or interleaved; read them as tables.

Case: $case_name
Plaintiff side: $plaintiff
Defendant side: $defendant

Report every claim term the parties identified for construction, disputed or agreed. Where several filings list the same term, use the latest filing's version, and record the entry number you used. Copy every term and proposal verbatim, without the evidence citations that often follow a proposal (column-and-line cites, "Intrinsic Evidence:", "Extrinsic Evidence:", expert declarations). Keep alternative constructions that a party offers "to the extent the Court determines a construction is needed": put the primary position first, then "ALTERNATIVELY:" and the alternative.

For each term:
- term: the claim language in dispute, verbatim, without the quotation marks or claim numbers around it.
- patents: the patents it appears in, as numbers or short forms ("'339 patent"), as the filing gives them.
- claims: the claim numbers, as the filing gives them.
- disputed: false if the parties agreed on a construction.
- plaintiff_proposal and defendant_proposal: each side's position verbatim, such as a construction, "Plain and ordinary meaning", "Indefinite", or a function-and-structure statement under 35 U.S.C. § 112(f). Use an empty string when a side states no position, and for agreed terms.
- agreed_construction: the agreed construction verbatim, or an empty string.
- proposed_by: the party that asked for construction, if the filing says so; otherwise an empty string.
- source_entry: the docket entry number of the filing you copied from.

Report terms the filings say are withdrawn or moot in withdrawn_terms, verbatim, and leave them out of terms. Report nothing that the filings do not state.

$documents
