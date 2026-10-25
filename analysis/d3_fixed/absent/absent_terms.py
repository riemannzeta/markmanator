"""Task B: are claim terms absent from the specification disputed more often?

Usage: python absent_terms.py DATA_DIR EXPORT_CSV OUT_DIR
Reads the per-term table (exports/pilot_per_term_v2.csv), each Part L run's units,
phrases and plans, the statements' terms, and the grant XML. No model time.

Each term is first matched to its span in the claim text, so a disputed term
copied from a statement (brackets, ellipses, paraphrase) is measured on the
claim's own words, like an unflagged phrase. Then, from the specification
alone (description and abstract, not the claims):

- absent_exact: the normalized span never appears in it;
- content_share: the share of the span's content words that appear in it.

Prints the span match, the conditional logistic regressions (stratified by
patent, 95% intervals from 10,000 bootstrap resamples of patents), the
leave-one-patent-out check on closeness, and descriptive shares. Writes the
per-term measures to OUT_DIR/absent_terms.parquet. Development evidence:
nothing is registered.
"""

import multiprocessing
import os
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from markmanator.ingest.grant import _DOCTYPE, _text, parse_grant
from markmanator.scoring.contest import ARTICLES, normalize, overlaps

D, CSV, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
B = int(os.environ.get("BOOT", 10_000))
SEED = 20261022
WORKERS = os.cpu_count() or 1
SETS = {
    "pilot": D / "pilot" / "rebuild_plain",
    "heldout": D / "heldout" / "scoring",
    "extension": D / "extension" / "plan",
}
# Function words only; claim vocabulary ("first", "plurality", "configured") stays.
STOP = set(
    """a an the and or nor but of to in on at by for from with without within into onto upon
    over under between among through about as than then that which who whom whose this these
    those it its is are was were be been being has have had do does did not no any all each
    every some such same other said wherein whereby thereof therein thereto herein one more
    least most at so if when where while whether can may must shall should will would""".split()
)

u = pd.read_csv(CSV, dtype={"patent": str})
u = u.rename(columns={"patent": "patent_no", "category": "tier"})
u["close"] = -u["logit_p_owner_mean"].abs()

# ---- Claims and specifications ----
grants, spec_text, spec_words = {}, {}, {}
for p in u["patent_no"].unique():
    path = D / "raw" / "uspto" / "grants" / f"{p}.xml"
    g = parse_grant(path, p)
    root = ET.fromstring(_DOCTYPE.sub("", path.read_text(encoding="utf-8"), count=1))
    abstract = " ".join(_text(a) for a in root.findall(".//abstract"))
    grants[p] = {n: normalize(t) for n, t in g.claims}
    spec_text[p] = " " + normalize(" ".join(t for _, _, t in g.paragraphs) + " " + abstract) + " "
    spec_words[p] = set(spec_text[p].split())

# Each term's own claims: the plan's claim for a scored term, the statement's
# claim numbers otherwise, the segmented claim for an unflagged phrase.
plans = pd.concat([pd.read_parquet(s / "plan.parquet") for s in SETS.values()])
terms = pd.concat([pd.read_parquet(D / s / "terms.parquet") for s in SETS]).drop_duplicates("term_id")
phrases = pd.concat([pd.read_parquet(D / s / "contest" / "phrases.parquet") for s in SETS])
plan_claims = plans.groupby("term_id")["claim_no"].agg(set).to_dict()
stmt_claims = {
    t: {int(n) for n in re.findall(r"\d+", str(c))} for t, c in zip(terms["term_id"], terms["claims"], strict=True)
}
asserted = (
    pd.concat([plans[["patent_no", "claim_no"]], phrases[["patent_no", "claim_no"]]])
    .groupby("patent_no")["claim_no"]
    .agg(set)
    .to_dict()
)
phrases["norm"] = phrases["text"].map(normalize)
phrase_claims = phrases.groupby(["patent_no", "norm"])["claim_no"].agg(set).to_dict()


def own_claims(row):
    if row.tier == "unflagged":
        return phrase_claims.get((row.patent_no, normalize(row.text)), set())
    out = set()
    for t in str(row.source_term_ids).split(";"):
        out |= plan_claims.get(t, set()) or stmt_claims.get(t, set())
    return out


def best_window(term, claim):
    """The claim span that best matches a term under `overlaps`: the highest word
    Jaccard (at least 0.5), then the length nearest the term's, then the earliest.
    A best window starts and ends on a term word, since trimming any other word
    from an edge cannot lower the Jaccard."""
    tw, cw = set(term.split()), claim.split()
    k = len(term.split())
    hits = [i for i, w in enumerate(cw) if w in tw]
    best = None
    for a in hits:
        for b in hits:
            if b < a or b - a + 1 > 2 * k:
                continue
            win = cw[a : b + 1]
            j = len(tw & set(win)) / len(tw | set(win))
            key = (j, -abs(len(win) - k), -a)
            if j >= 0.5 and (best is None or key > best[0]):
                best = (key, " ".join(win))
    return best


def match_span(row):
    """(span, how): `exact` when the normalized term appears word for word in a
    claim, `fuzzy` for the best overlapping window, `none` when nothing overlaps.
    Own claims first, then the patent's asserted claims, then any claim."""
    term = normalize(row.text)
    claims = grants[row.patent_no]
    own = own_claims(row) & set(claims)
    levels = [own, (asserted.get(row.patent_no, set()) & set(claims)) - own, set(claims)]
    levels[2] -= levels[0] | levels[1]
    for level in levels:
        for n in sorted(level):
            if f" {term} " in f" {claims[n]} ":
                return term, "exact"
    for level in levels:
        found = [w for n in sorted(level) if (w := best_window(term, claims[n]))]
        if found:
            span = max(found)[1]
            assert overlaps(term, span)
            return ARTICLES.sub("", span), "fuzzy"
    return None, "none"


u[["span", "match"]] = [match_span(r) for r in u.itertuples()]
spanned = u["span"].notna()
u.loc[spanned, "span_words"] = u.loc[spanned, "span"].str.split().str.len()
u["absent_exact"] = [
    float(f" {s} " not in spec_text[p]) if isinstance(s, str) else np.nan
    for p, s in zip(u["patent_no"], u["span"], strict=True)
]



def stem(text):
    """A crude plural fold, for a robustness check: "slices" reads as "slice"."""
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in text.split())


spec_stem = {p: f" {stem(t)} " for p, t in spec_text.items()}
u["absent_stem"] = [
    float(f" {stem(s)} " not in spec_stem[p]) if isinstance(s, str) else np.nan
    for p, s in zip(u["patent_no"], u["span"], strict=True)
]


def content_share(p, s):
    if not isinstance(s, str):
        return np.nan
    words = [w for w in s.split() if w not in STOP]
    return np.mean([w in spec_words[p] for w in words]) if words else np.nan


u["content_share"] = [content_share(p, s) for p, s in zip(u["patent_no"], u["span"], strict=True)]
u["missing_share"] = 1 - u["content_share"]
u["log_words"] = np.log(u["span_words"])

print("Span match by tier (named terms matched to the claim's words; unflagged phrases too):")
print(pd.crosstab(u["tier"], u["match"], margins=True))
print("\nNamed terms with no span:")
for r in u[(u["match"] == "none") & (u["tier"] != "unflagged")].itertuples():
    print(f"  {r.tier:9s} {r.patent_no}  {r.text[:100]!r}")
print("\nNo content word left (content_share undefined):", int(u["content_share"].isna().sum() - (~spanned).sum()))


# ---- Conditional logistic regression, exact likelihood ----
class Block:
    """Strata of similar size, padded to the largest. The exact conditional
    likelihood of a stratum with k cases among n units divides by the elementary
    symmetric polynomial e_k(exp(eta)), computed by a forward recursion in log
    space that carries its gradient."""

    def __init__(self, strata, y, cols):
        self.S, self.p = len(strata), len(cols)
        self.n = max(len(g) for g in strata)
        self.k = np.array([int(g[y].sum()) for g in strata])
        self.X = np.zeros((self.S, self.n, self.p))
        self.mask = np.zeros((self.S, self.n), bool)
        self.xcase = np.zeros((self.S, self.p))
        for s, g in enumerate(strata):
            x = g[cols].to_numpy(float)
            self.X[s, : len(g)] = x
            self.mask[s, : len(g)] = True
            self.xcase[s] = x[g[y].to_numpy(bool)].sum(0)

    def ll(self, beta):
        """Per-stratum log likelihood and its gradient."""
        eta = np.where(self.mask, self.X @ beta, -np.inf)
        K = self.k.max() + 1
        L = np.full((self.S, K), -np.inf)
        L[:, 0] = 0.0
        dL = np.zeros((self.S, K, self.p))
        with np.errstate(invalid="ignore", divide="ignore"):
            for j in range(self.n):
                a, b = L[:, 1:], L[:, :-1] + eta[:, j, None]
                new = np.logaddexp(a, b)
                wa = np.nan_to_num(np.exp(a - new))
                wb = np.nan_to_num(np.exp(b - new))
                dnew = wa[..., None] * dL[:, 1:] + wb[..., None] * (dL[:, :-1] + self.X[:, j, None, :])
                L[:, 1:], dL[:, 1:] = new, dnew
        idx = np.arange(self.S)
        return self.xcase @ beta - L[idx, self.k], self.xcase - dL[idx, self.k]


class CLogit:
    """Conditional logit stratified by patent; strata without both outcomes drop out."""

    def __init__(self, df, y, cols):
        strata = [g for _, g in df.groupby("patent_no") if 0 < g[y].sum() < len(g)]
        strata.sort(key=len)
        self.S, self.p = len(strata), len(cols)
        self.units = sum(len(g) for g in strata)
        self.cases = int(sum(g[y].sum() for g in strata))
        cuts = np.array_split(np.arange(self.S), 6)
        self.blocks = [Block([strata[i] for i in c], y, cols) for c in cuts if len(c)]

    def ll(self, beta):
        parts = [b.ll(beta) for b in self.blocks]
        return np.concatenate([a for a, _ in parts]), np.concatenate([g for _, g in parts])

    def fit(self, weights=None, start=None):
        w = np.ones(self.S) if weights is None else weights

        def f(beta):
            ll, g = self.ll(beta)
            return -(w @ ll), -(w @ g)

        x0 = np.zeros(self.p) if start is None else start
        return minimize(f, x0, jac=True, method="BFGS", options={"gtol": 1e-7}).x


def _fit_chunk(args):
    model, counts, start = args
    return np.array([model.fit(c.astype(float), start) for c in counts])


def boot(model, rng, start):
    """Fits on B resamples of patents, each drawn patent its own stratum."""
    counts = np.array([np.bincount(rng.integers(0, model.S, model.S), minlength=model.S) for _ in range(B)])
    chunks = np.array_split(counts, WORKERS)
    with ProcessPoolExecutor(WORKERS, mp_context=multiprocessing.get_context("fork")) as ex:
        return np.concatenate(list(ex.map(_fit_chunk, [(model, c, start) for c in chunks])))


def odds(df, y, cols, label, rng):
    m = CLogit(df, y, cols)
    beta = m.fit()
    draws = boot(m, rng, beta)
    lo, hi = np.percentile(draws, [2.5, 97.5], axis=0)
    print(f"\n{label}: {m.units} units ({m.cases} cases) on {m.S} patents with both outcomes")
    for c, b_, l_, h_ in zip(cols, beta, lo, hi, strict=True):
        print(f"  {c:16s} OR {np.exp(b_):6.2f}  [{np.exp(l_):.2f}, {np.exp(h_):.2f}]  (beta {b_:+.3f})")
    return beta, draws


rng = np.random.default_rng(SEED)
main = u[spanned & u["tier"].isin(["disputed", "unflagged"])].copy()
main["y"] = (main["tier"] == "disputed").astype(int)
print("\n==== Main: disputed vs unflagged, terms with a span ====")
odds(main, "y", ["absent_exact"], "absent_exact alone", rng)
odds(main, "y", ["absent_exact", "log_words"], "MAIN: absent_exact + log length", rng)

print("\n==== Secondary ====")
cs = main[main["content_share"].notna()]
odds(cs, "y", ["missing_share", "log_words"], "missing share of content words (1 - content_share) + log length", rng)
agr = u[spanned & u["tier"].isin(["disputed", "agreed"])].copy()
agr["y"] = (agr["tier"] == "disputed").astype(int)
odds(agr, "y", ["absent_exact", "log_words"], "disputed vs agreed: absent_exact + log length", rng)
odds(main, "y", ["absent_exact", "log_words", "close"], "with closeness: absent_exact + log length + closeness", rng)
odds(main, "y", ["close", "log_words"], "closeness + log length, same units", rng)

print("\n==== Robustness ====")
ex = main[main["match"] == "exact"]
odds(ex, "y", ["absent_exact", "log_words"], "exact spans only", rng)
odds(main, "y", ["absent_stem", "log_words"], "plurals folded (absent_stem) + log length", rng)
bins = pd.cut(main["span_words"], [0, 1, 2, 3, 4, 6, np.inf], labels=["1", "2", "3", "4", "5-6", "7+"])
for lab in ["2", "3", "4", "5-6", "7+"]:
    main[f"len_{lab}"] = (bins == lab).astype(float)
odds(main, "y", ["absent_exact"] + [f"len_{x}" for x in ["2", "3", "4", "5-6", "7+"]],
     "length as six bins instead of log length", rng)
for s, g in main.groupby("set"):
    odds(g, "y", ["absent_exact", "log_words"], f"set {s}", rng)
odds(main[main["recalled_by_memory_probe"] != True], "y", ["absent_exact", "log_words"],  # noqa: E712
     "dropping terms the model recalled from memory", rng)


# ---- Leave-one-patent-out: does absence explain part of closeness's gain? ----
NONCE = re.compile(
    r"\b(means|module|unit|mechanism|element|device|component|circuitry|logic|"
    r"configured to|operable to|adapted to|engine|system for)\b"
)
DEGREE = re.compile(
    r"\b(substantially|about|approximately|generally|relatively|sufficient\w*|near\w*|"
    r"close\w*|significant\w*|essentially)\b"
)
main["nonce"] = main["span"].map(lambda t: bool(NONCE.search(t))).astype(float)
main["degree"] = main["span"].map(lambda t: bool(DEGREE.search(t))).astype(float)
main["claim_hits"] = [
    np.log1p(" ".join(grants[p].values()).count(s)) for p, s in zip(main["patent_no"], main["span"], strict=True)
]


def fit(X, y, lam=1.0):
    X = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(X.shape[1])
    for _ in range(100):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (y - p) - lam * np.r_[0, w[1:]]
        H = X.T @ (X * (p * (1 - p))[:, None]) + lam * np.diag(np.r_[0, np.ones(len(w) - 1)])
        step = np.linalg.solve(H, g)
        w += step
        if np.abs(step).max() < 1e-9:
            break
    return w


def lopo(df, cols):
    """Log score per unit of P(disputed), each patent predicted by a model fit without it."""
    y = df["y"].to_numpy(float)
    X = df[cols].to_numpy(float)
    X = (X - X.mean(0)) / (X.std(0) + 1e-9)
    out = np.zeros(len(df))
    pats = df["patent_no"].to_numpy()
    for p in np.unique(pats):
        tr, te = pats != p, pats == p
        w = fit(X[tr], y[tr])
        q = np.clip(1 / (1 + np.exp(-(w[0] + X[te] @ w[1:]))), 1e-6, 1 - 1e-6)
        out[te] = y[te] * np.log(q) + (1 - y[te]) * np.log(1 - q)
    return out


def interval(per_unit, pats, rng):
    s = pd.Series(per_unit).groupby(pats).agg(["sum", "size"])
    idx = rng.integers(0, len(s), (B, len(s)))
    vals = s["sum"].to_numpy()[idx].sum(1) / s["size"].to_numpy()[idx].sum(1)
    return np.percentile(vals, [2.5, 97.5])


BASE = ["log_words", "nonce", "degree", "claim_hits"]
pats = main["patent_no"].to_numpy()
ls = {name: lopo(main, cols) for name, cols in {
    "base": BASE,
    "base+absent": BASE + ["absent_exact"],
    "base+close": BASE + ["close"],
    "base+absent+close": BASE + ["absent_exact", "close"],
}.items()}
print("\n==== Leave-one-patent-out log score (nats per unit; gain > 0 means the feature adds) ====")
print(f"  baseline = {BASE}")
for label, a, b in [
    ("absent_exact over baseline", "base+absent", "base"),
    ("closeness over baseline", "base+close", "base"),
    ("closeness over baseline + absent_exact", "base+absent+close", "base+absent"),
    ("absent_exact over baseline + closeness", "base+absent+close", "base+close"),
]:
    gain = ls[a] - ls[b]
    lo, hi = interval(gain, pats, rng)
    print(f"  {label:42s} {gain.mean():+.4f}  [{lo:+.4f}, {hi:+.4f}]")
diff = (ls["base+absent+close"] - ls["base+absent"]) - (ls["base+close"] - ls["base"])
lo, hi = interval(diff, pats, rng)
print(f"  change in closeness's gain when absence joins  {diff.mean():+.4f}  [{lo:+.4f}, {hi:+.4f}]")
r_ = main.groupby("patent_no").apply(
    lambda g: pd.Series({"c": g["close"] - g["close"].mean(), "a": g["absent_exact"] - g["absent_exact"].mean()}),
    include_groups=False,
)
cc = np.concatenate(r_["c"].to_numpy())
aa = np.concatenate(r_["a"].to_numpy())
print(f"  within-patent correlation of closeness and absent_exact: {np.corrcoef(cc, aa)[0, 1]:+.3f}")


# ---- Descriptive ----
def by(col):
    d = u[spanned].copy()
    if col == "district":
        d = d.assign(district=d["district"].str.split(";")).explode("district")
    t = d.groupby([col, "tier"]).agg(n=("absent_exact", "size"), absent=("absent_exact", "mean"),
                                     content=("content_share", "mean"), words=("span_words", "median"))
    return t.round(3).unstack("tier")


pd.set_option("display.width", 250)
print("\n==== Share absent by tier ====")
d = u[spanned]
print(d.groupby("tier").agg(n=("absent_exact", "size"), absent=("absent_exact", "mean"),
                             content_share=("content_share", "mean"), median_words=("span_words", "median")).round(3))
print("\nShare absent by tier and span length:")
lb = pd.cut(d["span_words"], [0, 1, 2, 3, 4, 6, np.inf], labels=["1", "2", "3", "4", "5-6", "7+"])
print(d.groupby([lb, "tier"], observed=True)["absent_exact"].agg(["size", "mean"]).round(3).unstack("tier"))
print("\nShare absent by district and tier:")
print(by("district")["absent"])
print("\nCounts by district and tier:")
print(by("district")["n"])
print("\nShare absent by set and tier:")
print(by("set")["absent"])

OUT.mkdir(parents=True, exist_ok=True)
keep = ["term_id", "patent_no", "district", "set", "tier", "text", "span", "match", "span_words",
        "absent_exact", "absent_stem", "content_share", "close"]
u[keep].to_parquet(OUT / "absent_terms.parquet")
print(f"\nWrote {len(u)} rows to {OUT / 'absent_terms.parquet'}")
