"""Phase 0: probe whether each data source is reachable and accepts our credentials.

The probe sends one GET to each configured endpoint and reports the HTTP
status. It never prints credentials, and it never calls PACER, which charges
per page.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

from markmanator.config import Config


@dataclass(frozen=True)
class Probe:
    source: str
    url: str
    credential: str  # "set", "missing", or "n/a"
    status: str  # HTTP status code, or the transport error
    verdict: str


def _verdict(code: int | None, has_token: bool) -> str:
    if code is None:
        return "unreachable (network policy or outage)"
    if 200 <= code < 300:
        return "reachable, authorized" if has_token else "reachable without credentials"
    if code in (401, 403):
        return "reachable, credentials rejected" if has_token else "reachable, needs credentials"
    if code == 429:
        return "reachable, rate limited"
    return f"reachable, unexpected status {code}"


def probe_sources(config: Config, timeout: float = 15.0) -> list[Probe]:
    results = []
    for name, src in config["sources"].items():
        if "base_url" not in src:
            continue
        url = src["base_url"] + src.get("probe_path", "")
        token = os.environ.get(src["token_env"], "") if src.get("token_env") else ""
        headers = {}
        if token:
            scheme = src.get("auth_scheme")
            headers[src["auth_header"]] = f"{scheme} {token}" if scheme else token
        code, status = None, ""
        try:
            response = httpx.get(url, headers=headers, timeout=timeout)
            code, status = response.status_code, str(response.status_code)
        except httpx.HTTPError as exc:
            status = type(exc).__name__
        results.append(
            Probe(
                source=name,
                url=url,
                credential="set" if token else "missing",
                status=status,
                verdict=_verdict(code, bool(token)),
            )
        )
        for host in src.get("download_hosts", []):
            try:
                response = httpx.get(f"https://{host}/", timeout=timeout)
                status, verdict = str(response.status_code), "reachable (downloads)"
            except httpx.HTTPError as exc:
                status, verdict = type(exc).__name__, "unreachable: allow this host for downloads"
            results.append(Probe(f"{name} files", host, "n/a", status, verdict))
    key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
    results.append(
        Probe(
            source="anthropic",
            url="(not called)",
            credential="set" if key else "missing",
            status="-",
            verdict=(
                "credential present"
                if key
                else "no env credential; set ANTHROPIC_API_KEY or run `ant auth login`"
            ),
        )
    )
    return results
