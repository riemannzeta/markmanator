"""Task B follow-ups: noun phrases only, and a mention-count dose-response.

Usage: python followups.py DATA_DIR ABSENT_DIR SCRIPT
Needs spaCy and en_core_web_sm (run with `uv run --with spacy --with
"en_core_web_sm @ <wheel url>"`). No model time.

1. Noun phrases. Each span is tagged in its claim (spaCy on the claim's
   normalized words, so tokens line up with the span). A span is a noun
   phrase (np_head) when exactly one of its tokens has its syntactic head
   outside the span and that token is a noun or proper noun: "authentication
   credential", "plurality of frequencies", "means for processing ..." pass;
   "operable to evaluate", "in response to", "associated with a" fail. A
   stricter test (np_base) asks that the span lie inside one of spaCy's base
   noun chunks.
2. Mentions. How often each span appears, word for word, in the description
   and abstract, and in how many paragraphs. The fuel-for-argument reading
   predicts that dispute odds rise with mentions among terms the
   specification uses.

Reuses the main script's conditional logit. 10,000 bootstrap resamples of
patents. Writes ABSENT_DIR/followups.parquet. Development evidence.
"""

import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
import spacy
from spacy.tokens import Doc

from markmanator.ingest.grant import _DOCTYPE, _text, parse_grant
from markmanator.scoring.contest import normalize

D, A, SCRIPT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
B, WORKERS = int(os.environ.get("BOOT", 10_000)), os.cpu_count() or 1
src = SCRIPT.read_text()
# The main script's conditional logit (Block, CLogit, boot, odds).
exec(
    "import multiprocessing\nfrom concurrent.futures import ProcessPoolExecutor\nfrom scipy.optimize import minimize\n"
    + src[src.index("class Block:") : src.index("rng = np.random.default_rng(SEED)")],
    globals(),
)

u = pd.read_parquet(A / "absent_terms.parquet")
u = u[u["span"].notna()].copy()
nlp = spacy.load("en_core_web_sm")

claims, paras = {}, {}
for p in u["patent_no"].unique():
    path = D / "raw" / "uspto" / "grants" / f"{p}.xml"
    g = parse_grant(path, p)
    root = ET.fromstring(_DOCTYPE.sub("", path.read_text(encoding="utf-8"), count=1))
    claims[p] = sorted((n, normalize(t)) for n, t in g.claims)
    paras[p] = [f" {normalize(t)} " for _, _, t in g.paragraphs] + [
        f" {normalize(_text(a))} " for a in root.findall(".//abstract")
    ]

parsed = {}


def parse(p, n, text):
    """The claim's normalized words, tagged and parsed as given."""
    if (p, n) not in parsed:
        doc = Doc(nlp.vocab, words=text.split())
        for _, proc in nlp.pipeline:
            doc = proc(doc)
        parsed[p, n] = doc
    return parsed[p, n]


def syntax(p, span):
    """(np_head, np_base, head POS) for the span's first occurrence in the claims."""
    words = span.split()
    k = len(words)
    for n, text in claims[p]:
        cw = text.split()
        at = next((i for i in range(len(cw) - k + 1) if cw[i : i + k] == words), None)
        if at is None:
            continue
        doc = parse(p, n, text)
        toks = doc[at : at + k]
        heads = [t for t in toks if t.head.i < at or t.head.i >= at + k or t.head.i == t.i]
        head_pos = heads[0].pos_ if len(heads) == 1 else "multi"
        np_head = len(heads) == 1 and heads[0].pos_ in {"NOUN", "PROPN"}
        np_base = any(c.start <= at and at + k <= c.end for c in doc.noun_chunks) and toks[-1].pos_ in {"NOUN", "PROPN"}
        return np_head, np_base, head_pos
    return None, None, "unfound"


u[["np_head", "np_base", "head_pos"]] = [syntax(p, s) for p, s in zip(u["patent_no"], u["span"], strict=True)]
u["mentions"] = [sum(t.count(f" {s} ") for t in paras[p]) for p, s in zip(u["patent_no"], u["span"], strict=True)]
u["mention_paras"] = [sum(f" {s} " in t for t in paras[p]) for p, s in zip(u["patent_no"], u["span"], strict=True)]
u["claim_uses"] = [
    sum(f" {t} ".count(f" {s} ") for _, t in claims[p]) for p, s in zip(u["patent_no"], u["span"], strict=True)
]
off = (u["mentions"] == 0) != (u["absent_exact"] == 1)
print("Spans whose paragraph count disagrees with absent_exact:", int(off.sum()))
print(u.loc[off, ["span", "absent_exact", "mentions"]].head(10).to_string())
u["log_words"] = np.log(u["span_words"])
u["log_mentions"] = np.log(u["mentions"].clip(lower=1))
u["log_paras"] = np.log(u["mention_paras"].clip(lower=1))
u["log_claim_uses"] = np.log(u["claim_uses"].clip(lower=1))
BINS = [(1, 1, "1"), (2, 4, "2-4"), (5, 14, "5-14"), (15, 10**9, "15+")]
for lo, hi, lab in BINS:
    u[f"m_{lab}"] = u["mentions"].between(lo, hi).astype(float)

pd.set_option("display.width", 250)
m = u[u["tier"].isin(["disputed", "unflagged"])].copy()
m["y"] = (m["tier"] == "disputed").astype(int)

print("==== Syntax of the spans ====")
print("Tagged:", int(m["np_head"].notna().sum()), "of", len(m), "| not found in claims:", int(m["np_head"].isna().sum()))
print("\nShare that are noun phrases, by tier:")
print(m.groupby("tier")[["np_head", "np_base"]].mean().round(3))
print("\nHead part of speech by tier (share):")
print(pd.crosstab(m["head_pos"], m["tier"], normalize="columns").round(3))
print("\nShare absent, noun phrases vs the rest, by tier:")
print(m.groupby(["np_head", "tier"])["absent_exact"].agg(["size", "mean"]).round(3))
print("\nUnflagged spans that are not noun phrases (sample):")
print(m[(m["tier"] == "unflagged") & (m["np_head"] == False)]["span"].sample(25, random_state=1).tolist())  # noqa: E712
print("\nDisputed spans that are not noun phrases (sample):")
print(m[(m["tier"] == "disputed") & (m["np_head"] == False)]["span"].sample(25, random_state=1).tolist())  # noqa: E712

rng = np.random.default_rng(20261023)
print("\n==== 1. Noun phrases only ====")
odds(m[m["np_head"] == True], "y", ["absent_exact", "log_words"], "noun phrases (np_head): absent_exact + log length", rng)  # noqa: E712
odds(m[m["np_base"] == True], "y", ["absent_exact", "log_words"], "base noun chunks (np_base): absent_exact + log length", rng)  # noqa: E712
odds(m[m["np_head"] == False], "y", ["absent_exact", "log_words"], "everything else: absent_exact + log length", rng)  # noqa: E712

print("\n==== 2. Mentions ====")
print("Mentions in the specification by tier (spans present at least once):")
pres = m[m["mentions"] > 0]
print(pres.groupby("tier")["mentions"].describe(percentiles=[0.25, 0.5, 0.75, 0.9]).round(1))
print("\nShare disputed by mention band and length (disputed / (disputed + unflagged)):")
band = pd.cut(m["mentions"], [-1, 0, 1, 4, 14, 10**9], labels=["0", "1", "2-4", "5-14", "15+"])
lb = pd.cut(m["span_words"], [0, 1, 2, 3, 6, np.inf], labels=["1", "2", "3", "4-6", "7+"])
print(m.groupby([lb, band], observed=True)["y"].agg(["size", "mean"]).round(3).unstack(1))
print("\nShare disputed by mention band, all lengths:")
print(m.groupby(band, observed=True)["y"].agg(["size", "mean"]).round(3))
bins = [f"m_{lab}" for _, _, lab in BINS]
odds(m, "y", bins + ["log_words"], "mention bands against absent (the reference) + log length", rng)
odds(pres, "y", ["log_mentions", "log_words"], "present spans: log mentions + log length", rng)
odds(pres, "y", ["log_paras", "log_words"], "present spans: log paragraphs mentioning + log length", rng)
odds(pres, "y", ["log_mentions", "log_words", "log_claim_uses"], "present spans: log mentions + log length + log claim uses", rng)
np_pres = pres[pres["np_head"] == True]  # noqa: E712
odds(np_pres, "y", ["log_mentions", "log_words"], "present noun phrases: log mentions + log length", rng)
odds(m[m["np_head"] == True], "y", bins + ["log_words"], "noun phrases: mention bands against absent + log length", rng)  # noqa: E712

keep = ["term_id", "patent_no", "tier", "span", "span_words", "absent_exact", "np_head", "np_base", "head_pos",
        "mentions", "mention_paras", "claim_uses"]
u[keep].to_parquet(A / "followups.parquet")
print(f"\nWrote {len(u)} rows to {A / 'followups.parquet'}")
