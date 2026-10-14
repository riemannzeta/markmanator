"""Load the versioned YAML configuration and fingerprint it."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG = "default.yaml"


@dataclass(frozen=True)
class Config:
    """A resolved configuration and its content hash."""

    data: dict[str, Any]
    source: str

    @property
    def hash(self) -> str:
        canonical = json.dumps(self.data, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()[:16]

    @property
    def channels(self) -> list[str]:
        return list(self.data["channels"])

    def regime(self, name: str) -> dict[str, Any]:
        try:
            return self.data["regimes"][name]
        except KeyError:
            known = ", ".join(self.data["regimes"])
            raise KeyError(f"unknown regime {name!r}; known: {known}") from None

    def __getitem__(self, key: str) -> Any:
        return self.data[key]


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(path: str | Path | None = None) -> Config:
    """Load the packaged defaults, overlaid by the YAML file at `path` if given."""
    text = resources.files(__package__).joinpath(DEFAULT_CONFIG).read_text()
    data = yaml.safe_load(text)
    source = f"package:{DEFAULT_CONFIG}"
    if path is not None:
        override = yaml.safe_load(Path(path).read_text()) or {}
        data = _merge(data, override)
        source = f"{source}+{path}"
    validate(data)
    return Config(data=data, source=source)


def validate(data: dict[str, Any]) -> None:
    """Fail early on configurations the pipeline cannot interpret."""
    channels = set(data["channels"])
    for name, regime in data["regimes"].items():
        missing = channels - set(regime["lambda"])
        extra = set(regime["lambda"]) - channels
        if missing or extra:
            raise ValueError(
                f"regime {name}: λ table must cover exactly the channels "
                f"(missing {sorted(missing)}, unknown {sorted(extra)})"
            )
        for left, op, right in regime.get("constraints", []):
            if op not in (">", "~", "="):
                raise ValueError(f"regime {name}: unknown constraint operator {op!r}")
            named = (left,) if op == "=" else (left, right)
            for ch in named:
                if ch not in channels:
                    raise ValueError(f"regime {name}: constraint names unknown channel {ch!r}")
            if op == "=" and not isinstance(right, int | float):
                raise ValueError(f"regime {name}: '=' needs a number, got {right!r}")


def secret(name: str) -> str:
    """An environment credential, stripped of whitespace and one pair of matching quotes.

    `.env` editors differ on whether `KEY="value"` keeps the quotes; an API
    would reject a quoted key.
    """
    value = os.environ.get(name, "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    return value
