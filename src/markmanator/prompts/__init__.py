"""Versioned prompt templates. A prompt's id carries a hash of its text."""

from __future__ import annotations

import hashlib
from importlib import resources
from string import Template


def load(name: str) -> tuple[Template, str]:
    """Return the template and its id, `name@<sha256 prefix>`."""
    text = resources.files(__package__).joinpath(f"{name}.md").read_text()
    return Template(text), f"{name}@{hashlib.sha256(text.encode()).hexdigest()[:8]}"
