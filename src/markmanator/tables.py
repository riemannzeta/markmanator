"""Core tables from the project plan, stored as Parquet.

Each pipeline stage writes its tables to disk so later stages rerun without
re-querying models. Columns follow the plan's "Core tables" section; a few
columns marked below extend it where the pipeline needs them.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

SCHEMAS: dict[str, dict[str, str]] = {
    "cases": {
        "case_id": "string",
        "court": "string",
        "judge": "string",
        "filing_date": "string",
        "patent_no": "string",
        "cpc_classes": "string",
        "phillips_era": "boolean",
    },
    "terms": {
        "term_id": "string",
        "case_id": "string",
        "claim_text": "string",
        "disputed": "boolean",
        "agreed_construction": "string",
        "mismatch_flag": "boolean",
        "parallel_spec_term": "string",
    },
    "candidates": {
        "cand_id": "string",
        "term_id": "string",
        "text": "string",
        "source": "string",
        "axis": "string",
        "cluster_id": "string",
    },
    "passages": {
        "passage_id": "string",
        "patent_no": "string",
        "text": "string",
        "channel": "string",
        "channel_agreement": "float64",
        "section": "string",  # spec heading the passage falls under (extends the plan)
    },
    # One row per agent's vote on a passage's channel (extends the plan).
    "channel_votes": {
        "passage_id": "string",
        "agent_id": "string",
        "channel": "string",
    },
    "measurements": {
        "meas_id": "string",
        "term_id": "string",
        "cand_a": "string",
        "cand_b": "string",
        "passage_id": "string",
        "agent_id": "string",
        "model_family": "string",
        "model": "string",  # model that served the request (extends the plan)
        "prompt_id": "string",
        "paraphrase_id": "string",
        "synonym_branch": "string",
        "p_same": "float64",
        "log_bf": "float64",
    },
    "priors": {
        "term_id": "string",
        "cand_id": "string",
        "agent_id": "string",
        "log_prior": "float64",
        "prior_source": "string",
    },
    "posteriors": {
        "term_id": "string",
        "cand_id": "string",
        "regime": "string",
        "lambda_vector_id": "string",
        "prior_source": "string",
        "log_odds": "float64",
        "probability": "float64",
        "determinate_flag": "boolean",
        "config_hash": "string",
    },
    "outcomes": {
        "term_id": "string",
        "district_construction": "string",
        "cafc_construction": "string",
        "final_cand_id": "string",
        "equivalence_score": "float64",
    },
}

# Paraphrase and synonym-branch values for the canonical measurement.
BASE_PARAPHRASE = "base"
NO_BRANCH = "none"


def empty(table: str) -> pd.DataFrame:
    schema = SCHEMAS[table]
    return pd.DataFrame({col: pd.Series(dtype=dtype) for col, dtype in schema.items()})


def conform(df: pd.DataFrame, table: str) -> pd.DataFrame:
    """Check required columns and coerce dtypes; extra columns are kept."""
    schema = SCHEMAS[table]
    missing = [col for col in schema if col not in df.columns]
    if missing:
        raise ValueError(f"{table}: missing columns {missing}")
    return df.astype(schema)


def write(df: pd.DataFrame, table: str, data_dir: str | Path) -> Path:
    path = Path(data_dir) / f"{table}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    conform(df, table).to_parquet(path, index=False)
    return path


def read(table: str, data_dir: str | Path) -> pd.DataFrame:
    path = Path(data_dir) / f"{table}.parquet"
    if not path.exists():
        return empty(table)
    return conform(pd.read_parquet(path), table)
