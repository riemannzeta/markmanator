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

_ARTICLE = re.compile(r"^(a|an|the|said|each|one or more)\s+")
# The detector reads noun terms. A chart row may instead dispute a clause, a
# step order, or a means-plus-function limitation, whose literal count in the
# spec is zero whatever words the spec uses.
MAX_WORDS = 5


def _phrases(term: str) -> list[str]:
    """The term's phrases: a chart row may join several with " / " or ";"."""
    term = re.sub(r"[\"“”‘’\[\]…]", " ", term or "")
    parts = re.split(r"\s+/\s+|;\s*|/", term)
    out = []
    for part in parts:
        part = " ".join(part.lower().split())
        while _ARTICLE.match(part):
            part = _ARTICLE.sub("", part, count=1)
        if part:
            out.append(part)
    return out


def eligible(term: str) -> bool:
    """A short noun term the spec could name in other words."""
    phrases = _phrases(term)
    return bool(phrases) and all(
        len(p.split()) <= MAX_WORDS and not re.match(r"(means|step) for\b", p) for p in phrases
    )


def _stem(word: str) -> str:
    return re.sub(r"(es|s)$", "", word) if len(word) > 3 else word


def same_words(spec_term: str, phrases: list[str]) -> bool:
    """The spec term reuses a claim phrase's words, or abbreviates it.

    "saturation threshold" for "saturation threshold value", or "sc" for
    "session controller", is the claim's own vocabulary, not a different word.
    """
    words = {_stem(w) for w in re.findall(r"[a-z0-9]+", spec_term.lower())}
    for p in phrases:
        claim = re.findall(r"[a-z0-9]+", p)
        mine = {_stem(w) for w in claim}
        if words and (words <= mine or mine <= words):
            return True
        initials = "".join(w[0] for w in claim if w)
        if spec_term.lower().replace(".", "").strip() == initials and len(initials) > 1:
            return True
    return False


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
    frequent in the spec; a spec term made of the claim term's own words, or
    its initials, does not count. Only short noun terms (`eligible`) are
    flagged. A missing claim term counts as one occurrence, so a
    parallel term must appear `ratio` times to flag it.
    """
    claim_count = sum(count_phrase(p, spec_text) for p in _phrases(term_text))
    named = Counter(
        s.lower().strip() for r in reports for s in r.get("spec_terms", []) if s.strip()
    )
    own = _phrases(term_text)
    candidates = [
        (n, count_phrase(s, spec_text), s) for s, n in named.items() if not same_words(s, own)
    ]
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
        "eligible": eligible(term_text),
        "mismatch_flag": eligible(term_text)
        and bool(parallel)
        and parallel_count >= ratio * max(claim_count, 1),
    }
