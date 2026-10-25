"""Task C, stakes proxy: does a term appear in an IPR petition's claim construction section?

Usage: python petition_cc.py WORK_DIR ABSENT_PARQUET ITEMS_PARQUET OUT_DIR
Model-free. Reads the petitions ptab_survey.py downloaded (WORK_DIR/papers.parquet),
finds each petition's claim construction section with pdftotext, and marks each
term of Task B's table (absent_terms.parquet: every disputed, agreed and
unflagged term of the 219 patents, with its claim span) that the section
names, in its claim span or any slash-separated form ("a processor / the
processor"), plurals folded. ITEMS_PARQUET (agreed-terms' items) gives each
named term's joint filing date, so a petition can be dated before or after it.

The section starts at a heading that names claim construction (outside the
table of contents, whose lines end in dot leaders and a page number) and ends
at the next heading of the same or a higher level: a roman-numeral heading
ends a roman-numeral section; a lettered heading ends a lettered one, and so
does any roman-numeral heading, and so does any heading that opens the argument
(a ground, the level of skill, the prior art). A heading's number may sit on its own line.
At most 40,000 characters.

Writes OUT_DIR/petitions.parquet (one row per petition) and
OUT_DIR/term_ipr.parquet (one row per term).
"""

import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

from markmanator.scoring.agreed import fold, term_forms
from markmanator.scoring.contest import normalize

W, ABSENT, ITEMS, OUT = (Path(a) for a in sys.argv[1:5])
ROMAN = r"(?:[IVX]+)"
HEAD = re.compile(rf"^\s*(?P<num>{ROMAN}|[A-Z]|\d+)\.\s+(?P<title>\S.*)$")
TOC = re.compile(r"\.{4,}\s*\d+\s*$|\s\d+\s*$")
MAX_CHARS = 40_000


def level(num: str) -> int:
    """0 for a roman numeral (a lone I, V or X counts as one), 1 for a letter, 2 for a digit."""
    if re.fullmatch(ROMAN, num):
        return 0
    return 1 if re.fullmatch(r"[A-Z]", num) else 2


BARE = re.compile(rf"^\s*(?P<num>{ROMAN}|[A-Z])\.\s*$")
# Headings that open the argument after claim construction, at whatever level.
AFTER = re.compile(
    r"ground|level of (ordinary )?skill|unpatentab|obvious|anticipat|overview of|identification of"
    r"|precise relief|prior art|discretionary|conclusion|summary of",
    re.I,
)
# An unnumbered heading: the line is only "Claim Construction", perhaps with a rule cite.
PLAIN = re.compile(r"^\s*claim construction(\s+under)?(\s*\(?37 c\.f\.r\..{0,40})?\s*$", re.I)


def headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """(line, level, title) of every heading. pdftotext often puts a heading's
    number on its own line ("VI.") and the title on the next."""
    out = []
    for i, line in enumerate(lines):
        if TOC.search(line) or "...." in line:
            continue
        m = HEAD.match(line)
        if m:
            out.append((i, level(m["num"]), m["title"]))
            continue
        if PLAIN.match(line):
            out.append((i, 1, line.strip()))
            continue
        m = BARE.match(line)
        if m:
            nxt = next((x for x in lines[i + 1 : i + 4] if x.strip()), "")
            if not TOC.search(nxt) and "...." not in nxt:
                out.append((i, level(m["num"]), nxt.strip()))
    return out


def cc_section(text: str) -> str | None:
    """The petition's claim construction section, the longest if it has several;
    None when the petition has no such heading."""
    lines = text.splitlines()
    heads = headings(lines)
    cc = re.compile(r"claim\s+construction|construction of (the )?claim", re.I)
    best = None
    for k, (i, lev, title) in enumerate(heads):
        if not cc.search(title):
            continue
        end = next(
            (j for j, lv, t in heads[k + 1 :] if lv <= lev or AFTER.search(t)), len(lines)
        )
        section = "\n".join(lines[i + 1 : end])[:MAX_CHARS]
        if best is None or len(section) > len(best):
            best = section
    return best


papers = pd.read_parquet(W / "papers.parquet")
pet = papers[(papers["kind"] == "petition") & papers["path"].notna()].drop_duplicates("doc_id").copy()
texts = {}
for r in pet.itertuples():
    try:
        texts[r.doc_id] = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", r.path, "-"], capture_output=True, text=True, check=True
        ).stdout
    except subprocess.CalledProcessError:
        texts[r.doc_id] = ""
pet["words"] = pet["doc_id"].map(lambda d: len(texts[d].split()))
sections = {d: cc_section(t) for d, t in texts.items()}
pet["cc_found"] = pet["doc_id"].map(lambda d: sections[d] is not None)
pet["cc_text"] = pet["doc_id"].map(lambda d: sections[d] or "")
pet["cc_chars"] = pet["cc_text"].str.len()
pet["cc_norm"] = pet["cc_text"].map(lambda t: f" {fold(normalize(t))} ")
print(f"{len(pet)} petitions on {pet['patent_no'].nunique()} patents; text layer on {(pet['words'] > 1000).sum()};"
      f" claim construction section found in {pet['cc_found'].sum()}")
print(pet.groupby(pet["cc_found"])["cc_chars"].describe().round(0))

u = pd.read_parquet(ABSENT)
items = pd.read_parquet(ITEMS)[["unit_id", "filing_date"]].rename(columns={"unit_id": "term_id"})
u = u.merge(items, on="term_id", how="left")
by_patent = {p: g for p, g in pet.groupby("patent_no")}
rows = []
for r in u.itertuples():
    g = by_patent.get(r.patent_no)
    forms = term_forms(r.text, r.span)
    row = {"term_id": r.term_id, "patent_no": r.patent_no, "tier": r.tier, "n_petitions": 0, "n_cc": 0,
           "in_cc": False, "in_cc_before": False, "n_cc_before": 0, "first_petition": None}
    if g is not None:
        cc = g[g["cc_found"]]
        hit = pd.Series([any(f" {f} " in t for f in forms) for t in cc["cc_norm"]], index=cc.index, dtype=bool)
        cut = r.filing_date if isinstance(r.filing_date, str) and r.filing_date else "9999"
        before = pd.Series([d < cut for d in cc["filing_date"]], index=cc.index, dtype=bool)
        row |= {"n_petitions": len(g), "n_cc": len(cc), "in_cc": bool(hit.any()),
                "n_cc_before": int(before.sum()), "in_cc_before": bool((hit & before).any()),
                "first_petition": g["filing_date"].min()}
    rows.append(row)
t = pd.DataFrame(rows)
OUT.mkdir(parents=True, exist_ok=True)
pet.drop(columns=["cc_norm"]).to_parquet(OUT / "petitions.parquet")
t.to_parquet(OUT / "term_ipr.parquet")
print("\nTerms on patents with a petition's claim construction section, by tier:")
s = t[t["n_cc"] > 0]
print(s.groupby("tier").agg(n=("in_cc", "size"), patents=("patent_no", "nunique"), in_cc=("in_cc", "mean")).round(3))
print("\nSame, petitions filed before the term's joint filing (named terms):")
s = t[(t["n_cc_before"] > 0)]
print(s.groupby("tier").agg(n=("in_cc_before", "size"), patents=("patent_no", "nunique"),
                            in_cc=("in_cc_before", "mean")).round(3))
