"""Stage 0 of docs/causal_model_plan.md: tests T0 to T7 on the 219 patents.

Usage: python stage0.py MEASURES_PARQUET EXPORT_CSV ABSENT_SCRIPT
Reads stage0_measures.py's per-span table, the per-term export (for T0's check
on all 3,138 terms) and Task B's script (for its exact conditional logit). No
model time. Development evidence: nothing is registered.

Every regression is a conditional logit stratified by patent (Task B's code),
log length always in, 95% intervals from resamples of patents: 10,000 for
the models and AUCs a falsifier names (`main=True`), 2,000 for the rest, to
keep the run near three hours on four cores. Resamples are drawn over the full list of patents from one seed per
comparison, so two models in a comparison see the same resampled patents and
their difference has a valid interval. Closeness and validity exposure enter
per standard deviation across all spans.

Outcomes: "named" is disputed or agreed against unflagged; "disputed vs agreed"
is within named terms; tests built on an earlier result (T1, T2, T3, T5, T6,
T7) keep that result's outcome, disputed against unflagged, and also report
named against unflagged.

Holm family (plan): T0, T1, T3, T4, T6, T7. Each test's p-value is the
two-sided bootstrap p (twice the share of resampled estimates on the far side
of zero) of the interval its falsifier names; a test that needs two intervals
to pass takes the larger p, and T4, which passes if either interaction does,
takes twice the smaller. The plan's point thresholds (T1's two thirds and
OR 2, T3's AUC 0.70 and half the log odds ratio, T6's one fifth) are checked
on the point estimates and reported beside the p-values.
"""

import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize  # noqa: F401  (used by the exec'd code)

MEAS, CSV, SCRIPT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
B = int(os.environ.get("BOOT", 10_000))
B_SIDE = int(os.environ.get("BOOT_SIDE", min(B, 2_000)))
WORKERS = os.cpu_count() or 1
src = SCRIPT.read_text()
exec(src[src.index("class Block:") : src.index("class CLogit:")], globals())  # Task B's Block

u = pd.read_parquet(MEAS)
PATENTS = np.array(sorted(u["patent_no"].unique()))
u["log_words"] = np.log(u["span_words"])
for c in ["close", "valid"]:
    u[f"{c}_z"] = (u[c] - u[c].mean()) / u[c].std()
u["log_m"] = np.log1p(u["mentions"])
u["log_k"] = np.log1p(u["claim_uses"])
u["log_indep"] = np.log1p(u["indep_uses"])
for c in ["m_detail", "m_front", "m_drawings", "uses_asserted", "uses_other"]:
    u[f"log_{c}"] = np.log1p(u[c])
BANDS = [(1, 1, "1"), (2, 4, "2-4"), (5, 14, "5-14"), (15, 10**9, "15+")]
for lo, hi, lab in BANDS:
    u[f"m_{lab}"] = u["mentions"].between(lo, hi).astype(float)
MB = [f"m_{lab}" for *_, lab in BANDS]
for c in ["title_head", "abstract_head", "first_claim_head", "title_span", "abstract_span", "first_claim_span",
          "m_nonce", "m_func", "m_degree", "marked", "def_regex", "def_strict"]:
    u[c] = u[c].astype(float)
u["named"] = u["tier"].isin(["disputed", "agreed"]).astype(int)
u["disp"] = (u["tier"] == "disputed").astype(int)
DU = u[u["tier"].isin(["disputed", "unflagged"])]
NU = u
DA = u[u["tier"].isin(["disputed", "agreed"])]


class CL:
    """Conditional logit over strata `strat`; resamples draw clusters (patents)."""

    def __init__(self, df, y, cols, strat="patent_no"):
        groups = [g for _, g in df.groupby(strat) if 0 < g[y].sum() < len(g)]
        groups.sort(key=len)
        self.S, self.p, self.cols = len(groups), len(cols), cols
        self.units = sum(len(g) for g in groups)
        self.cases = int(sum(g[y].sum() for g in groups))
        self.patents = len({g["patent_no"].iloc[0] for g in groups})
        self.where = np.searchsorted(PATENTS, [g["patent_no"].iloc[0] for g in groups])
        cuts = np.array_split(np.arange(self.S), 6)
        self.blocks = [Block([groups[i] for i in c], y, cols) for c in cuts if len(c)]

    def ll(self, beta):
        parts = [b.ll(beta) for b in self.blocks]
        return np.concatenate([a for a, _ in parts]), np.concatenate([g for _, g in parts])

    def fit(self, w=None, start=None):
        w = np.ones(self.S) if w is None else w

        def f(beta):
            ll, g = self.ll(beta)
            return -(w @ ll), -(w @ g)

        x0 = np.zeros(self.p) if start is None else start
        return minimize(f, x0, jac=True, method="BFGS", options={"gtol": 1e-7}).x


def _chunk(args):
    m, counts, start = args
    return np.array([m.fit(c[m.where].astype(float), start) for c in counts])


def counts(seed, main=False):
    rng = np.random.default_rng(seed)
    n = len(PATENTS)
    return np.array([np.bincount(rng.integers(0, n, n), minlength=n) for _ in range(B if main else B_SIDE)])


def model(df, y, cols, label, seed, strat="patent_no", show=True, main=False):
    m = CL(df, y, cols, strat)
    beta = m.fit()
    with ProcessPoolExecutor(WORKERS, mp_context=multiprocessing.get_context("fork")) as ex:
        draws = np.concatenate(list(ex.map(_chunk, [(m, c, beta) for c in np.array_split(counts(seed, main), WORKERS)])))
    if show:
        print(f"\n{label}{' [main]' if main else ''}: {m.units} units ({m.cases} cases) on {m.patents} patents with both outcomes")
        for c, b_, d in zip(cols, beta, draws.T, strict=True):
            lo, hi = np.percentile(d, [2.5, 97.5])
            print(f"  {c:20s} OR {np.exp(b_):6.2f}  [{np.exp(lo):.2f}, {np.exp(hi):.2f}]  "
                  f"(beta {b_:+.3f}, p {pval(d):.4f})")
    return dict(zip(cols, beta, strict=True)), {c: draws[:, i] for i, c in enumerate(cols)}


def pval(d, null=0.0):
    """Two-sided bootstrap p: twice the share of resampled estimates beyond the null."""
    return float(min(1.0, max(2 * min((d <= null).mean(), (d >= null).mean()), 1 / len(d))))


def ci(d):
    lo, hi = np.percentile(d, [2.5, 97.5])
    return f"[{lo:+.3f}, {hi:+.3f}]"


def pairs(df, col, y):
    rows, pats = [], []
    for p, g in df.groupby("patent_no"):
        a, b = g.loc[g[y] == 1, col].to_numpy(), g.loc[g[y] == 0, col].to_numpy()
        if len(a) and len(b):
            d = a[:, None] - b[None, :]
            rows.append(((d > 0).sum() + 0.5 * (d == 0).sum(), d.size))
            pats.append(p)
    return np.array(rows, float).reshape(-1, 2), np.searchsorted(PATENTS, pats)


def auc(df, col, y, seed, main=False):
    """Within-patent AUC and its resamples (same patent draws as the models)."""
    wp, where = pairs(df, col, y)
    c = counts(seed, main)[:, where]
    return wp[:, 0].sum() / wp[:, 1].sum(), (c @ wp[:, 0]) / (c @ wp[:, 1])


def show_auc(label, a, d):
    lo, hi = np.percentile(d, [2.5, 97.5])
    print(f"  {label:44s} AUC {a:.3f} [{lo:.3f}, {hi:.3f}]")


pd.set_option("display.width", 250)
P = {}  # Holm family
print(f"Spans: {len(u)} on {u['patent_no'].nunique()} patents; tiers {u['tier'].value_counts().to_dict()}; "
      f"resamples {B} main, {B_SIDE} other")

# ======================================================================
print("\n" + "=" * 70 + "\nT0: closeness and validity exposure, net of length, split by arrow\n" + "=" * 70)
S0 = 1000
t0 = {}
for lab, df, y in [("named vs unflagged", NU, "named"), ("disputed vs agreed", DA, "disp"),
                   ("disputed vs unflagged (the dispersion study's contrast)", DU, "disp")]:
    print(f"\n-- {lab}: within-patent AUC --")
    for c in ["close", "valid", "log_words"]:
        show_auc(c, *auc(df, c, y, S0))
    model(df, y, ["close_z", "log_words"], f"{lab}: closeness + log length", S0)
    model(df, y, ["valid_z", "log_words"], f"{lab}: validity exposure + log length", S0)
    t0[lab] = model(df, y, ["close_z", "valid_z", "log_words"], f"{lab}: JOINT closeness + validity + log length", S0,
                    main=lab == "named vs unflagged")
b, d = t0["named vs unflagged"]
P["T0"] = max(pval(d["close_z"]), pval(d["valid_z"]))
print(f"\nT0 falsifier (either naming OR's interval includes 1): p = {P['T0']:.4f}")
print("\n-- T0 robustness, named vs unflagged, joint model --")
pre = NU[~NU["patent_post_cutoff"].astype(bool)]
model(pre, "named", ["close_z", "valid_z", "log_words"], "pre-cutoff patents only", S0)
kept = NU[NU["recalled_by_memory_probe"] != True]  # noqa: E712
model(kept, "named", ["close_z", "valid_z", "log_words"], "dropping terms the memory probe recalled", S0)
model(NU, "named", ["close_z", "valid_z", "log_words", "log_m", "log_k"], "adding log mentions and log claim uses", S0)
x = pd.read_csv(CSV, dtype={"patent": str}).rename(columns={"patent": "patent_no"})
x["close_z"] = (-x["logit_p_owner_mean"].abs() - u["close"].mean()) / u["close"].std()
x["valid_z"] = (x["logit_p_indefinite_mean"] - u["valid"].mean()) / u["valid"].std()
x["log_words"] = np.log(x["n_words"].clip(lower=1))
x["named"] = x["category"].isin(["disputed", "agreed"]).astype(int)
x["disp"] = (x["category"] == "disputed").astype(int)
model(x, "named", ["close_z", "valid_z", "log_words"], "all 3,138 terms, length of the term as read", S0)
model(x[x["category"] != "unflagged"], "disp", ["close_z", "valid_z", "log_words"],
      "all 3,138 terms, disputed vs agreed", S0)

# ======================================================================
print("\n" + "=" * 70 + "\nT1: centrality proxies as confounders of the mention gradient\n" + "=" * 70)
PROX = ["title_head", "abstract_head", "first_claim_head", "log_indep"]
PROX_SPAN = ["title_span", "abstract_span", "first_claim_span", "log_indep"]
print("\nArrow 1, within-patent OLS (patent means removed), resampling patents:")
for out in ["log_m", "log_k"]:
    cols = PROX + ["log_words"]
    dm = u[[out] + cols + ["patent_no"]].copy()
    dm[[out] + cols] = dm[[out] + cols] - dm.groupby("patent_no")[[out] + cols].transform("mean")
    X, Y = dm[cols].to_numpy(), dm[out].to_numpy()
    beta = np.linalg.lstsq(X, Y, rcond=None)[0]
    idx = np.searchsorted(PATENTS, dm["patent_no"])
    c = counts(11)
    draws = []
    for w in c[:, idx][: min(B, 2000)]:
        sw = np.sqrt(w)
        draws.append(np.linalg.lstsq(X * sw[:, None], Y * sw, rcond=None)[0])
    draws = np.array(draws)
    print(f"  outcome {out}:")
    for k, (cn, b_) in enumerate(zip(cols, beta, strict=True)):
        print(f"    {cn:18s} {b_:+.3f} {ci(draws[:, k])}")
S1 = 1001
b0, d0 = model(DU, "disp", MB + ["log_words"], "mention bands + log length (Task B follow-up 2)", S1, main=True)
b1, d1 = model(DU, "disp", MB + ["log_words"] + PROX, "PRIMARY: mention bands + log length + centrality proxies", S1,
               main=True)
keep = b1["m_15+"] / b0["m_15+"]
share = d1["m_15+"] / d0["m_15+"]
P["T1"] = pval(d1["m_15+"])
print(f"\n  15+ log OR kept: {keep:.2f} {ci(share)}; prediction >= 0.67; "
      f"OR with proxies {np.exp(b1['m_15+']):.2f}, falsifier OR < 2 or interval reaches 1 (p = {P['T1']:.4f})")
model(DU, "disp", MB + ["log_words"] + PROX_SPAN, "span-only proxies", S1)
model(DU, "disp", MB + ["log_words"] + PROX + ["log_k"], "proxies + log claim uses", S1)
model(NU, "named", MB + ["log_words"], "named vs unflagged: mention bands + log length", S1)
model(NU, "named", MB + ["log_words"] + PROX, "named vs unflagged: + proxies", S1)

# ======================================================================
print("\n" + "=" * 70 + "\nT2: where the mentions sit\n" + "=" * 70)
S2 = 1002
ok = u[u["sections_ok"]]
SEC = ["log_m_detail", "log_m_front", "log_m_drawings", "log_words"]
for lab, df, y in [("disputed vs unflagged", ok[ok["tier"] != "agreed"], "disp"), ("named vs unflagged", ok, "named")]:
    b, d = model(df, y, SEC, f"{lab}, patents with a detailed description", S2)
    diff = d["log_m_detail"] - d["log_m_front"]
    print(f"  detail minus front: {b['log_m_detail'] - b['log_m_front']:+.3f} {ci(diff)}; "
          f"share of resamples with front >= detail {(diff <= 0).mean():.3f}")

# ======================================================================
print("\n" + "=" * 70 + "\nT3: lexical vagueness (R1) against closeness\n" + "=" * 70)
S3 = 1003
print("\nMarker shares by tier:")
print(u.groupby("tier")[["m_nonce", "m_func", "m_degree", "marked"]].mean().round(3))
un = DU[DU["marked"] == 0]
a_un, d_un = auc(un, "close", "disp", S3, main=True)
show_auc("closeness, disputed vs unflagged, unmarked spans", a_un, d_un)
show_auc("closeness, disputed vs unflagged, all spans", *auc(DU, "close", "disp", S3))
show_auc("closeness, named vs unflagged, unmarked spans", *auc(NU[NU["marked"] == 0], "close", "named", S3))
show_auc("marked (0/1), disputed vs unflagged", *auc(DU, "marked", "disp", S3))
b0, d0 = model(DU, "disp", ["close_z", "log_words"], "closeness + log length", S3, main=True)
b1, d1 = model(DU, "disp", ["close_z", "log_words", "m_nonce", "m_func", "m_degree"], "PRIMARY: + lexical markers", S3,
               main=True)
keep = b1["close_z"] / b0["close_z"]
P["T3"] = max(pval(d1["close_z"]), pval(d_un, 0.5))
print(f"\n  closeness log OR kept with markers: {keep:.2f} {ci(d1['close_z'] / d0['close_z'])} (prediction >= 0.5); "
      f"AUC among unmarked {a_un:.3f} (prediction >= 0.70); p = {P['T3']:.4f}")
model(NU, "named", ["close_z", "log_words", "m_nonce", "m_func", "m_degree"], "named vs unflagged: + markers", S3)
import re  # noqa: E402

BROAD_N = re.compile(r"\b(means|module|unit|mechanism|element|device|component|circuitry|logic|configured to|"
                     r"operable to|adapted to|engine|system for)\b")
BROAD_D = re.compile(r"\b(substantially|about|approximately|generally|relatively|sufficient\w*|near\w*|close\w*|"
                     r"significant\w*|essentially)\b")
DU2 = DU.assign(b_nonce=DU["span"].map(lambda t: bool(BROAD_N.search(t))).astype(float),
                b_degree=DU["span"].map(lambda t: bool(BROAD_D.search(t))).astype(float))
model(DU2, "disp", ["close_z", "log_words", "b_nonce", "b_degree"], "Task B's broader marker lists", S3)
show_auc("closeness, unmarked under the broader lists", *auc(DU2[(DU2.b_nonce == 0) & (DU2.b_degree == 0)],
                                                                 "close", "disp", S3))

# ======================================================================
print("\n" + "=" * 70 + "\nT4: two routes to naming, validity and construction disputes\n" + "=" * 70)
S4 = 1004
print("\nDispute type among disputed terms:", u.loc[u["tier"] == "disputed", "dispute_type"].fillna("none")
      .value_counts().to_dict())
print("v1 coder against v2 (disputed terms):", pd.crosstab(u.loc[u["tier"] == "disputed", "dispute_type_v1"].fillna("none"),
                                                          u.loc[u["tier"] == "disputed", "dispute_type"].fillna("none")).to_dict())
SC = ["close_z", "valid_z", "log_m", "linked", "log_words"]
stack = []
for kind in ["validity", "construction"]:
    s = u[(u["tier"] == "unflagged") | (u["dispute_type"] == kind)].copy()
    s["y"] = (s["tier"] == "disputed").astype(int)
    s["stratum"] = s["patent_no"] + "|" + kind
    for c in SC:
        s[f"{c}|{kind[:3]}"] = s[c]
        s[f"{c}|{'con' if kind == 'validity' else 'val'}"] = 0.0
    stack.append(s)
stack = pd.concat(stack)
cols = [f"{c}|val" for c in SC] + [f"{c}|con" for c in SC]
b, d = model(stack, "y", cols, "stacked conditional logit: each type against the patent's unflagged spans", S4,
             strat="stratum", main=True)
iv = d["valid_z|val"] - d["valid_z|con"]
iu = d["close_z|con"] - d["close_z|val"]
print(f"\n  V: validity minus construction {b['valid_z|val'] - b['valid_z|con']:+.3f} {ci(iv)} p {pval(iv):.4f}")
print(f"  U: construction minus validity {b['close_z|con'] - b['close_z|val']:+.3f} {ci(iu)} p {pval(iu):.4f}")
for c in ["log_m", "linked"]:
    dd = d[f"{c}|con"] - d[f"{c}|val"]
    print(f"  {c}: construction minus validity {b[f'{c}|con'] - b[f'{c}|val']:+.3f} {ci(dd)} p {pval(dd):.4f}")
P["T4"] = min(1.0, 2 * min(pval(iv), pval(iu)))
print(f"  T4 falsifier (both interactions include 0): p = {P['T4']:.4f}")
print("\nWithin-patent AUC against unflagged, by dispute type:")
for kind in ["validity", "construction"]:
    s = u[(u["tier"] == "unflagged") | (u["dispute_type"] == kind)]
    for c in ["close", "valid", "log_m", "log_words"]:
        show_auc(f"{kind}: {c}", *auc(s, c, "disp", S4))

# ======================================================================
print("\n" + "=" * 70 + "\nT5: claim uses in asserted and other claims\n" + "=" * 70)
S5 = 1005
print(u.groupby("tier")[["uses_asserted", "uses_other"]].describe().round(1).T)
for lab, df, y in [("disputed vs unflagged", DU, "disp"), ("named vs unflagged", NU, "named")]:
    b, d = model(df, y, ["log_uses_asserted", "log_uses_other", "log_m", "log_words"], lab, S5)
    dd = d["log_uses_asserted"] - d["log_uses_other"]
    print(f"  asserted minus other: {b['log_uses_asserted'] - b['log_uses_other']:+.3f} {ci(dd)} p {pval(dd):.4f}")

# ======================================================================
print("\n" + "=" * 70 + "\nT6: mediation through closeness\n" + "=" * 70)
ELIG = DU[DU["eligible"] == True]  # noqa: E712
t6 = {}
for tag, keep_rows in [("all spans", None), ("dropping recalled terms", "drop")]:
    du = DU if keep_rows is None else DU[DU["recalled_by_memory_probe"] != True]  # noqa: E712
    el = ELIG if keep_rows is None else ELIG[ELIG["recalled_by_memory_probe"] != True]  # noqa: E712
    print(f"\n-- {tag} --")
    b0, d0 = model(du, "disp", MB + ["log_words"], "mention bands + log length", 1006, main=keep_rows is None)
    b1, d1 = model(du, "disp", MB + ["log_words", "close_z"], "+ closeness", 1006, main=keep_rows is None)
    sm = 1 - d1["m_15+"] / d0["m_15+"]
    print(f"  share of the 15+ log OR mediated: {1 - b1['m_15+'] / b0['m_15+']:+.3f} {ci(sm)} p {pval(sm):.4f}")
    c0, e0 = model(el, "disp", ["linked", "log_words"], "explicit link + log length (eligible spans)", 1016,
                   main=keep_rows is None)
    c1, e1 = model(el, "disp", ["linked", "log_words", "close_z"], "+ closeness", 1016, main=keep_rows is None)
    sx = 1 - e1["linked"] / e0["linked"]
    print(f"  share of the link log OR mediated: {1 - c1['linked'] / c0['linked']:+.3f} {ci(sx)} p {pval(sx):.4f}")
    t6[tag] = (sm, sx)
    if keep_rows is None:
        model(du, "disp", MB + ["log_words", "close_z", "valid_z"], "mention bands + closeness + validity", 1006)
sm, sx = t6["all spans"]
P["T6"] = max(pval(sm), pval(sx))
print(f"\n  T6 falsifier (a share's interval includes 0), all spans: p = {P['T6']:.4f}")

# ======================================================================
print("\n" + "=" * 70 + "\nT7: a model-free definition measure\n" + "=" * 70)
S7 = 1007
print("\nShare with a regex definition, by tier:")
print(u.groupby("tier")[["def_regex", "def_strict", "def_adjacent", "linked"]].mean().round(3))
print("Spans with a cue attached to the span itself (post hoc, descriptive):", int(u["def_adjacent"].sum()))
b, d = model(DU, "disp", ["def_regex"] + MB + ["log_words"], "PRIMARY: regex definition + mention bands + log length",
             S7, main=True)
P["T7"] = pval(d["def_regex"])
model(DU, "disp", ["def_strict"] + MB + ["log_words"], "strict regex (no 'means for' / 'means of')", S7)
model(NU, "named", ["def_regex"] + MB + ["log_words"], "named vs unflagged", S7)
model(DA, "disp", ["def_regex"] + MB + ["log_words"], "disputed vs agreed", S7)
model(ELIG, "disp", ["def_regex", "linked", "log_words"], "eligible spans: regex + agents' link + log length", S7)

# ======================================================================
print("\n" + "=" * 70 + "\nHolm, family T0, T1, T3, T4, T6, T7 (alpha 0.05)\n" + "=" * 70)
order = sorted(P, key=P.get)
running = 0.0
for i, k in enumerate(order):
    adj = min(1.0, max(running, P[k] * (len(order) - i)))
    running = adj
    print(f"  {k}: p {P[k]:.4f}  Holm-adjusted {adj:.4f}  {'rejects the null' if adj < 0.05 else 'does not'}")
