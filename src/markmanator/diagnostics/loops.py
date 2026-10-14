"""Loop coherence: log odds around every three-construction loop should sum to zero.

    loop(a, b, c) = log B(a, b) + log B(b, c) + log B(c, a)

Loops that fail to close have three likely sources, which the table helps
separate: pairs measured on different evidence (`same_passages` false);
agents individually incoherent (low `agent_coherent_share`); or coherent
agents whose majority votes cycle (`majority_cycle` true with a high
coherent share), which is Condorcet-style aggregation rather than
measurement error.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd

from markmanator.diagnostics.dispersion import agent_totals, base_measurements


def _edge(table: dict[tuple[str, str], float], a: str, b: str) -> float:
    if (a, b) in table:
        return table[(a, b)]
    if (b, a) in table:
        return -table[(b, a)]
    return np.nan


def loop_coherence(measurements: pd.DataFrame, config: dict) -> pd.DataFrame:
    threshold = config["diagnostics"]["loop_coherence_abs_sum"]
    m = base_measurements(measurements)
    passages_by_pair = m.groupby(["term_id", "cand_a", "cand_b"])["passage_id"].agg(frozenset)
    totals = agent_totals(measurements)
    rows = []
    for term_id, g in totals.groupby("term_id"):
        mean_totals = g.groupby(["cand_a", "cand_b"])["log_bf"].mean().to_dict()
        by_agent = {
            agent: ag.set_index(["cand_a", "cand_b"])["log_bf"].to_dict()
            for agent, ag in g.groupby("agent_id")
        }
        cands = sorted(set(g["cand_a"]) | set(g["cand_b"]))
        for a, b, c in combinations(cands, 3):
            loop = _edge(mean_totals, a, b) + _edge(mean_totals, b, c) + _edge(mean_totals, c, a)
            if np.isnan(loop):
                continue
            agent_loops = []
            votes = {(a, b): 0, (b, c): 0, (c, a): 0}
            for t in by_agent.values():
                edges = {k: _edge(t, *k) for k in votes}
                if any(np.isnan(v) for v in edges.values()):
                    continue
                agent_loops.append(sum(edges.values()))
                for k, v in edges.items():
                    votes[k] += int(np.sign(v))
            signs = {np.sign(v) for v in votes.values()}
            pair_passages = [
                passages_by_pair.get((term_id, *sorted(k)), frozenset()) for k in votes
            ]
            rows.append(
                {
                    "term_id": term_id,
                    "loop": (a, b, c),
                    "sum": loop,
                    "flag": abs(loop) > threshold,
                    "n_agents": len(agent_loops),
                    "agent_coherent_share": (
                        float(np.mean(np.abs(agent_loops) <= threshold)) if agent_loops else np.nan
                    ),
                    "majority_cycle": len(signs) == 1 and 0 not in signs,
                    "same_passages": len(set(pair_passages)) == 1,
                }
            )
    return pd.DataFrame(rows)
