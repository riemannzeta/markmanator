"""Doctrinal regimes: default λ vectors and their admissible regions.

A regime chooses a table of weights, one per channel, and a set of ordinal
constraints. Precedent fixes orderings more firmly than numbers, so the
sensitivity sweep ranges over every λ vector that satisfies the constraints.

Tied channels ("~") share one value, so the admissible region is a polytope
over the tie groups: each group lies in [0, lambda_max] unless pinned ("=")
to a number, and each ">" constraint orders two groups.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np

from markmanator.config import Config


@dataclass(frozen=True)
class Regime:
    name: str
    channels: tuple[str, ...]
    default: np.ndarray  # λ per channel, in `channels` order
    groups: tuple[tuple[str, ...], ...]  # tie groups partitioning the channels
    orderings: tuple[tuple[int, int], ...]  # (i, j): group i > group j
    lambda_max: float
    prior_source: str
    prior_fallback: str | None
    pinned: dict[int, float] = field(default_factory=dict)  # group index → fixed value

    @classmethod
    def from_config(cls, config: Config, name: str) -> Regime:
        spec = config.regime(name)
        constraints = spec.get("constraints", [])
        channels = tuple(config.channels)
        default = np.array([float(spec["lambda"][c]) for c in channels])

        parent = {c: c for c in channels}

        def find(x: str) -> str:
            while parent[x] != x:
                x = parent[x]
            return x

        for left, op, right in constraints:
            if op == "~":
                parent[find(left)] = find(right)
        members: dict[str, list[str]] = {}
        for c in channels:
            members.setdefault(find(c), []).append(c)
        groups = tuple(tuple(m) for m in members.values())
        group_of = {c: i for i, g in enumerate(groups) for c in g}

        orderings = tuple(
            (group_of[left], group_of[right]) for left, op, right in constraints if op == ">"
        )
        for i, j in orderings:
            if i == j:
                raise ValueError(f"regime {name}: '>' orders a tie group against itself")
        pinned: dict[int, float] = {}
        for left, op, right in constraints:
            if op == "=":
                g = group_of[left]
                if g in pinned and pinned[g] != float(right):
                    raise ValueError(f"regime {name}: conflicting pins on {left}")
                pinned[g] = float(right)

        regime = cls(
            name=name,
            channels=channels,
            default=default,
            groups=groups,
            orderings=orderings,
            lambda_max=float(config["sweep"]["lambda_max"]),
            prior_source=spec.get("prior_source", "ordinary"),
            prior_fallback=spec.get("prior_fallback"),
            pinned=pinned,
        )
        if not regime.admissible(default):
            raise ValueError(f"regime {name}: default λ violates its own constraints")
        return regime

    @property
    def expand(self) -> np.ndarray:
        """Matrix E with λ = E @ g, mapping group values to channel weights."""
        index = {c: k for k, c in enumerate(self.channels)}
        e = np.zeros((len(self.channels), len(self.groups)))
        for gi, group in enumerate(self.groups):
            for c in group:
                e[index[c], gi] = 1.0
        return e

    @property
    def bounds(self) -> list[tuple[float, float]]:
        """Per-group bounds of the closed admissible region."""
        return [
            (self.pinned[g], self.pinned[g]) if g in self.pinned else (0.0, self.lambda_max)
            for g in range(len(self.groups))
        ]

    def admissible(self, lam: np.ndarray, tol: float = 1e-9) -> bool:
        """Whether a channel-space λ vector lies in the (open) admissible region."""
        index = {c: k for k, c in enumerate(self.channels)}
        values = []
        for group in self.groups:
            v = lam[[index[c] for c in group]]
            if np.ptp(v) > tol:
                return False
            values.append(float(v[0]))
        for g, (lo, hi) in enumerate(self.bounds):
            if not lo - tol <= values[g] <= hi + tol:
                return False
            if g not in self.pinned and values[g] <= 0.0:
                return False
        return all(values[i] > values[j] for i, j in self.orderings)

    def sample(self, n: int, seed: int, max_batches: int = 1000) -> np.ndarray:
        """Uniform samples (channel-space) from the admissible region, by rejection."""
        rng = np.random.default_rng(seed)
        kept: list[np.ndarray] = []
        total = 0
        for _ in range(max_batches):
            g = rng.uniform(0.0, self.lambda_max, size=(max(n, 256), len(self.groups)))
            for gi, value in self.pinned.items():
                g[:, gi] = value
            ok = np.ones(len(g), dtype=bool)
            for i, j in self.orderings:
                ok &= g[:, i] > g[:, j]
            kept.append(g[ok])
            total += int(ok.sum())
            if total >= n:
                break
        else:
            raise RuntimeError(f"regime {self.name}: sampler accepted only {total} of {n}")
        return np.vstack(kept)[:n] @ self.expand.T


def lambda_vector_id(lam: np.ndarray) -> str:
    """Stable identifier for a λ vector, rounded to 1e-9."""
    text = ",".join(f"{x:.9f}" for x in lam)
    return hashlib.sha256(text.encode()).hexdigest()[:12]
