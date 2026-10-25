"""D3 power: how many fresh patents each prediction needs.

Usage: python d3_power.py MEASURES_PARQUET EXPORT_CSV ABSENT_SCRIPT
Reuses stage0.py's data preparation and conditional logit. No model time.

For each prediction, the development fit on the 211 pre-cutoff patents gives the
coefficients. Each simulated study draws n patents with replacement from those
211, keeps each patent's units and their covariates, and draws new outcomes
from a logit with that patent's own intercept (set so the expected number of
cases matches the patent's observed count) and the development coefficients,
scaled by 1 (the effect as seen) or 0.5 (half of it, since development effects
on data the agents may know can run high). The conditional logit is refit, and
the study passes when the coefficient's one-sided Wald bound at level alpha
clears 0. alpha is 0.05/3 for the primary family (Bonferroni, which Holm can
only beat) and 0.05 for secondary predictions. R studies per cell, one process per core.
"""

import os
import sys

import numpy as np
import pandas as pd

R = int(os.environ.get("REPS", 300))
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stage0.py")).read()
exec(src[: src.index('pd.set_option("display.width", 250)')])  # u, CL, DU, NU, DA, MB, ...

pre = u[~u["patent_post_cutoff"].astype(bool)].copy()
pre["nonce"] = pre["m_nonce"]
Z = {"primary": 2.128, "secondary": 1.645}  # one-sided normal quantiles at 0.05/3 and 0.05


def hessian_se(m, beta, h=1e-4):
    def grad(b):
        return m.ll(b)[1].sum(0)

    H = np.column_stack([(grad(beta + h * e) - grad(beta - h * e)) / (2 * h) for e in np.eye(len(beta))])
    try:
        return np.sqrt(np.clip(np.diag(np.linalg.inv(-H)), 0, None))
    except np.linalg.LinAlgError:
        return np.full(len(beta), np.inf)


def intercepts(eta, k):
    """Intercept a with sum(sigmoid(a + eta)) = k, by bisection."""
    lo, hi = -30.0, 30.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if (1 / (1 + np.exp(-(mid + eta)))).sum() < k:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def simulate(df, y, cols, target, beta, n, scale, rng, level, strat="patent_no"):
    """Share of R simulated studies of n patents whose bound on `target` clears 0."""
    groups = [g for _, g in df.groupby(strat) if 0 < g[y].sum() < len(g)]
    b = np.array([beta[c] for c in cols]) * scale
    wins, sizes = 0, []
    for _ in range(R):
        picks = rng.integers(0, len(groups), n)
        parts = []
        for j, i in enumerate(picks):
            g = groups[i].copy()
            eta = g[cols].to_numpy(float) @ b
            a = intercepts(eta, g[y].sum())
            g["ysim"] = (rng.random(len(g)) < 1 / (1 + np.exp(-(a + eta)))).astype(int)
            g["sim_stratum"] = f"s{j}"
            parts.append(g)
        sim = pd.concat(parts)
        m = CL(sim, "ysim", cols, strat="sim_stratum")
        if m.S < 3:
            continue
        est = m.fit()
        se = hessian_se(m, est)
        k = cols.index(target)
        wins += est[k] - Z[level] * se[k] > 0
        sizes.append(m.cases)
    return wins / R, np.median(sizes)


def fit(df, y, cols, strat="patent_no"):
    m = CL(df, y, cols, strat=strat)
    return dict(zip(cols, m.fit(), strict=True))


NUpre = pre
DApre = pre[pre["tier"].isin(["disputed", "agreed"])]
tests = [
    # name, level, frame, outcome, columns, target
    ("P1 closeness, naming", "primary", NUpre, "named", ["close_z", "valid_z", "log_words"], "close_z"),
    ("P2 validity exposure, naming", "primary", NUpre, "named", ["close_z", "valid_z", "log_words"], "valid_z"),
    ("P3 15+ mentions, naming", "primary", NUpre, "named", MB + ["log_words", "log_k"], "m_15+"),
    ("P4 absence, naming (sign flipped)", "secondary", NUpre.assign(present=1 - NUpre["absent_exact"]), "named",
     ["present", "log_words"], "present"),
    ("P7 closeness, disputed vs agreed", "secondary", DApre, "disp", ["close_z", "valid_z", "log_words"], "close_z"),
    ("P8 nonce word, naming, net of length", "secondary", NUpre, "named", ["nonce", "log_words"], "nonce"),
    ("P8b nonce word, naming, net of both scores", "secondary", NUpre, "named",
     ["nonce", "close_z", "valid_z", "log_words"], "nonce"),
]

# P5: the stacked dispute-type model; both interactions must clear 0.
SC = ["close_z", "valid_z", "log_m", "linked", "log_words"]
stack = []
for kind in ["validity", "construction"]:
    s = pre[(pre["tier"] == "unflagged") | (pre["dispute_type"] == kind)].copy()
    s["y"] = (s["tier"] == "disputed").astype(int)
    s["stratum"] = s["patent_no"] + "|" + kind
    for c in SC:
        s[f"{c}|{kind[:3]}"] = s[c]
        s[f"{c}|{'con' if kind == 'validity' else 'val'}"] = 0.0
    stack.append(s)
stack = pd.concat(stack)
P5COLS = [f"{c}|val" for c in SC] + [f"{c}|con" for c in SC]
P5BETA = fit(stack, "y", P5COLS, strat="stratum")
pat_groups = {p: g for p, g in stack.groupby("patent_no")}
pats = list(pat_groups)


def simulate_p5(n, scale, rng):
    """Share of R simulated studies in which both dispute-type interactions clear 0."""
    b = np.array([P5BETA[c] for c in P5COLS]) * scale
    wins = 0
    for _ in range(R):
        parts = []
        for j, i in enumerate(rng.integers(0, len(pats), n)):
            for kind, g in pat_groups[pats[i]].groupby("stratum"):
                if not 0 < g["y"].sum() < len(g):
                    continue
                g = g.copy()
                eta = g[P5COLS].to_numpy(float) @ b
                a = intercepts(eta, g["y"].sum())
                g["ysim"] = (rng.random(len(g)) < 1 / (1 + np.exp(-(a + eta)))).astype(int)
                g["sim_stratum"] = f"s{j}|{kind}"
                parts.append(g)
        m = CL(pd.concat(parts), "ysim", P5COLS, strat="sim_stratum")
        est = m.fit()

        def grad(bb, m=m):
            return m.ll(bb)[1].sum(0)

        # A difference's variance needs the covariance, so take the full inverse Hessian.
        H = np.column_stack([(grad(est + 1e-4 * e) - grad(est - 1e-4 * e)) / 2e-4 for e in np.eye(len(est))])
        try:
            V = np.linalg.inv(-H)
        except np.linalg.LinAlgError:
            continue
        ok = True
        for plus, minus in [("valid_z|val", "valid_z|con"), ("close_z|con", "close_z|val")]:
            i1, i2 = P5COLS.index(plus), P5COLS.index(minus)
            sd = np.sqrt(max(V[i1, i1] + V[i2, i2] - 2 * V[i1, i2], 0))
            ok &= est[i1] - est[i2] - Z["secondary"] * sd > 0
        wins += ok
    return wins / R, np.nan


BETAS = [fit(df, y, cols) for _, _, df, y, cols, _ in tests]
P5NAME = "P5 dispute type, both interactions"
CELLS = [(t, n, scale) for t in range(len(tests) + 1) for n in [25, 40, 60, 100] for scale in [1.0, 0.5]]


def run(cell):
    t, n, scale = cell
    rng = np.random.default_rng([20261025, t, n, int(scale * 10)])
    if t == len(tests):
        return (P5NAME, "secondary", n, scale, *simulate_p5(n, scale, rng))
    name, level, df, y, cols, target = tests[t]
    return (name, level, n, scale, *simulate(df, y, cols, target, BETAS[t], n, scale, rng, level))


if __name__ == "__main__":
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    print(f"Pre-cutoff patents: {pre['patent_no'].nunique()}; {R} simulated studies per cell")
    print("\nDevelopment coefficients (log odds ratio) on the pre-cutoff patents:")
    for (name, *_, target), beta in zip(tests, BETAS, strict=True):
        print(f"  {name:45s} {target} {beta[target]:+.3f} (OR {np.exp(beta[target]):.2f})")
    print(f"  {P5NAME:45s} V val-con {P5BETA['valid_z|val'] - P5BETA['valid_z|con']:+.3f}, "
          f"U con-val {P5BETA['close_z|con'] - P5BETA['close_z|val']:+.3f}")
    rows = []
    ctx = multiprocessing.get_context("fork")
    with ProcessPoolExecutor(os.cpu_count() or 1, mp_context=ctx) as pool:
        for name, level, n, scale, power, cases in pool.map(run, CELLS):
            rows.append({"prediction": name, "level": level, "patents": n, "effect": scale, "power": power,
                         "median cases": cases})
            print(f"  {name:45s} n={n:3d} effect x{scale:.1f}: power {power:.2f} (median {cases:.0f} cases)",
                  flush=True)
    out = pd.DataFrame(rows)
    print("\nPower by prediction, patents and effect size:")
    print(out.pivot_table(index=["prediction", "effect"], columns="patents", values="power").round(2).to_string())
    out.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "d3_power.csv"), index=False)
