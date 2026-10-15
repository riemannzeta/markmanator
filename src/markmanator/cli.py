"""Command-line interface: `markmanator <command>`."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from markmanator import tables as tbl
from markmanator.config import Config, load_config

INPUT_TABLES = ["candidates", "passages", "measurements", "priors", "channel_votes"]


def _read_tables(data_dir: Path) -> dict[str, pd.DataFrame]:
    return {name: tbl.read(name, data_dir) for name in INPUT_TABLES}


def _manifest(config: Config, tables: dict[str, pd.DataFrame], command: str) -> dict:
    m = tables["measurements"]
    return {
        "command": command,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "markmanator_version": version("markmanator"),
        "config_hash": config.hash,
        "config_source": config.source,
        "models": sorted(m["model"].dropna().unique().tolist()),
        "prompt_ids": sorted(m["prompt_id"].dropna().unique().tolist()),
    }


def _write_outputs(out: Path, frames: dict[str, pd.DataFrame], manifest: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, df in frames.items():
        if not df.empty:
            df.to_parquet(out / f"{name}.parquet", index=False)
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")


def _print_aggregate(result) -> None:
    pd.set_option("display.width", 120)
    for s in result.sweeps:
        status = "determined" if s.determinate else "OPEN"
        print(f"\n{s.term_id}  regime={s.regime}  top={s.top}  {status}")
        frame = pd.DataFrame(
            {"probability": np.exp(s.log_posterior).round(3), "win_share": s.win_share.round(3)}
        )
        print(frame.to_string())
        if not s.rivals.empty:
            print(
                s.rivals[["rival", "default_margin", "min_margin"]].round(3).to_string(index=False)
            )


def cmd_config(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    print(f"source: {config.source}\nhash:   {config.hash}\n")
    lam = pd.DataFrame({name: r["lambda"] for name, r in config["regimes"].items()})
    print(lam.to_string())
    return 0


def cmd_check_access(args: argparse.Namespace) -> int:
    from markmanator.ingest.access import probe_sources

    probes = probe_sources(load_config(args.config))
    print(pd.DataFrame([p.__dict__ for p in probes]).to_string(index=False))
    return 0


def cmd_find_pilot(args: argparse.Namespace) -> int:
    from markmanator.ingest.courtlistener import CourtListener
    from markmanator.ingest.pilot import find_pilot
    from markmanator.ingest.uspto import USPTO

    config = load_config(args.config)
    cl = CourtListener(config, args.raw, max_wait=args.max_wait)
    uspto = USPTO(config, args.raw, max_wait=args.max_wait)
    result = find_pilot(cl, uspto, config)
    if not result.cases.empty:
        tbl.write(result.cases, "cases", args.out)
    frames = {"pilot_documents": result.documents, "pilot_patents": result.patents}
    frames["pilot_screen"] = result.screen
    manifest = {
        "command": "find-pilot",
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "markmanator_version": version("markmanator"),
        "config_hash": config.hash,
        "config_source": config.source,
        "courtlistener_requests": cl.api.requests_made,
        "courtlistener_remaining": cl.limiter.remaining(),
        "uspto_requests": uspto.client.requests_made,
        "cases": len(result.cases),
        "target_cases": config["pilot"]["target_cases"],
    }
    _write_outputs(args.out, frames, manifest)
    pd.set_option("display.width", 160)
    print(result.screen.to_string(index=False))
    cols = ["case_id", "case_name", "patent_no", "order_date"]
    if not result.cases.empty:
        print(f"\n{len(result.cases)} pilot case(s):")
        print(result.cases[cols].to_string(index=False))
    print(f"\nCourtListener requests left: {manifest['courtlistener_remaining']}")
    return 0 if len(result.cases) >= config["pilot"]["target_cases"] else 1


def cmd_parse_pilot(args: argparse.Namespace) -> int:
    from markmanator.ingest import constructions as cx
    from markmanator.ingest.courtlistener import CourtListener
    from markmanator.ingest.pilot import construction_filings

    config = load_config(args.config)
    cases = tbl.read("cases", args.data)  # keeps the finder's docket_id and case_name
    known = pd.read_parquet(args.data / "pilot_documents.parquet")
    cl = CourtListener(config, args.raw, max_wait=args.max_wait)
    docs = construction_filings(cl, cases, known)
    docs["path"] = [str(cl.download(p)) for p in docs["filepath_local"]]
    docs.drop(columns="path").to_parquet(args.data / "construction_filings.parquet", index=False)

    out = args.data / "extractions"
    elicitor = None
    if args.elicit:
        from markmanator.scoring.backends import ClaudeElicitor

        elicitor = ClaudeElicitor.from_config(config["scoring"]["elicitation"])
    missing = []
    for (case_id, kind), (prompt, prompt_id) in cx.prepare_prompts(cases, docs).items():
        prompt_path = out / cx._slug(case_id) / f"{kind}.prompt.md"
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_path.write_text(prompt)
        if cx.load_extraction(out, case_id, kind) is not None:
            continue
        if elicitor is None:
            missing.append(str(prompt_path))
            continue
        result = elicitor.ask(prompt, cx.SCHEMAS[kind])
        data = result.data | {"model": result.model, "prompt_id": prompt_id}
        cx.save_extraction(data, kind, out, case_id)

    frames: dict[str, list[pd.DataFrame]] = {"terms": [], "candidates": [], "outcomes": []}
    for case_id in cases["case_id"]:
        statement = cx.load_extraction(out, case_id, "statement") or {"terms": []}
        order = cx.load_extraction(out, case_id, "order")
        for name, df in cx.case_tables(case_id, statement, order).items():
            frames[name].append(df)
    tables = {name: pd.concat(dfs, ignore_index=True) for name, dfs in frames.items()}
    for name, df in tables.items():
        if not df.empty:
            tbl.write(df, name, args.data)
    manifest = {
        "command": "parse-pilot",
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "markmanator_version": version("markmanator"),
        "config_hash": config.hash,
        "config_source": config.source,
        "extractions_missing": missing,
    } | {name: len(df) for name, df in tables.items()}
    (args.data / "parse_run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    t, o = tables["terms"], tables["outcomes"]
    print(
        f"{len(t)} terms ({int(t['disputed'].sum()) if not t.empty else 0} disputed), "
        f"{len(tables['candidates'])} party proposals, {len(o)} rulings matched"
    )
    if missing:
        print(f"{len(missing)} extraction(s) missing; prompts written:")
        print("\n".join(missing))
        return 1
    return 0


def cmd_aggregate(args: argparse.Namespace) -> int:
    from markmanator.aggregate import aggregate

    config = load_config(args.config)
    tables = _read_tables(args.data)
    result = aggregate(tables, config, args.regime or None)
    _write_outputs(
        args.out or args.data / "aggregate",
        {"posteriors": result.posteriors, "rivals": result.rivals, "win_share": result.win_share},
        _manifest(config, tables, "aggregate"),
    )
    _print_aggregate(result)
    return 0


def cmd_diagnose(args: argparse.Namespace) -> int:
    from markmanator.diagnostics import diagnose

    config = load_config(args.config)
    tables = _read_tables(args.data)
    report = diagnose(tables, config, args.regime)
    frames = {k: v for k, v in report.items() if isinstance(v, pd.DataFrame)}
    if "loops" in frames and not frames["loops"].empty:
        frames["loops"] = frames["loops"].assign(loop=frames["loops"]["loop"].map("|".join))
    manifest = _manifest(config, tables, "diagnose") | {
        "paraphrase_gate": report["paraphrase_gate"]
    }
    _write_outputs(args.out or args.data / "diagnostics", frames, manifest)
    _print_diagnostics(report)
    return 0


def _print_diagnostics(report: dict) -> None:
    pairs = report["pair_dispersion"]
    print("Pair dispersion (λ-free total log B across agents):")
    print(
        pairs[["term_id", "cand_a", "cand_b", "n_agents", "mean", "sd", "flag"]]
        .round(3)
        .to_string(index=False)
    )
    print("\nParaphrase stability:")
    print(report["paraphrase"].round(3).to_string(index=False))
    print(f"\nPhase 3 paraphrase gate: {report['paraphrase_gate']}")
    if not report["loops"].empty:
        print("\nLoop coherence:")
        print(report["loops"].round(3).to_string(index=False))
    if not report["channel_agreement"].empty:
        flagged = report["channel_agreement"].query("flag")
        print(f"\nChannel disagreement: {len(flagged)} passage(s) flagged")
        if not flagged.empty:
            print(flagged.round(3).to_string(index=False))
    print("\nSignal-to-noise:")
    print(report["snr"].round(3).to_string(index=False))


def cmd_demo(args: argparse.Namespace) -> int:
    from markmanator.demo import synthetic_tables

    data = args.out
    for name, df in synthetic_tables().items():
        tbl.write(df, name, data)
    print(f"Synthetic tables written to {data}/ (invented data, no real case).")
    ns = argparse.Namespace(config=args.config, data=data, out=None, regime=[])
    cmd_aggregate(ns)
    print()
    cmd_diagnose(argparse.Namespace(config=args.config, data=data, out=None, regime="phillips"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="markmanator", description=__doc__)
    parser.add_argument("--config", type=Path, help="YAML overlay on the packaged defaults")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("config", help="show the configuration hash and λ tables").set_defaults(
        func=cmd_config
    )
    sub.add_parser("check-access", help="probe data sources and credentials").set_defaults(
        func=cmd_check_access
    )

    p = sub.add_parser(
        "find-pilot", help="find pilot cases with a free statement, order, and patent text"
    )
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot"))
    p.add_argument(
        "--max-wait", type=float, default=900.0, help="longest pause for rate limits, seconds"
    )
    p.set_defaults(func=cmd_find_pilot)

    p = sub.add_parser(
        "parse-pilot", help="extract terms, proposals, and rulings for the pilot cases"
    )
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--data", type=Path, default=Path("data/pilot"))
    p.add_argument("--max-wait", type=float, default=900.0)
    p.add_argument(
        "--elicit",
        action="store_true",
        help="ask Claude for missing extractions (needs ANTHROPIC_API_KEY)",
    )
    p.set_defaults(func=cmd_parse_pilot)

    p = sub.add_parser("aggregate", help="posteriors and λ sweep from stored tables")
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path)
    p.add_argument("--regime", action="append", help="repeatable; default: every regime")
    p.set_defaults(func=cmd_aggregate)

    p = sub.add_parser(
        "diagnose", help="dispersion, paraphrase, loop, channel, and SNR diagnostics"
    )
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path)
    p.add_argument("--regime", default="phillips")
    p.set_defaults(func=cmd_diagnose)

    p = sub.add_parser("demo", help="run the pipeline on a synthetic term")
    p.add_argument("--out", type=Path, default=Path("data/demo"))
    p.set_defaults(func=cmd_demo)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
