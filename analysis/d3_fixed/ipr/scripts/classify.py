"""Label each PTAB document with the role it could play as evidence."""
import re
import pandas as pd

EXHIBIT = {"Exhibit", "Exhibits"}


def kind(r) -> str | None:
    t = r.title.lower() if isinstance(r.title, str) else ""
    party = r.party if isinstance(r.party, str) else ""
    cat = r.category if isinstance(r.category, str) else ""
    if cat in EXHIBIT or (r.doc_number == r.doc_number and r.doc_number >= 1000):
        return None
    if party.startswith("PATENT OWN"):
        if "waiver" in t or "objection" in t or "motion" in t:
            return None
        if "preliminary" in t and re.search(r"sur[- ]?reply", t):
            return "po_prelim_sur_reply"
        if "preliminary response" in t or cat == "POPR" or "po's preliminary" in t:
            return "po_preliminary_response"
        if "discretionary denial" in t:
            return "po_discretionary_denial_brief"
        if re.search(r"sur[- ]?reply", t) and not re.search(r"rpi|privity", t):
            return "po_sur_reply"
        if re.search(r"patent owner'?s? response|^ibm's patent owner response", t) or (
            cat == "RESPONSE" and "response" in t and "director" not in t):
            return "po_response"
        return None
    if party == "BOARD":
        if "director review" in t or "director discretionary" in t or "pop request" in t:
            return None
        if "final written decision" in t or cat == "FINAL":
            return "final_written_decision"
        if "settlement" in t or "terminat" in t:
            return None
        if "rehearing" in t and "decision" in t:
            return "rehearing_decision"
        if cat == "DECISION" or re.search(r"institut", t) and "decision" in t \
                or "trial instituted document" in t \
                or re.search(r"^(decision[- ]*)?(denying )?institution of inter partes", t):
            return "institution_decision"
        return None
    if party == "PETITIONER":
        if cat == "PETITION" or re.match(r"(corrected )?petition for inter partes review", t):
            return "petition"
        if re.search(r"reply to patent owner'?s'? response|^petitioner'?s'? reply$", t) or cat == "REPLYTOOPP":
            return "petitioner_reply"
    return None


def label(docs: pd.DataFrame) -> pd.DataFrame:
    docs = docs.copy()
    docs["kind"] = [kind(r) for r in docs.itertuples()]
    return docs
