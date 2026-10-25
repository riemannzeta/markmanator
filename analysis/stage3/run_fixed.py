"""D3, change 9: run a fixed development script on one arm, changing only its sets and its output.

Usage: python run_fixed.py SCRIPT ARM [ARGS ...]
SCRIPT is a path under analysis/d3_fixed/ (for example absent/absent_terms.py);
ARM is stage3a or stage3b, or extension for the self-check on development
data. The script's digest must match d3_fixed/SHA256SUMS.
Each edit below replaces the script's list of development sets with the arm
alone, and each cut drops the development analysis that follows the measures
(models, bootstraps and samples that print development results), keeping the
lines that build and write the measures. Every edit and cut must match the
script's text exactly once, or nothing runs. ARGS go to the script as its
sys.argv[1:].
"""

import hashlib
import sys
from pathlib import Path

FIXED = Path(__file__).resolve().parent.parent / "d3_fixed"
SCRIPT, ARM, ARGS = sys.argv[1], sys.argv[2], sys.argv[3:]
assert ARM in ("stage3a", "stage3b", "extension"), ARM  # extension: the self-check on development data

# script: (edits as (old, new), cuts as (start, resume)); a cut drops [start, resume).
RULES = {
    "absent/absent_terms.py": (
        [
            (
                'SETS = {\n    "pilot": D / "pilot" / "rebuild_plain",\n    "heldout": D / "heldout" / "scoring",\n'
                '    "extension": D / "extension" / "plan",\n}',
                f'SETS = {{"{ARM}": D / "{ARM}" / "plan"}}',
            )
        ],
        [("# ---- Conditional logistic regression", 'keep = ["term_id", "patent_no", "district"')],
    ),
    "absent/followups.py": (
        [],
        [('pd.set_option("display.width", 250)', 'keep = ["term_id", "patent_no", "tier", "span", "span_words"')],
    ),
    "absent/mismatch_analysis.py": (
        [],
        [('pd.set_option("display.width", 250)', 'u[["unit_id", "patent_no", "tier", "span", "eligible"')],
    ),
    "causal/heads.py": ([], []),
    "causal/stage0_measures.py": (
        [
            ('SETS = ["pilot", "heldout", "extension"]', f'SETS = ["{ARM}"]'),
            (
                'for s, p in [("pilot", "rebuild_plain"), ("heldout", "scoring"), ("extension", "plan")]])',
                f'for s, p in [("{ARM}", "plan")]])',
            ),
        ],
        [('pd.set_option("display.width", 250)\nprint("Units:"', None)],
    ),
    "dispersion/combined_analysis.py": (
        [
            (
                'SETS = {\n    "pilot": (D / "pilot", D / "pilot" / "rebuild_plain", D / "pilot" / "contest"),\n'
                '    "heldout": (D / "heldout", D / "heldout" / "scoring", D / "heldout" / "contest"),\n'
                '    "extension": (D / "extension", D / "extension" / "plan", D / "extension" / "contest"),\n}',
                f'SETS = {{"{ARM}": (D / "{ARM}", D / "{ARM}" / "plan", D / "{ARM}" / "contest")}}',
            )
        ],
        [("# ---- Reliability gate ----", "# ---- Per-term export ----")],
    ),
    "dispersion/memory_probe.py": ([], []),
}


def digests():
    out = {}
    for line in (FIXED / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        out[name.removeprefix("./")] = digest
    return out


def prepared(name):
    path = FIXED / name
    text = path.read_text()
    digest = hashlib.sha256(text.encode()).hexdigest()
    if digests().get(name) != digest:
        sys.exit(f"{name}: digest {digest[:12]} does not match SHA256SUMS")
    edits, cuts = RULES[name]
    for old, new in edits:
        if text.count(old) != 1:
            sys.exit(f"{name}: edit target found {text.count(old)} times: {old[:60]!r}")
        text = text.replace(old, new)
    for start, resume in cuts:
        if text.count(start) != 1 or (resume is not None and text.count(resume) != 1):
            sys.exit(f"{name}: cut markers not unique: {start!r}, {resume!r}")
        a = text.index(start)
        b = len(text) if resume is None else text.index(resume)
        if b < a:
            sys.exit(f"{name}: cut ends before it starts")
        text = text[:a] + text[b:]
    return path, text


if __name__ == "__main__":
    path, code = prepared(SCRIPT)
    sys.argv = [str(path), *ARGS]
    sys.path.insert(0, str(path.parent))
    exec(compile(code, str(path), "exec"), {"__name__": "__main__", "__file__": str(path)})
