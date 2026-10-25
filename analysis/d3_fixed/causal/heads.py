"""Stage 0 helper: each span's syntactic head word, for T1's centrality proxies.

Usage: python heads.py DATA_DIR ABSENT_DIR SRC_DIR OUT_PARQUET
spaCy's current dependencies fail to load en_core_web_sm (an OverflowError in
the tokenizer), so the run pins packages to their mid-October versions:

    uv run --exclude-newer 2026-10-15 --with spacy \
      --with "en_core_web_sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl" \
      python heads.py DATA_DIR ABSENT_DIR SRC_DIR OUT_PARQUET

As in the Task B follow-ups, each claim is tagged on its normalized words, so
the tokens line up with the span. The head is the span's one token whose
syntactic head lies outside the span; when several tokens qualify, the last
noun among them; when none is a noun, the span's last noun; else no head.
No model time.
"""

import sys
from pathlib import Path

import pandas as pd
import spacy
from spacy.tokens import Doc

D, A, SRC, OUT = (Path(a) for a in sys.argv[1:5])
sys.path.insert(0, str(SRC))
from markmanator.ingest.grant import parse_grant  # noqa: E402
from markmanator.scoring.contest import normalize  # noqa: E402

u = pd.read_parquet(A / "followups.parquet")
nlp = spacy.load("en_core_web_sm")
NOUN = {"NOUN", "PROPN"}
claims, parsed = {}, {}


def parse(p, n, text):
    if (p, n) not in parsed:
        doc = Doc(nlp.vocab, words=text.split())
        for _, proc in nlp.pipeline:
            doc = proc(doc)
        parsed[p, n] = doc
    return parsed[p, n]


def head(p, span):
    if p not in claims:
        g = parse_grant(D / "raw" / "uspto" / "grants" / f"{p}.xml", p)
        claims[p] = sorted((n, normalize(t)) for n, t in g.claims)
    words = span.split()
    k = len(words)
    for n, text in claims[p]:
        cw = text.split()
        at = next((i for i in range(len(cw) - k + 1) if cw[i : i + k] == words), None)
        if at is None:
            continue
        toks = parse(p, n, text)[at : at + k]
        tops = [t for t in toks if t.head.i < at or t.head.i >= at + k or t.head.i == t.i]
        nouns = [t for t in tops if t.pos_ in NOUN] or [t for t in toks if t.pos_ in NOUN]
        return nouns[-1].text if nouns else ""
    return ""


u["head"] = [head(p, s) for p, s in zip(u["patent_no"], u["span"], strict=True)]
u[["term_id", "patent_no", "span", "head"]].to_parquet(OUT)
print("spans:", len(u), "| with a head noun:", int((u["head"] != "").sum()))
print(u.sample(20, random_state=1)[["span", "head"]].to_string())
