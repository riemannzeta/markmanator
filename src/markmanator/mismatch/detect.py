"""Stage 4: flag claim terms the specification describes in other words.

When the claims use one term and the spec consistently uses another, the
spec speaks to the claim term only through a hidden judgment that the two
are the same. The detector counts the claim term's literal occurrences in
the spec, counts the parallel terms the generating agents named, and flags
the term when a parallel term occurs far more often (default 5:1).
"""

from __future__ import annotations

import re
from collections import Counter


def _phrases(term: str) -> list[str]:
    """The term's phrases: a chart row may join several with " / " or " and "."""
    term = re.sub(r"[\"“”‘’]", "", term or "")
    parts = re.split(r"\s+/\s+|;\s*", term)
    return [p.strip().lower() for p in parts if p.strip()]


def count_phrase(phrase: str, text: str) -> int:
    """Whole-word occurrences, allowing a plural on the last word."""
    words = [re.escape(w) for w in phrase.split()]
    if not words:
        return 0
    words[-1] += r"(?:s|es)?"
    pattern = r"\b" + r"\s+".join(words) + r"\b"
    return len(re.findall(pattern, text.lower()))


def detect(
    term_id: str,
    term_text: str,
    spec_text: str,
    reports: list[dict],
    ratio: float,
) -> dict:
    """One term's mismatch row from the spec text and the agents' spec_terms reports.

    The parallel term is the one most agents named, ties going to the more
    frequent in the spec. A missing claim term counts as one occurrence, so a
    parallel term must appear `ratio` times to flag it.
    """
    claim_count = sum(count_phrase(p, spec_text) for p in _phrases(term_text))
    named = Counter(
        s.lower().strip() for r in reports for s in r.get("spec_terms", []) if s.strip()
    )
    own = {p for p in _phrases(term_text)}
    candidates = [(n, count_phrase(s, spec_text), s) for s, n in named.items() if s not in own]
    candidates.sort(key=lambda x: (-x[0], -x[1], x[2]))
    parallel, parallel_count, votes = (
        (candidates[0][2], candidates[0][1], candidates[0][0]) if candidates else ("", 0, 0)
    )
    linked = [r for r in reports if r.get("explicit_link")]
    return {
        "term_id": term_id,
        "claim_term_count": claim_count,
        "parallel_spec_term": parallel,
        "parallel_count": parallel_count,
        "parallel_votes": votes,
        "agents": len(reports),
        "explicit_link_votes": len(linked),
        "mismatch_flag": bool(parallel) and parallel_count >= ratio * max(claim_count, 1),
    }
