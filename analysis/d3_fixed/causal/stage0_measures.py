"""Stage 0 of docs/causal_model_plan.md: the measures, from grant text and statements.

Usage: python stage0_measures.py DATA_DIR ABSENT_DIR EXPORT_CSV HEADS_PARQUET OUT_DIR
Reads Task B's span table (absent_terms.parquet, followups.parquet,
mismatch_spans.parquet), the per-term export (pilot_per_term_v2.csv) for the
model-read scores, the span heads from heads.py, each set's statements and
proposals, and the grant XML. No model time. Writes OUT_DIR/measures.parquet,
one row per span, and the hand-check samples for T4 and T7.

Measures, all computed on the span's normalized words:

- T1, centrality proxies: the span, or its head noun, appears in the title, in
  the abstract, in the first independent claim; the number of independent
  claims that contain the span.
- T2, where the mentions sit: mentions in the detailed description, in the front
  matter (field, background, summary, related applications, abstract) and in the
  brief description of the drawings. A patent with no heading that opens a
  detailed description gets no split (`sections_ok` false).
- T3, lexical markers: a term of degree, functional language, a nonce word.
- T4, dispute type: `validity` when any of the unit's statement terms has a
  defendant's proposal that says indefinite or invokes § 112(f) / ¶ 6 or
  means-plus-function; `construction` otherwise; none for unflagged spans and
  for named spans without a proposal.
- T5, claim uses split into the patent's asserted claims (the claims the plans
  and the contest phrases came from) and its other claims.
- T7, a regex definition: the span shares a sentence of the description or
  abstract with "as used herein", "means", "refers to", "is defined as" or
  "the term", counting only cue words outside the span itself.
"""

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd

from markmanator.ingest.grant import _DOCTYPE, _text, parse_grant
from markmanator.scoring.contest import normalize

D, A, CSV, HEADS, OUT = (Path(a) for a in sys.argv[1:6])
SETS = ["pilot", "heldout", "extension"]

u = pd.read_parquet(A / "followups.parquet")
u = u.merge(pd.read_parquet(A / "absent_terms.parquet")[["term_id", "set", "district", "close", "text", "match"]],
            on="term_id")
mm = pd.read_parquet(A / "mismatch_spans.parquet").rename(columns={"unit_id": "term_id"})
u = u.merge(mm[["term_id", "eligible", "explicit_link_votes"]], on="term_id", how="left")
x = pd.read_csv(CSV, dtype={"patent": str})
u = u.merge(x[["term_id", "logit_p_indefinite_mean", "recalled_by_memory_probe", "post_cutoff", "n_words",
               "source_term_ids"]], on="term_id", how="left")
u = u.merge(pd.read_parquet(HEADS)[["term_id", "head"]], on="term_id", how="left")
u["head"] = u["head"].fillna("")
u["valid"] = u["logit_p_indefinite_mean"]
pat_post = u.groupby("patent_no")["post_cutoff"].any()
u["patent_post_cutoff"] = u["patent_no"].map(pat_post)

# ---- Grant text ----
FRONT = re.compile(
    r"FIELD|BACKGROUND|SUMMARY|RELATED|PRIORITY|CROSS|INCORPORATION|OBJECT|TECHNICAL|PRIOR ART|"
    r"DISCLOSURE OF (THE )?INVENTION|STATEMENT|GOVERNMENT|FEDERALLY|TABLE OF CONTENTS|COPYRIGHT|REFERENCE TO"
)
DRAW = re.compile(r"BRIEF DESCRIPTION|DESCRIPTION OF (THE )?(SEVERAL )?(VIEWS|DRAWINGS?|FIGURES?)")
DEP = re.compile(r"\bclaims? \d+")
SENT = re.compile(r"(?<=[.?!])\s+(?=[A-Z])")
CUE = re.compile(r"\b(as used herein|means|refers to|is defined as|the term)\b")
CUE_STRICT = re.compile(r"\b(as used herein|refers to|is defined as|the term)\b|\bmeans\b(?! for| of)")
# Post hoc, after T7's hand check: the cue must attach to the span itself.
DEF_AFTER = r"(?: as used herein)?(?: means| refers to| is defined as| shall mean| denotes| is used to refer to| is intended to mean)\b(?! for\b| of\b| that\b)"


def adjacent(sentence, span):
    s = re.escape(span)
    return bool(re.search(rf" (?:the )?term {s} | as used herein {s} | {s}{DEF_AFTER}", sentence))


G = {}
for p in u["patent_no"].unique():
    path = D / "raw" / "uspto" / "grants" / f"{p}.xml"
    g = parse_grant(path, p)
    root = ET.fromstring(_DOCTYPE.sub("", path.read_text(encoding="utf-8"), count=1))
    abstract = " ".join(_text(a) for a in root.findall(".//abstract"))
    # A paragraph belongs to the detailed description from the first heading
    # that is neither front matter nor the drawings' description.
    section, state, sections = [], "front", False
    for _, h, _ in g.paragraphs:
        H = h.upper().strip()
        if state == "front" and H:
            if DRAW.search(H) and not re.search(r"DETAILED", H):
                state_now = "drawings"
            elif FRONT.search(H) and not re.search(r"DETAILED|EMBODIMENT", H):
                state_now = "front"
            else:
                state, state_now, sections = "detail", "detail", True
        elif state == "front":
            state_now = section[-1] if section else "front"
        else:
            state_now = "detail"
        section.append(state_now)
    claims = sorted((n, normalize(t)) for n, t in g.claims)
    indep = [n for n, t in sorted(g.claims) if not DEP.search(t.lower())]
    sentences = [normalize(s) for _, _, t in g.paragraphs for s in SENT.split(t)]
    sentences += [normalize(s) for s in SENT.split(abstract)]
    G[p] = {
        "title": f" {normalize(g.title)} ",
        "abstract": f" {normalize(abstract)} ",
        "paras": [(sec, f" {normalize(t)} ") for sec, (_, _, t) in zip(section, g.paragraphs, strict=True)],
        "sections_ok": sections,
        "claims": dict(claims),
        "indep": indep,
        "sentences": [f" {s} " for s in sentences],
    }

plans = pd.concat([pd.read_parquet(D / s / p / "plan.parquet")
                   for s, p in [("pilot", "rebuild_plain"), ("heldout", "scoring"), ("extension", "plan")]])
phrases = pd.concat([pd.read_parquet(D / s / "contest" / "phrases.parquet") for s in SETS])
asserted = (pd.concat([plans[["patent_no", "claim_no"]], phrases[["patent_no", "claim_no"]]])
            .groupby("patent_no")["claim_no"].agg(set).to_dict())


def has(text, w):
    return bool(w) and f" {w} " in text


rows = []
for r in u.itertuples():
    g, s, hd = G[r.patent_no], r.span, r.head
    ss = f" {s} "
    first = g["claims"].get(g["indep"][0], "") if g["indep"] else ""
    det = sum(t.count(ss) for sec, t in g["paras"] if sec == "detail")
    front = sum(t.count(ss) for sec, t in g["paras"] if sec == "front") + g["abstract"].count(ss)
    draw = sum(t.count(ss) for sec, t in g["paras"] if sec == "drawings")
    a_uses = sum(f" {t} ".count(ss) for n, t in g["claims"].items() if n in asserted.get(r.patent_no, set()))
    o_uses = sum(f" {t} ".count(ss) for n, t in g["claims"].items() if n not in asserted.get(r.patent_no, set()))
    hits = [t for t in g["sentences"] if ss in t]
    rest = [t.replace(ss, " ") for t in hits]
    defn = [t for t, x in zip(hits, rest, strict=True) if CUE.search(x)]
    strict = [t for t, x in zip(hits, rest, strict=True) if CUE_STRICT.search(x)]
    adj = [t for t in hits if adjacent(t, s)]
    rows.append({
        "term_id": r.term_id,
        "title_span": has(g["title"], s), "title_head": has(g["title"], s) or has(g["title"], hd),
        "abstract_span": has(g["abstract"], s), "abstract_head": has(g["abstract"], s) or has(g["abstract"], hd),
        "first_claim_span": has(f" {first} ", s),
        "first_claim_head": has(f" {first} ", s) or has(f" {first} ", hd),
        "indep_uses": sum(has(f" {g['claims'][n]} ", s) for n in g["indep"]),
        "m_detail": det, "m_front": front, "m_drawings": draw, "sections_ok": g["sections_ok"],
        "uses_asserted": a_uses, "uses_other": o_uses,
        "def_regex": bool(defn), "def_strict": bool(strict), "def_sentence": defn[0].strip() if defn else "",
        "def_adjacent": bool(adj), "adj_sentence": adj[0].strip() if adj else "",
    })
u = u.merge(pd.DataFrame(rows), on="term_id")

NONCE = re.compile(r"\b(module|unit|mechanism|element|logic)\b")
FUNC = re.compile(r"\b(configured to|adapted to|operable to)\b")
DEGREE = re.compile(r"\b(substantially|about|approximately)\b")
u["m_nonce"] = u["span"].map(lambda t: bool(NONCE.search(t)))
u["m_func"] = u["span"].map(lambda t: bool(FUNC.search(t)))
u["m_degree"] = u["span"].map(lambda t: bool(DEGREE.search(t)))
u["marked"] = u["m_nonce"] | u["m_func"] | u["m_degree"]

# ---- T4: dispute type from the defendant's proposal ----
VALID = re.compile(
    r"indefinite|112\s*\(\s*f\s*\)|112\s*\(\s*6\s*\)|112[^a-z0-9]{0,8}(¶|par\w*\.?)\s*6|"
    r"means[- ]plus[- ]function|step[- ]plus[- ]function",
    re.I,
)
# v2, after T4's hand checks: "not indefinite" and "not subject to § 112(6)" are no
# validity challenge, and a proposal that names a function and a structure invokes
# § 112(f) without citing it.
NOT_INDEF = re.compile(
    r"\bnot\s+indefinite|\bnot\s+(?:subject\s+to|governed\s+by)[^;]{0,60}?112\s*"
    r"(?:\(\s*[f6]\s*\)|[^a-z0-9]{0,8}(?:¶|par\w*\.?)\s*6)?|\bnot\s+(?:a\s+)?means[- ]plus[- ]function",
    re.I,
)
FUNC_STRUCT = re.compile(r"\bfunction\s*:.*\bstructures?\s*:", re.I | re.S)


def validity_v2(p):
    q = NOT_INDEF.sub(" ", p)
    return bool(VALID.search(q) or FUNC_STRUCT.search(q))


cands = pd.concat([pd.read_parquet(D / s / "candidates.parquet") for s in SETS]).drop_duplicates("cand_id")
deft = cands[cands["cand_id"].str.endswith(":defendant")].set_index("term_id")["text"].astype(str)
types, types_v1, props = [], [], []
for r in u.itertuples():
    if r.tier == "unflagged" or not isinstance(r.source_term_ids, str):
        types.append(None), types_v1.append(None), props.append("")
        continue
    ps = [deft[t] for t in r.source_term_ids.split(";") if t in deft.index]
    props.append(" || ".join(ps))
    types_v1.append(None if not ps else "validity" if any(VALID.search(p) for p in ps) else "construction")
    types.append(None if not ps else "validity" if any(validity_v2(p) for p in ps) else "construction")
u["dispute_type_v1"] = types_v1
u["dispute_type"], u["defendant_proposal"] = types, props

u["linked"] = (u["explicit_link_votes"] >= 3).astype(float)
OUT.mkdir(parents=True, exist_ok=True)
u.to_parquet(OUT / "measures.parquet")

pd.set_option("display.width", 250)
print("Units:", len(u), "| patents:", u["patent_no"].nunique())
print("\nPatents with a detected detailed description:", int(pd.Series({p: g['sections_ok'] for p, g in G.items()}).sum()),
      "of", len(G))
print("\nShares by tier:")
cols = ["title_head", "abstract_head", "first_claim_head", "title_span", "abstract_span", "first_claim_span",
        "marked", "m_nonce", "m_func", "m_degree", "def_regex", "def_strict", "linked"]
print(u.groupby("tier")[cols + ["def_adjacent"]].mean().round(3).T)
print("\nMedian counts by tier:")
print(u.groupby("tier")[["indep_uses", "m_detail", "m_front", "m_drawings", "uses_asserted", "uses_other"]]
      .agg(["mean", "median"]).round(2).T)
print("\nDispute type by tier:")
print(pd.crosstab(u["tier"], u["dispute_type"].fillna("none")))

# Hand-check samples (fixed seeds).
d = u[u["tier"] == "disputed"]
s4 = pd.concat([d[d["dispute_type_v1"] == "validity"].sample(25, random_state=4),
                d[d["dispute_type_v1"] == "construction"].sample(25, random_state=4)])
s4[["term_id", "patent_no", "span", "dispute_type_v1", "defendant_proposal"]].to_csv(OUT / "t4_handcheck_v1.csv",
                                                                                   index=False)
s7 = pd.concat([u[u["def_regex"]].sample(25, random_state=7),
                u[(u["linked"] == 1) & ~u["def_regex"]].sample(25, random_state=7)])
s7[["term_id", "patent_no", "tier", "span", "def_regex", "linked", "explicit_link_votes", "def_sentence"]].to_csv(
    OUT / "t7_handcheck_v1.csv", index=False)
# Second checks, fresh seeds: the v2 coder, and the adjacent-cue measure.
s4b = pd.concat([d[d["dispute_type"] == "validity"].sample(25, random_state=40),
                 d[d["dispute_type"] == "construction"].sample(25, random_state=40)])
s4b[["term_id", "patent_no", "span", "dispute_type", "defendant_proposal"]].to_csv(OUT / "t4_handcheck_v2.csv",
                                                                                    index=False)
s7b = u[u["def_adjacent"]].sample(min(50, int(u["def_adjacent"].sum())), random_state=70)
s7b[["term_id", "patent_no", "tier", "span", "linked", "explicit_link_votes", "adj_sentence"]].to_csv(
    OUT / "t7_handcheck_adjacent.csv", index=False)
print("\nDispute type, v1 against v2 coder (disputed terms):")
print(pd.crosstab(d["dispute_type_v1"].fillna("none"), d["dispute_type"].fillna("none")))
print("\nAdjacent-cue definition against agents' explicit links, all spans:")
print(pd.crosstab(u["def_adjacent"], u["linked"], margins=True))
print("\nRegex definition against agents' explicit links (3+ of 5), all spans:")
print(pd.crosstab(u["def_regex"], u["linked"], margins=True))
print(f"\nWrote {len(u)} rows to {OUT / 'measures.parquet'} and the two hand-check samples")
