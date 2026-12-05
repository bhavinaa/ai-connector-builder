"""Load and fill the versioned prompt templates in prompts/<version>/ (DD-09)."""

from __future__ import annotations

from string import Template

from connector_eval.types import REPO_ROOT

PROMPT_VERSION = "v1"
PROMPTS_DIR = REPO_ROOT / "prompts"


def render(name: str, version: str = PROMPT_VERSION, **values: object) -> str:
    """Fill `prompts/<version>/<name>.md`. Raises KeyError if a placeholder is missing."""
    template = Template((PROMPTS_DIR / version / f"{name}.md").read_text())
    return template.substitute({k: str(v) for k, v in values.items()})
