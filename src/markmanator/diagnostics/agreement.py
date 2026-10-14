"""Channel disagreement: how often agents assign a passage to different channels.

A passage some agents call a definition and others an embodiment can swing
the result, since the regimes weight those channels very differently.
"""

from __future__ import annotations

import pandas as pd


def channel_agreement(votes: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Majority channel, agreement share, and flag per passage.

    Ties go to the alphabetically first channel, so results are deterministic;
    a tie is always flagged, since agreement is then at most one half.
    """
    threshold = config["diagnostics"]["channel_disagreement_share"]
    counts = votes.groupby(["passage_id", "channel"]).size().rename("n").reset_index()
    counts = counts.sort_values(["passage_id", "n", "channel"], ascending=[True, False, True])
    top = counts.groupby("passage_id").head(1).set_index("passage_id")
    total = counts.groupby("passage_id")["n"].sum()
    out = pd.DataFrame(
        {
            "channel": top["channel"],
            "n_votes": total,
            "channel_agreement": top["n"] / total,
        }
    )
    out["flag"] = (1.0 - out["channel_agreement"]) > threshold
    return out.reset_index()
