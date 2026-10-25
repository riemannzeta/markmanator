You read the record behind a claim construction that the parties to a U.S. patent case agreed on, to find what the agreement rests on.

Patent: U.S. Patent $patent_no
Claim term: "$term"
Agreed construction: "$construction"

The parties' joint filing of $filing_date, around this term (tables may arrive with their columns interleaved; read them as tables):
$filing

Sentences of the patent's specification that contain the term with a definitional cue ("as used herein", "means", "refers to", "is defined as", "the term") or put it in quotation marks:
$definitions

Statements from the patent's prosecution history, and from the patent owner's papers in inter partes review filed before the joint filing, that a reader marked as bearing on the term:
$statements

Decide what the agreed construction rests on, and give one basis:
- D: it follows an express definition in the specification: a listed sentence, or specification text the filing quotes, defines the term or states what it is the same as, and the agreed construction tracks that language.
- P: it follows a statement, amendment or disclaimer made during prosecution or in an inter partes review, and the agreed construction tracks it.
- C: the filing says the construction comes from an earlier court's or the Patent Trial and Appeal Board's construction of the term.
- O: the agreed construction is the term's plain and ordinary meaning, or says no construction is needed, and adds nothing further.
- S: any other construction: a substantive construction that none of the sources above supports, a § 112(f) function and structure, a finding that a preamble limits, a corrected typographical error, or an agreement about antecedent basis.

When more than one applies, give the basis the agreed construction most directly tracks; if the filing cites an earlier construction of the term, give C. Judge only from the text above. A specification sentence that uses the term, gives an example of it or describes a preferred embodiment is not an express definition.

Also report, whatever the basis:
- definition_in_record: whether the text above shows an express definition of the term in the specification;
- prosecution_in_record: whether it shows a prosecution or IPR statement that says what the term means or covers;
- earlier_construction_cited: whether the filing cites an earlier court's or the Board's construction of the term;
- evidence: the words, copied exactly, that the basis rests on, or an empty string for O and S;
- reason: one or two sentences.
