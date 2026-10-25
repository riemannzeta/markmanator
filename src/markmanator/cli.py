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
    tables = {name: tbl.read(name, data_dir) for name in INPUT_TABLES}
    if (data_dir / "examples.parquet").exists():  # rebuilt scoring (step 3) groups examples
        tables["examples"] = pd.read_parquet(data_dir / "examples.parquet")
    return tables


def _manifest(config: Config, tables: dict[str, pd.DataFrame], command: str) -> dict:
    m = tables["measurements"]
    return {
        "command": command,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "markmanator_version": version("markmanator"),
        "config_hash": config.hash,
        "config_source": config.source,
        "models": sorted(m["model"].dropna().unique().tolist()) if "model" in m else [],
        "prompt_ids": sorted(m["prompt_id"].dropna().unique().tolist()) if "prompt_id" in m else [],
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
    from markmanator.ingest.http import BudgetExhausted
    from markmanator.ingest.pilot import find_pilot
    from markmanator.ingest.uspto import USPTO

    config = load_config(args.config)
    cl = CourtListener(config, args.raw, max_wait=args.max_wait)
    uspto = USPTO(config, args.raw, max_wait=args.max_wait)
    try:
        result = find_pilot(cl, uspto, config, args.section)
    except BudgetExhausted as exc:
        # Every response so far is cached under --raw, so a rerun resumes free.
        print(f"Stopped: {exc}. Rerun once the window reopens; cached requests are free.")
        print(f"CourtListener requests made: {cl.api.requests_made}")
        return 75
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
        "section": args.section,
        "cases": len(result.cases),
        "target_cases": config[args.section]["target_cases"],
    }
    _write_outputs(args.out, frames, manifest)
    pd.set_option("display.width", 160)
    print(result.screen.to_string(index=False))
    cols = ["case_id", "case_name", "patent_no", "order_date"]
    if not result.cases.empty:
        cols += ["test_split"] if "test_split" in result.cases else []
        print(f"\n{len(result.cases)} {args.section} case(s):")
        print(result.cases[cols].to_string(index=False))
    print(f"\nCourtListener requests left: {manifest['courtlistener_remaining']}")
    return 0 if len(result.cases) >= config[args.section]["target_cases"] else 1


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
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(config["scoring"]["elicitation"])
    missing, jobs = [], []
    for (case_id, kind), (prompt, prompt_id) in cx.prepare_prompts(cases, docs).items():
        prompt_path = out / cx._slug(case_id) / f"{kind}.prompt.md"
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_path.write_text(prompt)
        if cx.load_extraction(out, case_id, kind) is not None:
            continue
        if elicitor is None:
            missing.append(str(prompt_path))
            continue

        def job(prompt=prompt, prompt_id=prompt_id, kind=kind, case_id=case_id):
            result = elicitor.ask(prompt, cx.SCHEMAS[kind])
            data = result.data | {"model": result.model, "prompt_id": prompt_id}
            return cx.save_extraction(data, kind, out, case_id)

        jobs.append((f"{kind}|{case_id}", job))
    if jobs:
        from markmanator.scoring.pilot import _run

        _, failed = _run(jobs, args.workers)
        missing += [f["job"] for f in failed]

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


def cmd_score_pilot(args: argparse.Namespace) -> int:
    import logging

    from markmanator.ingest import constructions as cx
    from markmanator.scoring import pilot as sp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    config = load_config(args.config)
    data = args.data
    cases = pd.read_parquet(data / "cases.parquet")
    terms = pd.read_parquet(data / "terms.parquet")
    candidates = pd.read_parquet(data / "candidates.parquet")
    if args.case:
        cases = cases[cases["case_id"].isin(args.case)]
        terms = terms[terms["case_id"].isin(args.case)]

    grants = args.raw / "uspto" / "grants"
    uspto = None

    def grant_path(patent_no: str) -> Path | None:
        nonlocal uspto
        path = grants / f"{patent_no}.xml"
        if path.exists() or args.offline:
            return path if path.exists() else None
        from markmanator.ingest.uspto import USPTO

        uspto = uspto or USPTO(config, args.raw)
        record = uspto.application(patent_no)
        return uspto.grant_xml(record) if record else None

    case_patents = {}
    for case_id in cases["case_id"]:
        found = []
        for kind in ("statement", "order"):
            ex = cx.load_extraction(data / "extractions", case_id, kind) or {}
            for item in ex.get("terms", []) + ex.get("rulings", []):
                found += item.get("patents", [])
        case_patents[case_id] = found
    plan, skipped = sp.plan_terms(terms, candidates, cases, grant_path, case_patents)
    if args.limit:
        plan = plan.groupby("case_id").head(args.limit)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    plan.to_parquet(out / "plan.parquet", index=False)
    skipped.to_parquet(out / "skipped.parquet", index=False)
    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"]
    print(
        f"{len(plan)} terms to score in {plan['case_id'].nunique()} case(s) across "
        f"{plan['patent_no'].nunique()} patent(s); {len(skipped)} passed over"
    )
    if not skipped.empty:
        print(skipped["reason"].str.replace(r" \(.*", "", regex=True).value_counts().to_string())
    print("Requests:", sp.request_count(plan, len(agents)))
    if args.dry_run:
        return 0

    elicitor = None
    if not args.offline:
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
    store = sp.ResponseStore(
        elicitor,
        out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    result = sp.score(
        plan,
        store,
        agents,
        config.data,
        grant_path,
        workers=args.workers,
        prior_floor=elicit_cfg["prior_floor"],
    )
    for name in ["candidates", "passages", "measurements", "priors", "channel_votes"]:
        df = getattr(result, name)
        if not df.empty:
            tbl.write(df, name, out)
    if not result.failures.empty:
        result.failures.to_parquet(out / "failures.parquet", index=False)
    usage = sp.usage_summary(out / "responses")
    manifest = _manifest(config, {"measurements": result.measurements}, "score-pilot") | {
        "terms": len(plan),
        "skipped": len(skipped),
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(result.failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
    if not usage.empty:
        print(usage.to_string())
    if not result.failures.empty:
        print(f"{len(result.failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_paraphrase_pilot(args: argparse.Namespace) -> int:
    import logging
    import shutil

    from markmanator.scoring import pilot as sp
    from markmanator.scoring import stability as st

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    config = load_config(args.config)
    scoring, out = args.scoring, args.out
    plan = pd.read_parquet(scoring / "plan.parquet")
    if args.case:
        plan = plan[plan["case_id"].isin(args.case)]
    if args.limit:
        plan = plan.groupby("case_id").head(args.limit)
    grants = args.raw / "uspto" / "grants"

    def grant_path(patent_no: str) -> Path | None:
        path = grants / f"{patent_no}.xml"
        return path if path.exists() else None

    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"]
    print(
        f"{len(plan)} terms in {plan['case_id'].nunique()} case(s) across "
        f"{plan['patent_no'].nunique()} patent(s)"
    )
    counts = st.request_count(plan, len(agents), args.paraphrases, args.judges, args.replicates)
    print("Requests:", counts)
    if args.dry_run:
        return 0

    elicitor = restater = None
    if not args.offline:
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
        restater = make_elicitor(elicit_cfg | {"effort": args.restate_effort})
    store = sp.ResponseStore(
        elicitor,
        out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    restate_store = sp.ResponseStore(
        restater,
        out / "responses",
        model=elicit_cfg["model"],
        effort=args.restate_effort,
        offline=args.offline,
    )
    result = st.run(
        plan,
        store,
        agents,
        grant_path,
        n_keep=args.paraphrases,
        n_generate=args.generate,
        n_judges=args.judges,
        replicates=args.replicates,
        workers=args.workers,
        restate_store=restate_store,
    )
    out.mkdir(parents=True, exist_ok=True)
    result.restatements.to_parquet(out / "restatements.parquet", index=False)
    result.pairs.to_parquet(out / "paraphrase_pairs.parquet", index=False)
    # The diagnostics read the canonical tables alongside the restated runs.
    base = tbl.read("measurements", scoring)
    base = base[base["term_id"].isin(plan["term_id"])]
    new = result.measurements
    measurements = pd.concat([base, new], ignore_index=True) if not new.empty else base
    tbl.write(measurements, "measurements", out)
    for name in ["candidates", "passages", "priors", "channel_votes"]:
        src = scoring / f"{name}.parquet"
        if src.exists():
            shutil.copyfile(src, out / f"{name}.parquet")
    if not result.failures.empty:
        result.failures.to_parquet(out / "failures.parquet", index=False)
    usage = sp.usage_summary(out / "responses")
    accepted = result.restatements["paraphrase_id"].notna()
    manifest = _manifest(config, {"measurements": measurements}, "paraphrase-pilot") | {
        "terms": len(plan),
        "restatements": len(result.restatements),
        "restatements_accepted": int(result.restatements["accepted"].sum()),
        "restatements_used": int(accepted.sum()),
        "paraphrase_pairs": len(result.pairs),
        "replicates": args.replicates,
        "restate_effort": args.restate_effort,
        "requests_asked": store.asked + restate_store.asked,
        "requests_served_from_disk": store.served + restate_store.served,
        "failures": len(result.failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{int(result.restatements['accepted'].sum())} of {len(result.restatements)} "
        f"restatements accepted by every judge; {len(result.pairs)} restated pairs scored."
    )
    print(
        f"Asked {manifest['requests_asked']} new request(s); "
        f"{manifest['requests_served_from_disk']} served from disk."
    )
    if not usage.empty:
        print(usage.to_string())
    if not result.failures.empty:
        print(f"{len(result.failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def _same_rows(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    """Whether two measurement tables hold the same values, ignoring run labels."""
    cols = ["term_id", "cand_a", "cand_b", "agent_id", "passage_id", "prompt_id", "model", "log_bf"]
    if len(a) != len(b):
        return False
    a, b = (df[cols].sort_values(cols).reset_index(drop=True) for df in (a, b))
    return bool((a.drop(columns="log_bf") == b.drop(columns="log_bf")).all().all()) and bool(
        np.allclose(a["log_bf"], b["log_bf"])
    )


def cmd_backend_check(args: argparse.Namespace) -> int:
    import logging

    from markmanator.scoring import backend_check as bc
    from markmanator.scoring import pilot as sp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"]
    patents = args.patent or bc.DEFAULT_PATENTS
    plan = pd.read_parquet(args.scoring / "plan.parquet")
    plan = plan[plan["patent_no"].isin(patents)]
    if plan.empty:
        print(f"Phase 2 scored no terms of patent(s) {', '.join(patents)}")
        return 2
    grants = args.raw / "uspto" / "grants"

    def grant_path(patent_no: str) -> Path | None:
        path = grants / f"{patent_no}.xml"
        return path if path.exists() else None

    print(
        f"{len(plan)} terms of {plan['patent_no'].nunique()} patent(s); "
        f"{len(plan) * len(agents)} requests"
    )
    # Rebuild Phase 2's rows from its stored answers first: every prompt must be
    # one Phase 2 asked, word for word, before the new backend sees any.
    reference = sp.ResponseStore(
        None,
        args.scoring / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=True,
    )
    rebuilt = bc.score(plan, reference, reference, agents, grant_path, args.workers)
    canonical = tbl.read("measurements", args.scoring)
    canonical = canonical[canonical["term_id"].isin(plan["term_id"])]
    if not rebuilt.failures.empty:
        print(rebuilt.failures.to_string(index=False))
        print("Some prompts differ from Phase 2's, so nothing was asked.")
        return 1
    if not _same_rows(rebuilt.measurements, canonical):
        print("Phase 2's stored answers do not rebuild its measurements, so nothing was asked.")
        return 1
    print("Every prompt matches Phase 2's, and its measurements rebuild exactly.")
    if args.verify:
        return 0

    elicitor = None
    if not args.offline:
        from markmanator.scoring.backends import make_elicitor

        raw_log = {"raw_log": str(args.raw_bodies)} if args.raw_bodies else {}
        elicitor = make_elicitor(elicit_cfg | raw_log)
    store = sp.ResponseStore(
        elicitor,
        args.out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    result = bc.score(plan, store, reference, agents, grant_path, args.workers)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if not result.measurements.empty:
        tbl.write(result.measurements, "measurements", out)
    if not result.failures.empty:
        result.failures.to_parquet(out / "failures.parquet", index=False)
    usage = sp.usage_summary(out / "responses")
    manifest = _manifest(config, {"measurements": result.measurements}, "backend-check") | {
        "backend": elicit_cfg.get("backend", "api"),
        "patents": sorted(plan["patent_no"].unique().tolist()),
        "terms": len(plan),
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(result.failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    if result.answered:
        stability = tbl.read("measurements", args.stability)
        stability = stability[stability["term_id"].isin(plan["term_id"])]
        runs = {pid: g for pid, g in stability.groupby("paraphrase_id") if pid != "base"}
        replicate = runs.pop("replicate-1")
        verdict, table = bc.compare(
            canonical, replicate, result.measurements, result.answered, benchmarks=runs
        )
        table.to_parquet(out / "responses.parquet", index=False)
        manifest["verdict"] = verdict
        print(json.dumps(verdict, indent=2))
    (out / "run.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
    if not result.failures.empty:
        print(f"{len(result.failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0 if manifest.get("verdict", {}).get("passed") else 1


def cmd_prosecution_pilot(args: argparse.Namespace) -> int:
    import logging

    from markmanator.ingest.prosecution import wrapper_documents
    from markmanator.ingest.uspto import USPTO
    from markmanator.scoring import instrument as it
    from markmanator.scoring import pilot as sp
    from markmanator.scoring import prosecution as pr

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"]
    backend = elicit_cfg.get("backend", "api")
    plan = pd.read_parquet(args.scoring / "plan.parquet")
    if args.patent:
        plan = plan[plan["patent_no"].isin(args.patent)]
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    docs_path = out / "documents.parquet"
    if args.offline and docs_path.exists():
        docs = pd.read_parquet(docs_path)
        docs = docs[docs["patent_no"].isin(plan["patent_no"])]
    else:
        uspto = USPTO(config, args.raw)
        frames = [wrapper_documents(uspto, p) for p in sorted(plan["patent_no"].unique())]
        docs = pd.concat([f for f in frames if not f.empty], ignore_index=True)
        docs.to_parquet(docs_path, index=False)
    print(
        f"{len(docs)} file-wrapper papers, {int(docs['pages'].sum())} pages, for "
        f"{docs['patent_no'].nunique()} of {plan['patent_no'].nunique()} patent(s)"
    )
    print(docs.groupby("code")["pages"].agg(["count", "sum"]).to_string())
    if args.dry_run:
        return 0

    elicitor = None
    if not args.offline:
        if backend == "api" and not args.allow_api:
            print("The configured backend is the API, which spends credit; pass --allow-api.")
            return 2
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
        if args.max_requests is not None:
            elicitor = it.Capped(elicitor, args.max_requests)
    store = sp.ResponseStore(
        elicitor,
        out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    reader = elicit_cfg["agents"][0]["agent_id"]
    jobs = [
        (
            f"prosecution|{d.doc_id}",
            lambda d=d: pr.elicit_excerpts(
                store.view("prosecution", reader), d, plan[plan["patent_no"] == d.patent_no]
            ),
        )
        for d in (row for _, row in docs.iterrows())
    ]
    results, failures = sp._run(jobs, args.workers)
    excerpts = (
        pd.concat(dict(sorted(results.items())).values(), ignore_index=True)
        if results
        else pd.DataFrame(columns=["doc_id", "text", "term_ids", "page"])
    )
    passages = pr.prosecution_passages(docs, excerpts)
    excerpts.to_parquet(out / "excerpts.parquet", index=False)
    passages.to_parquet(out / "passages.parquet", index=False)
    usage = sp.usage_summary(out / "responses")
    manifest = _manifest(config, {"measurements": pd.DataFrame()}, "prosecution-pilot") | {
        "backend": backend,
        "documents": len(docs),
        "pages": int(docs["pages"].sum()),
        "passages": len(passages),
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{len(passages)} passages from {excerpts['doc_id'].nunique()} papers; "
        f"asked {store.asked} new request(s), {store.served} served from disk."
    )
    if failures:
        pd.DataFrame(failures).to_parquet(out / "failures.parquet", index=False)
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_ipr_pilot(args: argparse.Namespace) -> int:
    import logging

    from markmanator.ingest.ptab import ipr_documents
    from markmanator.ingest.uspto import USPTO
    from markmanator.scoring import instrument as it
    from markmanator.scoring import pilot as sp
    from markmanator.scoring import prosecution as pr

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"]
    backend = elicit_cfg.get("backend", "api")
    plan = pd.read_parquet(args.scoring / "plan.parquet")
    if args.patent:
        plan = plan[plan["patent_no"].isin(args.patent)]
    # A paper filed on or after the patent's earliest construction order could
    # quote the ruling, so only earlier papers are read.
    cases = pd.read_parquet(args.cases)[["case_id", "order_date"]]
    cutoff = (
        plan[["case_id", "patent_no"]]
        .drop_duplicates()
        .merge(cases, on="case_id")
        .groupby("patent_no")["order_date"]
        .min()
    )
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    docs_path = out / "documents.parquet"
    if args.offline and docs_path.exists():
        docs = pd.read_parquet(docs_path)
        docs = docs[docs["patent_no"].isin(plan["patent_no"])]
    else:
        uspto = USPTO(config, args.raw)
        frames = [
            ipr_documents(uspto, p, before=cutoff.get(p))
            for p in sorted(plan["patent_no"].unique())
        ]
        docs = pd.concat([f for f in frames if not f.empty], ignore_index=True)
        docs.to_parquet(docs_path, index=False)
    print(
        f"{len(docs)} patent-owner IPR papers ({int(docs['scanned'].sum())} scanned), "
        f"{int(docs['pages'].sum())} pages, from {docs['trial_number'].nunique()} trials on "
        f"{docs['patent_no'].nunique()} of {plan['patent_no'].nunique()} patent(s)"
    )
    print(docs.groupby("kind")["pages"].agg(["count", "sum"]).to_string())
    if args.dry_run:
        return 0

    elicitor = None
    if not args.offline:
        if backend == "api" and not args.allow_api:
            print("The configured backend is the API, which spends credit; pass --allow-api.")
            return 2
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
        if args.max_requests is not None:
            elicitor = it.Capped(elicitor, args.max_requests)
    store = sp.ResponseStore(
        elicitor,
        out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    reader = elicit_cfg["agents"][0]["agent_id"]
    jobs = [
        (
            f"ipr|{d.doc_id}",
            lambda d=d: pr.elicit_ipr_excerpts(
                store.view("ipr", reader), d, plan[plan["patent_no"] == d.patent_no]
            ),
        )
        for d in (row for _, row in docs.iterrows())
    ]
    results, failures = sp._run(jobs, args.workers)
    excerpts = (
        pd.concat(dict(sorted(results.items())).values(), ignore_index=True)
        if results
        else pd.DataFrame(columns=["doc_id", "text", "term_ids", "page"])
    )
    passages = pr.ipr_passages(docs, excerpts)
    excerpts.to_parquet(out / "excerpts.parquet", index=False)
    passages.to_parquet(out / "passages.parquet", index=False)
    usage = sp.usage_summary(out / "responses")
    manifest = _manifest(config, {"measurements": pd.DataFrame()}, "ipr-pilot") | {
        "backend": backend,
        "documents": len(docs),
        "pages": int(docs["pages"].sum()),
        "passages": len(passages),
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{len(passages)} passages from {excerpts['doc_id'].nunique()} papers; "
        f"asked {store.asked} new request(s), {store.served} served from disk."
    )
    if failures:
        pd.DataFrame(failures).to_parquet(out / "failures.parquet", index=False)
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_rebuild_pilot(args: argparse.Namespace) -> int:
    import logging

    from markmanator.scoring import instrument as it
    from markmanator.scoring import pilot as sp
    from markmanator.scoring import rebuild as rb

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    if "rebuild" not in config.data:
        print("Pass --config configs/rebuild.yaml: it sets the rebuild's agents and backend.")
        return 2
    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"]
    backend = elicit_cfg.get("backend", "api")
    plan = pd.read_parquet(args.scoring / "plan.parquet")
    if args.patent:
        plan = plan[plan["patent_no"].isin(args.patent)]
    if args.term:
        plan = plan[plan["term_id"].isin(args.term)]
    grants = args.raw / "uspto" / "grants"

    def grant_path(patent_no: str) -> Path | None:
        path = grants / f"{patent_no}.xml"
        return path if path.exists() else None

    prosecution = (
        pd.concat([pd.read_parquet(p) for p in args.prosecution], ignore_index=True)
        if args.prosecution
        else None
    )
    roster = rb.rosters(
        rb.patent_passages(plan, grant_path, prosecution), agents, config["rebuild"]
    )
    counts = {p: len(a) for p, a in roster.items()}
    print(
        f"{len(plan)} terms of {len(counts)} patent(s); "
        f"{sum(n > config['rebuild']['agents_short'] for n in counts.values())} long patent(s)"
    )
    print("Requests:", rb.request_count(plan, counts))
    if args.dry_run:
        return 0

    elicitor = None
    if not args.offline:
        if backend == "api" and not args.allow_api:
            print("The configured backend is the API, which spends credit; pass --allow-api.")
            return 2
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
        if args.max_requests is not None:
            elicitor = it.Capped(elicitor, args.max_requests)
    out = args.out
    store = sp.ResponseStore(
        elicitor,
        args.responses or out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    if args.reversed_priors:
        priors, failures = rb.reversed_priors(
            plan,
            store,
            agents,
            config.data,
            grant_path,
            workers=args.workers,
            prior_floor=elicit_cfg["prior_floor"],
            prosecution=prosecution,
        )
        out.mkdir(parents=True, exist_ok=True)
        if not priors.empty:
            priors.to_parquet(out / "priors_reversed.parquet", index=False)
        print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
        if not failures.empty:
            failures.to_parquet(out / "failures_reversed.parquet", index=False)
            print(f"{len(failures)} request(s) failed; see {out / 'failures_reversed.parquet'}")
            return 1
        return 0
    if args.priors_only:
        priors, failures = rb.stated_priors(
            plan,
            store,
            agents,
            config.data,
            workers=args.workers,
            prior_floor=elicit_cfg["prior_floor"],
        )
        out.mkdir(parents=True, exist_ok=True)
        plan.to_parquet(out / "plan.parquet", index=False)
        if not priors.empty:
            priors.to_parquet(out / "priors.parquet", index=False)
        print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
        if not failures.empty:
            failures.to_parquet(out / "priors_failures.parquet", index=False)
            print(f"{len(failures)} request(s) failed; see {out / 'priors_failures.parquet'}")
            return 1
        return 0
    if args.holistic:
        forecasts, failures = rb.holistic(
            plan,
            store,
            agents,
            config.data,
            grant_path,
            workers=args.workers,
            prior_floor=elicit_cfg["prior_floor"],
            prosecution=prosecution,
        )
        out.mkdir(parents=True, exist_ok=True)
        if not forecasts.empty:
            forecasts.to_parquet(out / "holistic.parquet", index=False)
        print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
        if not failures.empty:
            failures.to_parquet(out / "holistic_failures.parquet", index=False)
            print(f"{len(failures)} request(s) failed; see {out / 'holistic_failures.parquet'}")
            return 1
        return 0
    result = rb.score(
        plan,
        store,
        agents,
        config.data,
        grant_path,
        workers=args.workers,
        prior_floor=elicit_cfg["prior_floor"],
        prosecution=prosecution,
    )
    out.mkdir(parents=True, exist_ok=True)
    plan.to_parquet(out / "plan.parquet", index=False)
    for name in ["candidates", "passages", "measurements", "priors", "channel_votes"]:
        df = getattr(result, name)
        if not df.empty:
            tbl.write(df, name, out)
    for name in ["features", "marks", "examples", "failures", "plain"]:
        df = getattr(result, name)
        if df is not None and not df.empty:
            df.to_parquet(out / f"{name}.parquet", index=False)
    usage = sp.usage_summary(store.root)
    manifest = _manifest(config, {"measurements": result.measurements}, "rebuild-pilot") | {
        "backend": backend,
        "terms": len(plan),
        "agents_by_patent": counts,
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(result.failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
    if not result.failures.empty:
        print(f"{len(result.failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_mismatch_spans(args: argparse.Namespace) -> int:
    import logging

    from markmanator.ingest.grant import grant_passages, parse_grant
    from markmanator.mismatch import spans as ms
    from markmanator.scoring import instrument as it
    from markmanator.scoring import pilot as sp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"][: args.agents]
    backend = elicit_cfg.get("backend", "api")
    units = pd.read_parquet(args.units)[["unit_id", "patent_no", "text"]]
    patents = sorted(units["patent_no"].unique())
    print(
        f"{len(units)} phrase(s) on {len(patents)} patent(s); "
        f"requests: {len(patents) * len(agents)} ({len(agents)} agents per patent)"
    )
    if args.dry_run:
        return 0

    elicitor = None
    if not args.offline:
        if backend == "api" and not args.allow_api:
            print("The configured backend is the API, which spends credit; pass --allow-api.")
            return 2
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
        if args.max_requests is not None:
            elicitor = it.Capped(elicitor, args.max_requests)
    out = args.out
    store = sp.ResponseStore(
        elicitor,
        args.responses or out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    grants = {p: parse_grant(args.raw / "uspto" / "grants" / f"{p}.xml", p) for p in patents}
    passages = {p: grant_passages(g) for p, g in grants.items()}
    reports, failures = ms.spec_terms(units, store, agents, passages, workers=args.workers)
    # The spec as detect counts it: description paragraphs, not the claims.
    spec = {p: " ".join(t for _, _, t in g.paragraphs) for p, g in grants.items()}
    flags = ms.mismatch_rows(units, spec, reports, config["mismatch"]["parallel_term_ratio"])
    out.mkdir(parents=True, exist_ok=True)
    if not reports.empty:
        reports.to_parquet(out / "reports.parquet", index=False)
    flags.to_parquet(out / "mismatch.parquet", index=False)
    usage = sp.usage_summary(store.root)
    manifest = _manifest(config, {"measurements": reports}, "mismatch-spans") | {
        "backend": backend,
        "agents": [a["agent_id"] for a in agents],
        "phrases": len(units),
        "patents": len(patents),
        "flagged": int(flags["mismatch_flag"].sum()),
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Flagged {manifest['flagged']} of {len(units)} phrase(s).")
    print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
    if not failures.empty:
        failures.to_parquet(out / "failures.parquet", index=False)
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_agreed_terms(args: argparse.Namespace) -> int:
    """Task C: the record behind agreed constructions, and a blind record check."""
    import logging
    import xml.etree.ElementTree as ET

    from markmanator.ingest.grant import _DOCTYPE, _text, parse_grant
    from markmanator.ingest.ptab import KINDS as IPR_KINDS
    from markmanator.ingest.ptab import SCANNED_WORDS_PER_PAGE, pdf_pages
    from markmanator.scoring import agreed as ag
    from markmanator.scoring import instrument as it
    from markmanator.scoring import pilot as sp
    from markmanator.scoring import prosecution as pr

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"]
    backend = elicit_cfg.get("backend", "api")
    D, out = args.data, args.out
    out.mkdir(parents=True, exist_ok=True)
    sets = ["pilot", "heldout", "extension"]
    units = ag.named_units(
        pd.read_csv(args.per_term, dtype={"patent": str}), pd.read_parquet(args.spans)
    )
    terms = {
        s: pd.read_parquet(D / s / "terms.parquet").drop_duplicates("term_id").set_index("term_id")
        for s in sets
    }

    # Each source term's filing: the statement (or, for an order-only term, the
    # order) its set's extraction read, cut to the docket entry it came from.
    def extraction(s: str, case_id: str, source: str) -> str:
        path = D / s / "extractions" / case_id.replace(":", "_") / f"{source}.prompt.md"
        return path.read_text() if path.exists() else ""

    filings = {}
    for u in units.itertuples():
        found = []
        for tid in str(u.source_term_ids).split(";"):
            if tid not in terms[u.set].index:
                continue
            t = terms[u.set].loc[tid]
            whole = extraction(u.set, t["case_id"], str(t["term_source"]))
            text, date = ag.filing_section(whole, str(t["source_entry"]))
            found.append((date, tid, text, t["agreed_construction"] or "", whole))
        filings[u.unit_id] = sorted(found)
    units["filing_date"] = units["unit_id"].map(lambda u: filings[u][0][0] if filings[u] else "")
    cutoff = units[units["filing_date"] != ""].groupby("patent_no")["filing_date"].min()
    print(
        f"{len(units)} named term(s) on {units['patent_no'].nunique()} patent(s): "
        + ", ".join(f"{k} {v}" for k, v in units["tier"].value_counts().items())
    )

    # The papers: every file-wrapper paper the prosecution runs listed, and the
    # patent owner's IPR papers filed before the patent's first joint filing.
    docs = pd.concat(
        [pd.read_parquet(D / s / "prosecution" / "documents.parquet") for s in sets]
    ).drop_duplicates("doc_id")
    docs = docs[docs["patent_no"].isin(units["patent_no"])].reset_index(drop=True)
    ipr = pd.read_parquet(args.ptab_papers) if args.ptab_papers else pd.DataFrame()
    if not ipr.empty:
        ipr = ipr[ipr["kind"].isin(IPR_KINDS) & ipr["patent_no"].isin(units["patent_no"])]
        ipr = ipr[ipr["path"].notna()]
        ipr = ipr[ipr["filing_date"] < ipr["patent_no"].map(cutoff).fillna("0000")]
        ipr = ipr.drop_duplicates(["patent_no", "doc_id"]).reset_index(drop=True)
        pages = {r.doc_id: pdf_pages(Path(r.path)) for r in ipr.itertuples()}
        ipr = ipr.assign(
            description=ipr["kind"].map(IPR_KINDS),
            date=ipr["filing_date"],
            pages=ipr["doc_id"].map(lambda d: len(pages[d])),
            scanned=ipr["doc_id"].map(
                lambda d: (
                    sum(len(p.split()) for p in pages[d])
                    < SCANNED_WORDS_PER_PAGE * max(len(pages[d]), 1)
                )
            ),
        )
    judges = elicit_cfg["agents"][: args.judges]
    n_patents = units["patent_no"].nunique()
    n_agreed = int((units["tier"] == "agreed").sum())
    print(
        f"requests: {len(docs)} file-wrapper paper(s), {len(ipr)} IPR paper(s), "
        f"{n_agreed * len(judges)} basis ({len(judges)} judges), "
        f"{n_patents * len(judges)} record check"
    )
    if args.dry_run:
        return 0

    def elicitor_for(effort: str):
        if args.offline:
            return None
        if backend == "api" and not args.allow_api:
            raise SystemExit("The configured backend is the API; pass --allow-api.")
        from markmanator.scoring.backends import make_elicitor

        e = make_elicitor(elicit_cfg | {"effort": effort})
        return it.Capped(e, args.max_requests) if args.max_requests is not None else e

    root = args.responses or out / "responses"
    reader = elicit_cfg["agents"][0]["agent_id"]
    readers = sp.ResponseStore(
        elicitor_for(elicit_cfg["effort"]),
        root,
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    plan = units.rename(columns={"unit_id": "term_id", "text": "term"})
    jobs = [
        (
            f"prosecution|{d.doc_id}",
            lambda d=d: pr.elicit_excerpts(
                readers.view("prosecution_named", reader),
                d,
                plan[plan["patent_no"] == d.patent_no],
                prompt="prosecution_named",
            ).assign(source="prosecution: " + d.description, date=d.date),
        )
        for _, d in docs.iterrows()
    ] + [
        (
            f"ipr|{d.doc_id}",
            lambda d=d: pr.elicit_ipr_excerpts(
                readers.view("ipr_named", reader),
                d,
                plan[plan["patent_no"] == d.patent_no],
                prompt="ipr_named",
            ).assign(source=f"{d.trial_number}: {d.description}", date=d.date),
        )
        for _, d in ipr.iterrows()
    ]
    results, failures = sp._run(jobs, args.workers)
    cols = ["doc_id", "text", "term_ids", "page", "model", "prompt_id", "source", "date"]
    excerpts = pd.concat(
        [pd.DataFrame(columns=cols), *dict(sorted(results.items())).values()], ignore_index=True
    )
    excerpts.to_parquet(out / "excerpts.parquet", index=False)
    print(f"{len(excerpts)} excerpt(s) from {excerpts['doc_id'].nunique()} paper(s)")
    if args.excerpts_only:
        if failures:
            pd.DataFrame(failures).to_parquet(out / "failures.parquet", index=False)
            print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1 if failures else 0

    # The inputs each judge reads.
    spec = {}
    for p in sorted(units["patent_no"].unique()):
        path = args.raw / "uspto" / "grants" / f"{p}.xml"
        g = parse_grant(path, p)
        xml = ET.fromstring(_DOCTYPE.sub("", path.read_text(encoding="utf-8"), count=1))
        spec[p] = [t for _, _, t in g.paragraphs] + [_text(a) for a in xml.findall(".//abstract")]
    items = []
    for u in units.itertuples():
        found = filings[u.unit_id]
        construction = next((f[3] for f in found if f[3]), "")
        filing = ""
        if found and u.tier == "agreed":
            # An extraction can cite the main entry for a term its attachment holds.
            filing = ag.filing_window(found[0][2], construction, u.text) or ag.filing_window(
                found[0][4].split("=====", 2)[-1], construction, u.text
            )
        forms = ag.term_forms(u.text, u.span)
        items.append(
            {
                "unit_id": u.unit_id,
                "patent_no": u.patent_no,
                "tier": u.tier,
                "term": u.text,
                "construction": construction,
                "filing_date": u.filing_date,
                "filing": filing,
                "definitions": ag.definitional_sentences(spec[u.patent_no], forms),
                "excerpts": ag.item_excerpts(excerpts, u.unit_id),
            }
        )
    pd.DataFrame(items).to_parquet(out / "items.parquet", index=False)

    judged = sp.ResponseStore(
        elicitor_for(args.judge_effort),
        root,
        model=elicit_cfg["model"],
        effort=args.judge_effort,
        offline=args.offline,
    )
    by_patent: dict[str, list[dict]] = {}
    for i in items:
        by_patent.setdefault(i["patent_no"], []).append(i)
    jobs = [
        (
            f"basis|{a['agent_id']}|{i['unit_id']}",
            lambda i=i, a=a: [ag.elicit_basis(judged.view("agreed_basis", a["agent_id"]), a, i)],
        )
        for i in items
        if i["tier"] == "agreed"
        for a in judges
    ] + [
        (
            f"record|{a['agent_id']}|{p}",
            lambda p=p, a=a, its=its: ag.elicit_record(
                judged.view("record_check", a["agent_id"]), a, p, its
            ),
        )
        for p, its in sorted(by_patent.items())
        for a in judges
    ]
    results, more = sp._run(jobs, args.workers)
    failures += more
    rows = {
        kind: [r for k in sorted(results) if k.startswith(kind) for r in results[k]]
        for kind in ("basis|", "record|")
    }
    basis, record = pd.DataFrame(rows["basis|"]), pd.DataFrame(rows["record|"])
    basis.to_parquet(out / "basis.parquet", index=False)
    record.to_parquet(out / "record.parquet", index=False)
    usage = sp.usage_summary(root)
    manifest = _manifest(config, {"measurements": basis}, "agreed-terms") | {
        "backend": backend,
        "judges": [a["agent_id"] for a in judges],
        "judge_effort": args.judge_effort,
        "units": len(units),
        "papers": {"prosecution": len(docs), "ipr": len(ipr)},
        "requests_asked": readers.asked + judged.asked,
        "requests_served_from_disk": readers.served + judged.served,
        "failures": len(failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{len(basis)} basis label(s), {len(record)} record check(s); asked "
        f"{manifest['requests_asked']} new request(s), "
        f"{manifest['requests_served_from_disk']} from disk."
    )
    if failures:
        pd.DataFrame(failures).to_parquet(out / "failures.parquet", index=False)
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_contest_pilot(args: argparse.Namespace) -> int:
    import logging

    from markmanator.scoring import contest as ct
    from markmanator.scoring import instrument as it
    from markmanator.scoring import pilot as sp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"]
    backend = elicit_cfg.get("backend", "api")
    if len(agents) < 2 * args.agents:
        print(
            f"The configuration lists {len(agents)} agents; the rereading needs {2 * args.agents}"
        )
        return 2
    plan = pd.read_parquet(args.scoring / "plan.parquet")
    terms = pd.read_parquet(args.data / "terms.parquet")
    grants = args.raw / "uspto" / "grants"

    def grant_path(patent_no: str) -> Path | None:
        path = grants / f"{patent_no}.xml"
        return path if path.exists() else None

    prosecution = (
        pd.concat([pd.read_parquet(p) for p in args.prosecution], ignore_index=True)
        if args.prosecution
        else None
    )
    named, lost = ct.named_units(plan, terms, grant_path)
    patents = sorted(plan["patent_no"].unique())
    rerun = ct.rerun_sample(patents, args.rerun_share)
    n_claims = len(plan.drop_duplicates(["patent_no", "claim_no"]))
    n_contest = 2 * args.agents * (len(patents) + len(rerun))
    print(
        f"{len(patents)} patent(s); named terms: {(named['tier'] == 'disputed').sum()} disputed, "
        f"{(named['tier'] == 'agreed').sum()} agreed ({lost} on no scored patent); "
        f"requests: {n_claims} claim segmentations, {n_contest} readings "
        f"({len(rerun)} patent(s) reread)"
    )
    if args.dry_run:
        return 0

    elicitor = None
    if not args.offline:
        if backend == "api" and not args.allow_api:
            print("The configured backend is the API, which spends credit; pass --allow-api.")
            return 2
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
        if args.max_requests is not None:
            elicitor = it.Capped(elicitor, args.max_requests)
    out = args.out
    store = sp.ResponseStore(
        elicitor,
        args.responses or out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    phrases, seg_failures = ct.segment_claims(plan, store, agents[0], workers=args.workers)
    if not seg_failures.empty:
        out.mkdir(parents=True, exist_ok=True)
        seg_failures.to_parquet(out / "failures.parquet", index=False)
        print(f"{len(seg_failures)} segmentation request(s) failed; see {out / 'failures.parquet'}")
        return 1
    units = pd.concat([named, ct.sample_unflagged(named, phrases)], ignore_index=True)
    print("Units:", units["tier"].value_counts().to_dict())
    readings, failures = ct.contest(
        units,
        plan,
        store,
        agents,
        grant_path,
        rerun,
        n_agents=args.agents,
        workers=args.workers,
        prosecution=prosecution,
    )
    out.mkdir(parents=True, exist_ok=True)
    phrases.to_parquet(out / "phrases.parquet", index=False)
    units.to_parquet(out / "units.parquet", index=False)
    if not readings.empty:
        readings.to_parquet(out / "readings.parquet", index=False)
    usage = sp.usage_summary(store.root)
    manifest = _manifest(config, {"measurements": readings}, "contest-pilot") | {
        "backend": backend,
        "units": units["tier"].value_counts().to_dict(),
        "named_terms_without_patent": lost,
        "rerun_patents": rerun,
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
    if not failures.empty:
        failures.to_parquet(out / "failures.parquet", index=False)
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_instrument_tests(args: argparse.Namespace) -> int:
    import logging

    from markmanator.ingest import constructions as cx
    from markmanator.scoring import instrument as it
    from markmanator.scoring import pilot as sp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"]
    backend = elicit_cfg.get("backend", "api")
    conditions = args.condition or it.CONDITIONS
    plan = pd.read_parquet(args.scoring / "plan.parquet")
    plan = plan[plan["patent_no"].isin(args.patent or it.DEFAULT_PATENTS)]
    if plan.empty:
        print("Phase 2 scored no terms of the chosen patent(s)")
        return 2
    grants = args.raw / "uspto" / "grants"

    def grant_path(patent_no: str) -> Path | None:
        path = grants / f"{patent_no}.xml"
        return path if path.exists() else None

    anchors = pd.DataFrame()
    if not args.skip_anchors:
        cases = pd.read_parquet(args.data / "cases.parquet")
        terms = pd.read_parquet(args.data / "terms.parquet")
        case_patents = {}
        for case_id in cases["case_id"]:
            found = []
            for kind in ("statement", "order"):
                ex = cx.load_extraction(args.data / "extractions", case_id, kind) or {}
                for item in ex.get("terms", []) + ex.get("rulings", []):
                    found += item.get("patents", [])
            case_patents[case_id] = found
        anchors = it.anchor_terms(terms, cases, grant_path, case_patents)
    n_bf = it.request_count(plan, len(agents), conditions)
    n_anchor = len(anchors) * len(agents)
    print(
        f"{len(plan)} terms of {plan['patent_no'].nunique()} patent(s) under "
        f"{len(conditions)} condition(s): {n_bf} requests; "
        f"{len(anchors)} agreed terms: {n_anchor} prior requests"
    )

    canonical = tbl.read("measurements", args.scoring)
    tagged = tbl.read("passages", args.scoring)
    stability = tbl.read("measurements", args.stability)
    replicate = stability[stability["paraphrase_id"] == "replicate-1"]
    phase2_votes = tbl.read("channel_votes", args.scoring)
    if args.dry_run:
        out = args.out
        out.mkdir(parents=True, exist_ok=True)
        for patent in sorted(plan["patent_no"].unique()):
            mine = plan[plan["patent_no"] == patent]
            eds = it.edits(grant_passages_for(grant_path, patent), mine, canonical, tagged)
            probes = pd.DataFrame([p for c in conditions for p in eds[c].probes])
            shown = pd.concat([eds[c].passages.assign(condition=c) for c in conditions])
            probes.merge(shown, on=["condition", "passage_id"]).to_parquet(
                out / f"preview_{patent}.parquet", index=False
            )
        print(f"Dry run: wrote each condition's edited passages to {out}/preview_*.parquet")
        return 0

    elicitor = None
    if not args.offline:
        if backend == "api" and not args.allow_api:
            print(
                "The configured backend is the API, which spends credit. Pass "
                "--config configs/max_plan.yaml to run on the plan's limits, or "
                "--allow-api once the API credit is cleared to pay for it."
            )
            return 2
        from markmanator.scoring.backends import make_elicitor

        elicitor = make_elicitor(elicit_cfg)
        if args.max_requests is not None:
            elicitor = it.Capped(elicitor, args.max_requests)
    store = sp.ResponseStore(
        elicitor,
        args.out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    run = it.score(
        plan,
        store,
        agents,
        grant_path,
        canonical,
        tagged,
        config["channels"],
        conditions,
        args.workers,
    )
    anchor_priors, anchor_failures = pd.DataFrame(), pd.DataFrame()
    if not anchors.empty:
        anchor_priors, anchor_failures = it.score_anchors(
            anchors, store, agents, args.workers, elicit_cfg["prior_floor"]
        )
    failures = pd.concat([run.failures, anchor_failures], ignore_index=True)
    summary, tables = it.summarize(
        run, canonical, replicate, plan, anchors, anchor_priors, phase2_votes
    )

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    frames = {
        "measurements": run.measurements,
        "passages_shown": run.passages,
        "probes": run.probes,
        "channel_votes": run.channel_votes,
        "anchor_priors": anchor_priors,
        "anchors": anchors,
        "failures": failures,
    } | {f"result_{name}": t for name, t in tables.items()}
    for name, df in frames.items():
        if not df.empty:
            df.to_parquet(out / f"{name}.parquet", index=False)
    usage = sp.usage_summary(out / "responses")
    manifest = _manifest(config, {"measurements": run.measurements}, "instrument-tests") | {
        "backend": backend,
        "patents": sorted(plan["patent_no"].unique().tolist()),
        "terms": len(plan),
        "conditions": conditions,
        "agreed_terms": len(anchors),
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
        "results": summary,
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    print(json.dumps(summary, indent=2, default=str))
    print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
    if not failures.empty:
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def grant_passages_for(grant_path, patent: str) -> pd.DataFrame:
    from markmanator.ingest.grant import grant_passages, parse_grant

    return grant_passages(parse_grant(grant_path(patent), patent))


def cmd_candidates_pilot(args: argparse.Namespace) -> int:
    import logging

    from markmanator.candidates import pilot as cp
    from markmanator.ingest import constructions as cx
    from markmanator.scoring import pilot as sp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    config = load_config(args.config)
    data, out = args.data, args.out
    cases = pd.read_parquet(data / "cases.parquet")
    terms = pd.read_parquet(data / "terms.parquet")
    outcomes = pd.read_parquet(data / "outcomes.parquet")
    # Only the statement's proposals: an order's recital of them comes after the ruling.
    proposals = pd.read_parquet(data / "candidates.parquet")
    proposals = proposals[proposals["proposal_source"] == "statement"]
    if args.case:
        cases = cases[cases["case_id"].isin(args.case)]
        terms = terms[terms["case_id"].isin(args.case)]
    grants = args.raw / "uspto" / "grants"

    def grant_path(patent_no: str) -> Path | None:
        path = grants / f"{patent_no}.xml"
        return path if path.exists() else None

    case_patents = {}
    for case_id in cases["case_id"]:
        found = []
        # Patent numbers only; the order's rulings stay out of generation.
        for kind in ("statement", "order"):
            ex = cx.load_extraction(data / "extractions", case_id, kind) or {}
            for item in ex.get("terms", []) + ex.get("rulings", []):
                found += item.get("patents", [])
        case_patents[case_id] = found
    plan = cp.plan_terms(terms, proposals, cases, grant_path, case_patents)
    if args.limit:
        plan = plan.groupby("case_id").head(args.limit)
    elicit_cfg = config["scoring"]["elicitation"]
    agents = elicit_cfg["agents"][: args.generators]
    ruled = outcomes[
        outcomes["term_id"].isin(plan["term_id"]) & outcomes["ruling"].isin(cp.COVERAGE_RULINGS)
    ]["term_id"].nunique()
    with_spec = int(plan["patent_no"].notna().sum())
    print(
        f"{len(plan)} terms in {plan['case_id'].nunique()} case(s); {with_spec} with grant "
        f"text; {ruled} with a ruling to check"
    )
    print(
        "Requests:",
        {
            "generate": 2 * len(agents) * with_spec,
            "dedupe": args.judges * len(plan),
            "coverage": args.judges * ruled,
        },
    )
    if args.dry_run:
        return 0

    generator = judge = None
    if not args.offline:
        from markmanator.scoring.backends import make_elicitor

        generator = make_elicitor(elicit_cfg)
        judge = make_elicitor(elicit_cfg | {"effort": args.judge_effort})
    store = sp.ResponseStore(
        generator,
        out / "responses",
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    judge_store = sp.ResponseStore(
        judge,
        out / "responses",
        model=elicit_cfg["model"],
        effort=args.judge_effort,
        offline=args.offline,
    )
    result = cp.run(
        plan,
        proposals,
        outcomes,
        store,
        judge_store,
        agents,
        grant_path,
        config.data,
        n_judges=args.judges,
        majority=args.majority,
        workers=args.workers,
    )
    out.mkdir(parents=True, exist_ok=True)
    plan.to_parquet(out / "plan.parquet", index=False)
    for name in ["candidates", "pair_votes", "mismatch", "coverage", "failures"]:
        df = getattr(result, name)
        if not df.empty:
            df.to_parquet(out / f"{name}.parquet", index=False)
    if not result.spec_reports.empty:
        result.spec_reports.to_json(out / "spec_reports.jsonl", orient="records", lines=True)
    usage = sp.usage_summary(out / "responses")
    cov = result.coverage
    manifest = _manifest(config, {"measurements": result.candidates}, "candidates-pilot") | {
        "terms": len(plan),
        "generators": [a["agent_id"] for a in agents],
        "judges": args.judges,
        "majority": args.majority,
        "judge_effort": args.judge_effort,
        "candidates": len(result.candidates),
        "clusters": int(result.candidates["representative"].sum())
        if not result.candidates.empty
        else 0,
        "coverage_terms": len(cov),
        "covered": int(cov["covered"].sum()) if not cov.empty else 0,
        "mismatch_flags": int(result.mismatch["mismatch_flag"].sum())
        if not result.mismatch.empty
        else 0,
        "requests_asked": store.asked + judge_store.asked,
        "requests_served_from_disk": store.served + judge_store.served,
        "failures": len(result.failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not cov.empty:
        print(
            f"Coverage: {manifest['covered']} of {len(cov)} ruled terms "
            f"({manifest['covered'] / len(cov):.0%}); {manifest['clusters']} clusters from "
            f"{manifest['candidates']} candidates; {manifest['mismatch_flags']} mismatch flag(s)."
        )
    print(
        f"Asked {manifest['requests_asked']} new request(s); "
        f"{manifest['requests_served_from_disk']} served from disk."
    )
    if not usage.empty:
        print(usage.to_string())
    if not result.failures.empty:
        print(f"{len(result.failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_rounds_pilot(args: argparse.Namespace) -> int:
    import logging
    import shutil

    from markmanator.candidates import pilot as cp
    from markmanator.candidates import rounds as rd
    from markmanator.ingest import constructions as cx
    from markmanator.scoring import pilot as sp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    config = load_config(args.config)
    data, out = args.data, args.out
    cases = pd.read_parquet(data / "cases.parquet")
    terms = pd.read_parquet(data / "terms.parquet")
    outcomes = pd.read_parquet(data / "outcomes.parquet")
    proposals = pd.read_parquet(data / "candidates.parquet")
    proposals = proposals[proposals["proposal_source"] == "statement"]
    if args.case:
        cases = cases[cases["case_id"].isin(args.case)]
        terms = terms[terms["case_id"].isin(args.case)]
    grants = args.raw / "uspto" / "grants"

    def grant_path(patent_no: str) -> Path | None:
        path = grants / f"{patent_no}.xml"
        return path if path.exists() else None

    case_patents = {}
    for case_id in cases["case_id"]:
        found = []
        for kind in ("statement", "order"):
            ex = cx.load_extraction(data / "extractions", case_id, kind) or {}
            for item in ex.get("terms", []) + ex.get("rulings", []):
                found += item.get("patents", [])
        case_patents[case_id] = found
    plan = cp.plan_terms(terms, proposals, cases, grant_path, case_patents)
    plan = plan.dropna(subset=["patent_no"])
    if args.ruled_only:
        ruled = outcomes[outcomes["ruling"].isin(cp.COVERAGE_RULINGS)]["term_id"]
        plan = plan[plan["term_id"].isin(ruled)]
    if args.limit:
        plan = plan.groupby("case_id").head(args.limit)
    elicit_cfg = config["scoring"]["elicitation"]
    cand_cfg = config["candidates"]
    agents = elicit_cfg["agents"]
    generators = agents[: min(args.generators, cand_cfg["max_rounds"])]
    print(
        f"{len(plan)} terms in {plan['case_id'].nunique()} case(s); up to "
        f"{len(generators)} round(s); tolerance {cand_cfg['stopping_tolerance']}"
    )
    if args.dry_run:
        return 0

    # Earlier runs' stored responses answer identical requests for free.
    responses = out / "responses"
    for src in args.reuse or []:
        for path in Path(src).glob("*/*.json"):
            dest = responses / path.parent.name / path.name
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)

    generator = judge = None
    if not args.offline:
        from markmanator.scoring.backends import make_elicitor

        generator = make_elicitor(elicit_cfg)
        judge = make_elicitor(elicit_cfg | {"effort": args.judge_effort})
    store = sp.ResponseStore(
        generator,
        responses,
        model=elicit_cfg["model"],
        effort=elicit_cfg["effort"],
        offline=args.offline,
    )
    judge_store = sp.ResponseStore(
        judge,
        responses,
        model=elicit_cfg["model"],
        effort=args.judge_effort,
        offline=args.offline,
    )
    votes_path = args.scoring / "channel_votes.parquet"
    scorer = rd.Scorer(
        store,
        agents,
        config,
        regime=args.regime,
        prior_floor=elicit_cfg["prior_floor"],
        channel_votes=pd.read_parquet(votes_path) if votes_path.exists() else None,
    )
    if scorer.channel_votes is None:
        scorer.channel_votes = pd.DataFrame(columns=["passage_id", "agent_id", "channel"])
    result = rd.run(
        plan,
        proposals,
        outcomes,
        store,
        judge_store,
        generators,
        scorer,
        grant_path,
        n_judges=args.judges,
        majority=args.majority,
        tolerance=cand_cfg["stopping_tolerance"],
        workers=args.workers,
    )
    # Mismatched terms: synonymy judgments and both branches' Bayes factors.
    from markmanator.mismatch import branch as br

    mm = result.mismatch
    flagged = mm[mm["mismatch_flag"]] if not mm.empty else mm
    branches = {}
    if not flagged.empty and not result.measurements.empty:
        branches = br.run(
            flagged,
            plan,
            result.scored,
            result.measurements,
            result.priors,
            result.passages,
            cp.passages_for(plan, grant_path),
            store,
            agents,
            config,
            list(config["regimes"]),
            workers=args.workers,
        )
    out.mkdir(parents=True, exist_ok=True)
    plan.to_parquet(out / "plan.parquet", index=False)
    for name, df in branches.items():
        if not df.empty:
            df.to_parquet(out / f"{name}.parquet", index=False)
    tbl.write(result.scored, "candidates", out)
    for name in ["measurements", "priors", "passages", "channel_votes"]:
        df = getattr(result, name)
        if not df.empty:
            tbl.write(df, name, out)
    for name in [
        "candidates",
        "pair_votes",
        "round_priors",
        "rounds",
        "round_posteriors",
        "mismatch",
        "coverage",
        "failures",
    ]:
        df = getattr(result, name)
        if not df.empty:
            df.to_parquet(
                out / f"{'clusters' if name == 'candidates' else name}.parquet", index=False
            )
    if not result.spec_reports.empty:
        result.spec_reports.to_json(out / "spec_reports.jsonl", orient="records", lines=True)
    usage = sp.usage_summary(responses)
    rounds, cov = result.rounds, result.coverage
    final = rounds[rounds["final"]] if not rounds.empty else rounds
    manifest = _manifest(config, {"measurements": result.measurements}, "rounds-pilot") | {
        "terms": len(plan),
        "generators": [a["agent_id"] for a in generators],
        "scoring_agents": [a["agent_id"] for a in agents],
        "regime": args.regime,
        "tolerance": cand_cfg["stopping_tolerance"],
        "judges": args.judges,
        "majority": args.majority,
        "judge_effort": args.judge_effort,
        "scored_candidates": len(result.scored),
        "settled": int(final["settled"].astype(bool).sum()) if not final.empty else 0,
        "incomplete": int(final["incomplete"].sum()) if not final.empty else 0,
        "coverage_terms": len(cov),
        "covered": int(cov["covered"].sum()) if not cov.empty else 0,
        "requests_asked": store.asked + judge_store.asked,
        "requests_served_from_disk": store.served + judge_store.served,
        "mismatch_flags": len(flagged),
        "bifurcated": int(branches["bifurcation"]["bifurcated"].sum())
        if branches and not branches["bifurcation"].empty
        else 0,
        "failures": len(result.failures),
        "usage": json.loads(usage.to_json()) if not usage.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{manifest['settled']} of {len(final)} terms settled; {manifest['incomplete']} "
        f"incomplete; {manifest['scored_candidates']} candidates scored."
    )
    if not cov.empty:
        print(f"Coverage: {manifest['covered']} of {len(cov)} ruled terms.")
    print(
        f"Asked {manifest['requests_asked']} new request(s); "
        f"{manifest['requests_served_from_disk']} served from disk."
    )
    if not result.failures.empty:
        print(f"{len(result.failures)} job(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_aggregate(args: argparse.Namespace) -> int:
    from markmanator.aggregate import aggregate

    config = load_config(args.config)
    tables = _read_tables(args.data)
    result = aggregate(tables, config, args.regime or None)
    out = args.out or args.data / "aggregate"
    if args.check:
        # Phase 2 gate: stored measurements must reproduce the stored posteriors exactly.
        stored = pd.read_parquet(out / "posteriors.parquet")
        fresh = result.posteriors.reset_index(drop=True)
        same = stored.shape == fresh.shape and stored.astype(str).equals(fresh.astype(str))
        same = same and np.array_equal(
            stored["probability"].to_numpy(), fresh["probability"].to_numpy()
        )
        print(f"Posteriors reproduce exactly: {same} ({len(fresh)} rows)")
        return 0 if same else 1
    _write_outputs(
        out,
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
    noise = report.get("replicate_noise")
    if noise is not None and not noise.empty:
        print(
            f"Replicate SD (identical prompts): median {noise['replicate_sd'].median():.3f} "
            f"over {len(noise)} pair(s)"
        )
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


def cmd_heldout_labels(args: argparse.Namespace) -> int:
    import logging

    from markmanator.scoring import pilot as sp
    from markmanator.validate import heldout as ho

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = load_config(args.config)
    elicit_cfg = config["scoring"]["elicitation"] | {"effort": args.judge_effort}
    elicitor = None
    if not args.offline:
        from markmanator.scoring.backends import make_elicitor

        if elicit_cfg.get("backend", "api") == "api":
            print("D2 runs on the Max plan: pass --config configs/heldout.yaml.")
            return 2
        elicitor = make_elicitor(elicit_cfg)
    store = sp.ResponseStore(
        elicitor,
        args.out / "responses",
        model=elicit_cfg["model"],
        effort=args.judge_effort,
        offline=args.offline,
    )
    labels, failures = ho.proposal_labels(
        pd.read_parquet(args.plan),
        pd.read_parquet(args.data / "outcomes.parquet"),
        store,
        n_judges=args.judges,
        majority=args.majority,
        workers=args.workers,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    labels.to_parquet(args.out / "labels.parquet", index=False)
    print(labels["label"].value_counts().to_string())
    print(f"Asked {store.asked} new request(s); {store.served} served from disk.")
    if failures:
        pd.DataFrame(failures).to_parquet(args.out / "failures.parquet", index=False)
        print(f"{len(failures)} request(s) failed; see {args.out / 'failures.parquet'}")
        return 1
    return 0


def cmd_heldout_report(args: argparse.Namespace) -> int:
    from markmanator.validate import heldout as ho

    plan = pd.read_parquet(args.scoring / "plan.parquet")
    cases = pd.read_parquet(args.data / "cases.parquet")
    labels = pd.read_parquet(args.labels).set_index("term_id")
    screened = ho.screen(pd.read_parquet(args.probe))
    cases = cases.merge(screened, on="case_id", how="left")
    cases["split"] = cases["case_id"].map(ho.split_of)
    # D1: a post-cutoff case goes to test; a pre-cutoff case that fails the screen leaves both.
    post = cases["test_split"].fillna(False).astype(bool)
    cases.loc[post, "split"] = "test"
    cases.loc[~post & ~cases["passed"].fillna(False).astype(bool), "split"] = "excluded"

    prior = ho.term_probabilities(pd.read_parquet(args.scoring / "priors.parquet"), "log_prior")
    holistic = ho.term_probabilities(pd.read_parquet(args.scoring / "holistic.parquet"), "log_p")
    picks = pd.DataFrame(
        {
            "prior": prior[ho.SIDES].idxmax(axis=1),
            "holistic": holistic[ho.SIDES].idxmax(axis=1),
        }
    ).join(ho.rule_picks(plan), how="inner")
    split = plan.set_index("term_id")["case_id"].map(cases.set_index("case_id")["split"])
    args.out.mkdir(parents=True, exist_ok=True)
    cases.to_parquet(args.out / "cases.parquet", index=False)
    picks.join(split.rename("split")).join(labels[["label", "adopted_from"]]).to_parquet(
        args.out / "picks.parquet"
    )
    print(cases["split"].value_counts().to_string())
    for name, terms in [("test", split[split == "test"].index), ("all held-out", split.index)]:
        for label_name, label in [
            ("judges", labels["label"]),
            ("extractor", labels["adopted_from"]),
        ]:
            result = ho.main_test(picks.loc[picks.index.intersection(terms)], label)
            result.to_parquet(args.out / f"main_test_{name.split()[0]}_{label_name}.parquet")
            print(f"\n== {name}, {label_name} label")
            print(result.to_string(index=False))
    return 0


def cmd_recall_probe(args: argparse.Namespace) -> int:
    import logging

    from markmanator.scoring import pilot as sp
    from markmanator.validate import recall as rp

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    config = load_config(args.config)
    data = args.data
    claims_path = args.plan or data / "candidates" / "plan.parquet"
    outcomes = pd.read_parquet(data / "outcomes.parquet")
    if args.labels:
        # D2: the probe scores the side the coverage judges name.
        labels = pd.read_parquet(args.labels)[["term_id", "label"]]
        outcomes = outcomes.drop(columns="adopted_from").merge(
            labels.rename(columns={"label": "adopted_from"}), on="term_id"
        )
    items = rp.probe_items(
        pd.read_parquet(data / "cases.parquet"),
        pd.read_parquet(data / "terms.parquet"),
        pd.read_parquet(data / "candidates.parquet"),
        outcomes,
        pd.read_parquet(claims_path) if claims_path.exists() else None,
        cutoff=args.cutoff,
    )
    if args.limit:
        items = items.groupby("case_id").head(args.limit).reset_index(drop=True)
    elicit_cfg = config["scoring"]["elicitation"]
    models = args.model or [elicit_cfg["model"]]
    print(
        f"{len(items)} ruled terms in {items['case_id'].nunique()} cases; "
        f"{int(items['post_cutoff'].sum())} decided after {args.cutoff}. "
        f"Requests: {len(items) * len(rp.CONDITIONS) * len(models)}"
    )
    if args.dry_run:
        return 0
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    items.to_parquet(out / "items.parquet", index=False)

    stores: dict[str, sp.ResponseStore] = {}

    def condition_view(model: str):
        elicitor = None
        if not args.offline and elicit_cfg.get("backend", "api") == "claude_code":
            from markmanator.scoring.backends import make_elicitor

            # Claude Code's headless mode has no fallback model either.
            elicitor = make_elicitor(elicit_cfg | {"model": model, "effort": args.effort})
        elif not args.offline:
            from markmanator.scoring.backends import ClaudeElicitor

            # No fallback: the probe tests exactly the named model.
            elicitor = ClaudeElicitor(
                model=model,
                effort=args.effort,
                max_tokens=elicit_cfg["max_tokens"],
                fallbacks=None,
            )
        store = sp.ResponseStore(
            elicitor,
            out / "responses" / model,
            model=model,
            effort=args.effort,
            offline=args.offline,
        )
        stores[model] = store
        return lambda condition: store.view(f"recall_{condition}", "probe")

    results, failures = rp.run_probe(
        items, {m: condition_view(m) for m in models}, workers=args.workers
    )
    if results.empty:
        print("No responses.")
        return 1
    scored = rp.score_responses(results, items)
    summary = rp.summarize(scored)
    scored.to_parquet(out / "results.parquet", index=False)
    summary.to_parquet(out / "summary.parquet", index=False)
    if failures:
        pd.DataFrame(failures).to_parquet(out / "failures.parquet", index=False)
    usage = {}
    for m in models:
        u = sp.usage_summary(out / "responses" / m)
        if not u.empty:
            usage[m] = json.loads(u.to_json())
    manifest = {
        "command": "recall-probe",
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "markmanator_version": version("markmanator"),
        "models": models,
        "effort": args.effort,
        "cutoff": args.cutoff,
        "prompt_id": scored["prompt_id"].iloc[0],
        "terms": len(items),
        "requests_asked": sum(s.asked for s in stores.values()),
        "requests_served_from_disk": sum(s.served for s in stores.values()),
        "failures": len(failures),
        "usage": usage,
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    pd.set_option("display.width", 200)
    print(summary.round(3).to_string(index=False))
    if failures:
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_joint_pilot(args: argparse.Namespace) -> int:
    import logging

    from markmanator.aggregate.posterior import build_evidence
    from markmanator.aggregate.regimes import Regime
    from markmanator.diagnostics.loops import loop_coherence
    from markmanator.scoring import joint as jt
    from markmanator.scoring import pilot as sp
    from markmanator.scoring.bayes_factor import elicit_bayes_factors

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    config = load_config(args.config)
    data, out = args.data, args.out
    cands = pd.read_parquet(data / "candidates.parquet")
    plan = pd.read_parquet(data / "plan.parquet").set_index("term_id")
    passages = pd.read_parquet(data / "passages.parquet")
    priors = pd.read_parquet(data / "priors.parquet")
    stored = pd.read_parquet(data / "measurements.parquet")
    stored = stored[stored["synonym_branch"] == tbl.NO_BRANCH]
    elicit_cfg = config["scoring"]["elicitation"]
    model = args.model or elicit_cfg["model"]
    # With a reference design, half the agents score against the plaintiff's
    # proposal and half against the defendant's; each half repeats the
    # configured agents' mix of variants. A centered design has no reference.
    variants = [a.get("prompt_variant", "plain") for a in elicit_cfg["agents"]]
    half = (args.agents + 1) // 2
    agents = [
        {
            "agent_id": f"agent-{i + 1:02d}",
            "prompt_variant": variants[(i % half) % len(variants)],
            "order_seed": i + 1,
            "reference": (
                None if args.design == "centered" else "plaintiff" if i < half else "defendant"
            ),
        }
        for i in range(args.agents)
    ]
    terms = args.term
    regimes = args.regime or list(config["regimes"])
    pairs = {
        t: list(
            stored.loc[stored["term_id"] == t, ["cand_a", "cand_b"]]
            .drop_duplicates()
            .itertuples(index=False)
        )
        for t in terms
    }
    n_pair = sum(len(p) for p in pairs.values()) * len(agents) if args.pairwise else 0
    print(
        f"{len(terms)} term(s), {len(agents)} agents on {model}: "
        f"{len(terms) * len(agents)} joint requests, {n_pair} pairwise"
    )
    if args.dry_run:
        return 0
    elicitor = None
    if not args.offline:
        from markmanator.scoring.backends import ClaudeElicitor

        elicitor = ClaudeElicitor(
            model=model, effort=args.effort, max_tokens=elicit_cfg["max_tokens"], fallbacks=None
        )
    store = sp.ResponseStore(
        elicitor, out / "responses", model=model, effort=args.effort, offline=args.offline
    )

    def term_inputs(t: str):
        c = cands[cands["term_id"] == t]
        row = plan.loc[t]
        return (
            list(c[["cand_id", "text"]].itertuples(index=False, name=None)),
            row,
            passages[passages["patent_no"] == row["patent_no"]],
        )

    jobs = []
    for t in terms:
        cand_list, row, pas = term_inputs(t)
        texts = dict(cand_list)
        for a in agents:
            reference = f"{t}:{a['reference']}" if a["reference"] else None
            jobs.append(
                (
                    f"joint|{a['agent_id']}|{t}",
                    lambda a=a, t=t, cl=cand_list, row=row, pas=pas, ref=reference: jt.elicit_joint(
                        store.view("bayes_factor_joint", a["agent_id"]),
                        a,
                        t,
                        row["claim_text"],
                        row["term"],
                        cl,
                        ref,
                        pas,
                    ),
                )
            )
            for x, y in pairs[t] if args.pairwise else ():
                jobs.append(
                    (
                        f"pair|{a['agent_id']}|{t}|{x}|{y}",
                        lambda a=a, t=t, row=row, pas=pas, x=x, y=y, tx=texts: elicit_bayes_factors(
                            store.view("bayes_factor", a["agent_id"]),
                            a,
                            t,
                            row["claim_text"],
                            row["term"],
                            (x, tx[x]),
                            (y, tx[y]),
                            pas,
                        ),
                    )
                )
    results, failures = sp._run(jobs, args.workers)
    joint_scores = pd.concat(
        [v for k, v in results.items() if k.startswith("joint|")], ignore_index=True
    )
    methods = {
        "stored pairwise": stored[stored["term_id"].isin(terms)],
        "joint": jt.pairwise(joint_scores),
    }
    if args.pairwise:
        pw = [v for k, v in results.items() if k.startswith("pair|")]
        if pw:
            methods[f"pairwise, {model}"] = pd.concat(pw, ignore_index=True)

    posts, loops = [], []
    for method, m in methods.items():
        m = sp._complete(m)
        lc = loop_coherence(m, config.data)
        if not lc.empty:
            loops.append(lc.assign(method=method))
        for t in terms:
            ids = sorted(cands.loc[cands["term_id"] == t, "cand_id"])
            for name in regimes:
                regime = Regime.from_config(config, name)
                ev = build_evidence(
                    t,
                    ids,
                    priors,
                    m,
                    passages,
                    config.channels,
                    prior_source=regime.prior_source,
                    prior_fallback=regime.prior_fallback,
                )
                lp = ev.log_posterior(regime.default)
                posts.append(
                    pd.DataFrame(
                        {"term_id": t, "cand_id": lp.index, "probability": np.exp(lp.values)}
                    ).assign(method=method, regime=name)
                )
    posteriors = pd.concat(posts, ignore_index=True)
    loops = pd.concat(loops, ignore_index=True) if loops else pd.DataFrame()
    invariance = pd.concat(
        [
            jt.reference_invariance(g, f"{t}:plaintiff").assign(term_id=t)
            for t, g in joint_scores.groupby("term_id")
        ]
    ).reset_index()  # with a centered design, one column: there is no reference

    out.mkdir(parents=True, exist_ok=True)
    joint_scores.to_parquet(out / "joint_scores.parquet", index=False)
    for method, m in methods.items():
        m.to_parquet(
            out / f"measurements_{method.split(',')[0].replace(' ', '_')}.parquet", index=False
        )
    posteriors.to_parquet(out / "posteriors.parquet", index=False)
    invariance.to_parquet(out / "reference_invariance.parquet", index=False)
    if not loops.empty:
        loops.assign(loop=loops["loop"].map(" > ".join)).to_parquet(
            out / "loops.parquet", index=False
        )
    if failures:
        pd.DataFrame(failures).to_parquet(out / "failures.parquet", index=False)
    u = sp.usage_summary(out / "responses")
    manifest = {
        "command": "joint-pilot",
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "markmanator_version": version("markmanator"),
        "config_hash": config.hash,
        "model": model,
        "effort": args.effort,
        "agents": agents,
        "terms": terms,
        "requests_asked": store.asked,
        "requests_served_from_disk": store.served,
        "failures": len(failures),
        "usage": json.loads(u.to_json()) if not u.empty else {},
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")

    pd.set_option("display.width", 200)
    short = posteriors.assign(cand=posteriors["cand_id"].str.rsplit(":", n=1).str[-1])
    print(
        short.pivot_table(
            index=["term_id", "cand"], columns=["regime", "method"], values="probability"
        )
        .round(3)
        .to_string()
    )
    if not loops.empty:
        print(
            loops.groupby("method")["sum"]
            .agg(lambda s: s.abs().median())
            .rename("median |loop|")
            .round(2)
            .to_string()
        )
    print(invariance.round(2).to_string(index=False))
    if failures:
        print(f"{len(failures)} request(s) failed; see {out / 'failures.parquet'}")
        return 1
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    from markmanator.demo import synthetic_tables

    data = args.out
    for name, df in synthetic_tables().items():
        tbl.write(df, name, data)
    print(f"Synthetic tables written to {data}/ (invented data, no real case).")
    ns = argparse.Namespace(config=args.config, data=data, out=None, regime=[], check=False)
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
        "--section",
        default="pilot",
        choices=["pilot", "validation", "extension", "stage3a", "stage3b"],
        help="config section: the Phase 1 pilot, the Phase 5 validation corpus "
        "(with --config configs/validation.yaml), the dispersion study's extension "
        "(with --config configs/dispersion_extension.yaml), or D3's model-free and "
        "model-read arms (with --config configs/stage3a.yaml or configs/stage3b.yaml)",
    )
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
    p.add_argument("--workers", type=int, default=1, help="concurrent extraction requests")
    p.set_defaults(func=cmd_parse_pilot)

    p = sub.add_parser(
        "score-pilot", help="elicit priors and Bayes factors for the pilot's party proposals"
    )
    p.add_argument("--data", type=Path, default=Path("data/pilot"))
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/scoring"))
    p.add_argument("--case", action="append", help="repeatable; default: every pilot case")
    p.add_argument("--limit", type=int, help="score at most this many terms per case")
    p.add_argument("--workers", type=int, default=8, help="concurrent requests")
    p.add_argument("--dry-run", action="store_true", help="plan and count requests only")
    p.add_argument("--offline", action="store_true", help="build tables from stored responses only")
    p.set_defaults(func=cmd_score_pilot)

    p = sub.add_parser(
        "paraphrase-pilot",
        help="restate the pilot's proposals and score them again (Phase 3)",
    )
    p.add_argument("--scoring", type=Path, default=Path("data/pilot/scoring"))
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/stability"))
    p.add_argument("--case", action="append", help="repeatable; default: every scored case")
    p.add_argument("--limit", type=int, help="at most this many terms per case")
    p.add_argument("--paraphrases", type=int, default=2, help="restated pairs per term")
    p.add_argument("--generate", type=int, default=4, help="restatements drafted per proposal")
    p.add_argument("--judges", type=int, default=3, help="equivalence judges per proposal")
    p.add_argument("--replicates", type=int, default=1, help="repeats of the canonical prompt")
    p.add_argument("--restate-effort", default="medium", help="effort for restating and judging")
    p.add_argument("--workers", type=int, default=8, help="concurrent requests")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="build tables from stored responses only")
    p.set_defaults(func=cmd_paraphrase_pilot)

    p = sub.add_parser(
        "backend-check",
        help="ask Phase 2's prompts for one patent through the configured backend and "
        "compare the answers with Phase 2 and its replicate (rebuild step 1)",
    )
    p.add_argument("--scoring", type=Path, default=Path("data/pilot/scoring"))
    p.add_argument(
        "--stability",
        type=Path,
        default=Path("data/pilot/stability"),
        help="Phase 3 output, for the identical-prompt replicate",
    )
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/backend_check"))
    p.add_argument("--patent", action="append", help="repeatable; default: 7975241")
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument(
        "--verify", action="store_true", help="only check that the prompts match Phase 2's"
    )
    p.add_argument("--offline", action="store_true", help="compare stored responses only")
    p.add_argument("--raw-bodies", type=Path, help="Claude Code backend: log raw requests here")
    p.set_defaults(func=cmd_backend_check)

    p = sub.add_parser(
        "instrument-tests",
        help="test the instrument on answers known without rulings: planted definitions, "
        "repeated examples, framing swaps, order invariance, prior anchors (rebuild step 2)",
    )
    p.add_argument("--scoring", type=Path, default=Path("data/pilot/scoring"))
    p.add_argument(
        "--stability",
        type=Path,
        default=Path("data/pilot/stability"),
        help="Phase 3 output, for the identical-prompt replicate",
    )
    p.add_argument("--data", type=Path, default=Path("data/pilot"), help="pilot terms and cases")
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/instrument"))
    p.add_argument("--patent", action="append", help="repeatable; default: 7975241")
    p.add_argument("--condition", action="append", help="repeatable; default: every condition")
    p.add_argument("--skip-anchors", action="store_true", help="leave out the prior anchors")
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument("--max-requests", type=int, help="ask at most this many new requests")
    p.add_argument("--allow-api", action="store_true", help="let the API backend spend credit")
    p.add_argument(
        "--dry-run", action="store_true", help="count requests and write the edited passages"
    )
    p.add_argument("--offline", action="store_true", help="read stored responses only")
    p.set_defaults(func=cmd_instrument_tests)

    p = sub.add_parser(
        "rebuild-pilot",
        help="score the pilot's proposals with the rebuilt core (rebuild step 3)",
    )
    p.add_argument(
        "--scoring", type=Path, default=Path("data/pilot/scoring"), help="Phase 2's plan"
    )
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/rebuild"))
    p.add_argument("--patent", action="append", help="repeatable; default: every planned patent")
    p.add_argument("--term", action="append", help="repeatable; default: every planned term")
    p.add_argument(
        "--prosecution",
        type=Path,
        action="append",
        help="repeatable; prosecution passages (prosecution-pilot's or ipr-pilot's "
        "passages.parquet)",
    )
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument("--max-requests", type=int, help="ask at most this many new requests")
    p.add_argument("--allow-api", action="store_true", help="let the API backend spend credit")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="read stored responses only")
    p.add_argument(
        "--responses",
        type=Path,
        help="stored answers to read and add to (default: OUT/responses); another run's "
        "folder lets requests it already asked be served from disk",
    )
    p.add_argument(
        "--reversed-priors",
        action="store_true",
        help="step 4: only ask the priors again with each agent's candidates reversed",
    )
    p.add_argument(
        "--holistic",
        action="store_true",
        help="only ask each agent, after reading the whole patent, which option the court adopts",
    )
    p.add_argument(
        "--priors-only",
        action="store_true",
        help="only ask the first five agents' two priors on every term (D2's forecast a)",
    )
    p.set_defaults(func=cmd_rebuild_pilot)

    p = sub.add_parser(
        "contest-pilot",
        help="read litigated and unlitigated claim terms blind (dispersion study, Part L)",
    )
    p.add_argument("--data", type=Path, default=Path("data/pilot"), help="terms.parquet's folder")
    p.add_argument(
        "--scoring", type=Path, default=Path("data/pilot/rebuild_plain"), help="the plan's folder"
    )
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/contest"))
    p.add_argument(
        "--prosecution",
        type=Path,
        action="append",
        help="repeatable; prosecution passages (prosecution-pilot's passages.parquet)",
    )
    p.add_argument("--agents", type=int, default=5, help="agents per reading")
    p.add_argument(
        "--rerun-share", type=float, default=0.25, help="share of patents a second set rereads"
    )
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument("--max-requests", type=int, help="ask at most this many new requests")
    p.add_argument("--allow-api", action="store_true", help="let the API backend spend credit")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="read stored responses only")
    p.add_argument("--responses", type=Path, help="stored answers (default: OUT/responses)")
    p.set_defaults(func=cmd_contest_pilot)

    p = sub.add_parser(
        "mismatch-spans",
        help="parallel spec terms and mismatch flags for every phrase the dispersion study read",
    )
    p.add_argument("--units", type=Path, required=True, help="parquet: unit_id, patent_no, text")
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/absent/mismatch"))
    p.add_argument("--agents", type=int, default=5, help="agents per patent")
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument("--max-requests", type=int, help="ask at most this many new requests")
    p.add_argument("--allow-api", action="store_true", help="let the API backend spend credit")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="read stored responses only")
    p.add_argument("--responses", type=Path, help="stored answers (default: OUT/responses)")
    p.set_defaults(func=cmd_mismatch_spans)

    p = sub.add_parser(
        "agreed-terms",
        help="Task C: what agreed constructions rest on; a blind check of named terms' records",
    )
    p.add_argument("--per-term", type=Path, required=True, help="exports/pilot_per_term_v2.csv")
    p.add_argument("--spans", type=Path, required=True, help="Task B's claim spans")
    p.add_argument("--data", type=Path, default=Path("data"), help="the runs' data directory")
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--ptab-papers", type=Path, help="parquet of PTAB papers (kind, path)")
    p.add_argument("--out", type=Path, default=Path("data/agreed"))
    p.add_argument("--judges", type=int, default=3, help="judges per term")
    p.add_argument("--excerpts-only", action="store_true", help="read the papers, judge nothing")
    p.add_argument("--judge-effort", default="medium", help="the judges' effort")
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument("--max-requests", type=int, help="ask at most this many new requests")
    p.add_argument("--allow-api", action="store_true", help="let the API backend spend credit")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="read stored responses only")
    p.add_argument("--responses", type=Path, help="stored answers (default: OUT/responses)")
    p.set_defaults(func=cmd_agreed_terms)

    p = sub.add_parser(
        "prosecution-pilot",
        help="read the planned patents' file wrappers for statements on disputed terms",
    )
    p.add_argument(
        "--scoring", type=Path, default=Path("data/pilot/scoring"), help="Phase 2's plan"
    )
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/prosecution"))
    p.add_argument("--patent", action="append", help="repeatable; default: every planned patent")
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument("--max-requests", type=int, help="ask at most this many new requests")
    p.add_argument("--allow-api", action="store_true", help="let the API backend spend credit")
    p.add_argument("--dry-run", action="store_true", help="list and download the papers only")
    p.add_argument("--offline", action="store_true", help="read stored responses only")
    p.set_defaults(func=cmd_prosecution_pilot)

    p = sub.add_parser(
        "ipr-pilot",
        help="read the patent owner's IPR papers for statements on disputed terms",
    )
    p.add_argument(
        "--scoring", type=Path, default=Path("data/pilot/scoring"), help="Phase 2's plan"
    )
    p.add_argument(
        "--cases",
        type=Path,
        default=Path("data/pilot/cases.parquet"),
        help="cases table; papers filed on or after a patent's first order are left out",
    )
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/ipr"))
    p.add_argument("--patent", action="append", help="repeatable; default: every planned patent")
    p.add_argument("--workers", type=int, default=5, help="concurrent requests")
    p.add_argument("--max-requests", type=int, help="ask at most this many new requests")
    p.add_argument("--allow-api", action="store_true", help="let the API backend spend credit")
    p.add_argument("--dry-run", action="store_true", help="list and download the papers only")
    p.add_argument("--offline", action="store_true", help="read stored responses only")
    p.set_defaults(func=cmd_ipr_pilot)

    p = sub.add_parser(
        "candidates-pilot",
        help="generate, merge, and check candidate constructions for the pilot (Phase 4)",
    )
    p.add_argument("--data", type=Path, default=Path("data/pilot"))
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument("--out", type=Path, default=Path("data/pilot/candidates"))
    p.add_argument("--case", action="append", help="repeatable; default: every pilot case")
    p.add_argument("--limit", type=int, help="at most this many terms per case")
    p.add_argument("--generators", type=int, default=2, help="generating agents, from the config")
    p.add_argument("--judges", type=int, default=3, help="dedupe and coverage judges")
    p.add_argument(
        "--majority", type=float, default=0.5, help="judge share a merge or match must exceed"
    )
    p.add_argument("--judge-effort", default="medium", help="effort for dedupe and coverage")
    p.add_argument("--workers", type=int, default=8, help="concurrent requests")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="build tables from stored responses only")
    p.set_defaults(func=cmd_candidates_pilot)

    p = sub.add_parser(
        "rounds-pilot",
        help="score expanded candidate sets round by round until they settle (Phase 4)",
    )
    p.add_argument("--data", type=Path, default=Path("data/pilot"))
    p.add_argument("--raw", type=Path, default=Path("data/raw"), help="download cache")
    p.add_argument(
        "--scoring",
        type=Path,
        default=Path("data/pilot/scoring"),
        help="Phase 2 output, for its channel votes",
    )
    p.add_argument("--out", type=Path, default=Path("data/pilot/rounds"))
    p.add_argument(
        "--reuse",
        action="append",
        type=Path,
        help="repeatable: a responses folder whose stored answers to reuse",
    )
    p.add_argument("--case", action="append", help="repeatable; default: every pilot case")
    p.add_argument("--limit", type=int, help="at most this many terms per case")
    p.add_argument(
        "--ruled-only", action="store_true", help="only terms whose ruling the coverage check reads"
    )
    p.add_argument("--generators", type=int, default=5, help="rounds, one generating agent each")
    p.add_argument("--regime", default="phillips", help="regime for the stopping rule")
    p.add_argument("--judges", type=int, default=3, help="dedupe and coverage judges")
    p.add_argument("--majority", type=float, default=0.5)
    p.add_argument("--judge-effort", default="medium", help="effort for dedupe and coverage")
    p.add_argument("--workers", type=int, default=8, help="concurrent requests")
    p.add_argument("--dry-run", action="store_true", help="plan only")
    p.add_argument("--offline", action="store_true", help="build tables from stored responses only")
    p.set_defaults(func=cmd_rounds_pilot)

    p = sub.add_parser("aggregate", help="posteriors and λ sweep from stored tables")
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path)
    p.add_argument("--regime", action="append", help="repeatable; default: every regime")
    p.add_argument(
        "--check",
        action="store_true",
        help="recompute and compare with the stored posteriors instead of writing",
    )
    p.set_defaults(func=cmd_aggregate)

    p = sub.add_parser(
        "diagnose", help="dispersion, paraphrase, loop, channel, and SNR diagnostics"
    )
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path)
    p.add_argument("--regime", default="phillips")
    p.set_defaults(func=cmd_diagnose)

    p = sub.add_parser(
        "recall-probe",
        help="ask whether a model remembers the pilot's rulings, with the case named and withheld",
    )
    p.add_argument("--data", type=Path, default=Path("data/pilot"))
    p.add_argument("--out", type=Path, default=Path("data/pilot/recall_probe"))
    p.add_argument(
        "--model", action="append", help="repeatable; default: the configured scoring model"
    )
    p.add_argument("--effort", default="high", help="effort for every model")
    p.add_argument(
        "--cutoff", default="2026-07-01", help="orders on or after this date form the control"
    )
    p.add_argument("--limit", type=int, help="at most this many terms per case")
    p.add_argument("--workers", type=int, default=8, help="concurrent requests")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="build tables from stored responses only")
    p.add_argument("--plan", type=Path, help="planned terms with claims (default: DATA/candidates)")
    p.add_argument(
        "--labels", type=Path, help="D2's labels (heldout-labels) instead of adopted_from"
    )
    p.set_defaults(func=cmd_recall_probe)

    p = sub.add_parser(
        "heldout-labels", help="D2: coverage judges label each ruling against the two proposals"
    )
    p.add_argument("--data", type=Path, default=Path("data/heldout"), help="parse-pilot output")
    p.add_argument("--plan", type=Path, default=Path("data/heldout/scoring/plan.parquet"))
    p.add_argument("--out", type=Path, default=Path("data/heldout/labels"))
    p.add_argument("--judges", type=int, default=3)
    p.add_argument("--majority", type=float, default=0.5)
    p.add_argument("--judge-effort", default="medium")
    p.add_argument("--workers", type=int, default=8, help="concurrent requests")
    p.add_argument("--offline", action="store_true", help="build tables from stored responses only")
    p.set_defaults(func=cmd_heldout_labels)

    p = sub.add_parser("heldout-report", help="D2: the recall screen, the splits and the main test")
    p.add_argument("--data", type=Path, default=Path("data/heldout"))
    p.add_argument("--scoring", type=Path, default=Path("data/heldout/scoring"))
    p.add_argument("--labels", type=Path, default=Path("data/heldout/labels/labels.parquet"))
    p.add_argument("--probe", type=Path, default=Path("data/heldout/recall_probe/results.parquet"))
    p.add_argument("--out", type=Path, default=Path("data/heldout/report"))
    p.set_defaults(func=cmd_heldout_report)

    p = sub.add_parser(
        "joint-pilot",
        help="score a term's whole candidate set in one request per agent",
    )
    p.add_argument(
        "--data",
        type=Path,
        default=Path("data/pilot/rounds_rebuild"),
        help="a rounds-pilot output: candidates, plan, passages, priors, measurements",
    )
    p.add_argument("--out", type=Path, default=Path("data/pilot/joint"))
    p.add_argument("--term", action="append", required=True, help="repeatable")
    p.add_argument("--model", help="default: the configured scoring model")
    p.add_argument("--effort", default="high")
    p.add_argument("--agents", type=int, default=10, help="with --design reference, half per party")
    p.add_argument(
        "--design",
        choices=["centered", "reference"],
        default="centered",
        help="center every passage's scores, or score against a party's proposal",
    )
    p.add_argument(
        "--pairwise",
        action="store_true",
        help="also rescore the stored pairs with the pairwise prompt and the same agents",
    )
    p.add_argument(
        "--regime", action="append", default=None, help="repeatable; default: every regime"
    )
    p.add_argument("--workers", type=int, default=8, help="concurrent requests")
    p.add_argument("--dry-run", action="store_true", help="count requests only")
    p.add_argument("--offline", action="store_true", help="build tables from stored responses only")
    p.set_defaults(func=cmd_joint_pilot)

    p = sub.add_parser("demo", help="run the pipeline on a synthetic term")
    p.add_argument("--out", type=Path, default=Path("data/demo"))
    p.set_defaults(func=cmd_demo)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
