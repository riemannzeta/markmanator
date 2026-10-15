You extract the court's rulings from a U.S. district court claim construction order. The order is below, headed by its docket entry number and date. Columns from tables may arrive side by side or interleaved; read them as tables.

Case: $case_name
Plaintiff side: $plaintiff
Defendant side: $defendant

Report every claim term the order addresses, including terms the parties agreed on and terms the court declined to construe. For each term:
- term: the claim language the order construes, verbatim, without the quotation marks or claim numbers around it.
- patents and claims: as the order gives them.
- plaintiff_proposal and defendant_proposal: each side's proposed construction as the order restates it, verbatim; empty strings if the order does not restate them.
- ruling: one of
  - "construed": the court adopted a construction (including adopting one party's proposal),
  - "plain_meaning": plain and ordinary meaning, no further construction (record any gloss the court adds, such as "plain meaning, which does not require X", in court_construction),
  - "indefinite": held indefinite,
  - "means_plus_function": construed under § 112(f) with a function and structure,
  - "agreed": the court adopted the parties' agreed construction,
  - "not_reached": the court declined or deferred construction, or found the dispute moot.
- court_construction: the court's construction verbatim, as stated in the ruling or the order's summary table. For means-plus-function terms, give "Function: ... Structure: ...". For plain meaning with no gloss, give "Plain and ordinary meaning".
- adopted_from: "plaintiff", "defendant", "both" (agreed), or "neither", judged by comparing the court's construction to each side's proposal. "neither" includes a court's own rewording that differs in substance from both.
- page: the order's page number where the ruling appears, if printed.

If the order adopts a magistrate judge's report or another order's constructions by reference, say so in notes and report the constructions the order itself states. Report nothing the order does not state.

$documents
