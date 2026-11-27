"""Prompt registry dạng file YAML có version + alias (production/staging)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from langchain_core.prompts import ChatPromptTemplate


class PromptNotFoundError(KeyError):
    pass


@dataclass(frozen=True)
class PromptVersion:
    name: str
    version: str
    system: str
    human: str

    def to_template(self) -> ChatPromptTemplate:
        return ChatPromptTemplate.from_messages([("system", self.system), ("human", self.human)])


def load_prompt(prompts_dir: Path, name: str, ref: str = "production") -> PromptVersion:
    """Lấy prompt theo alias (production/staging) hoặc version cụ thể (v1, v2...)."""
    path = prompts_dir / f"{name}.yaml"
    if not path.exists():
        raise PromptNotFoundError(f"Không có prompt '{name}' tại {path}")
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    version = spec.get("aliases", {}).get(ref, ref)
    if version not in spec["versions"]:
        raise PromptNotFoundError(f"Prompt '{name}' không có version '{version}'")
    body = spec["versions"][version]
    return PromptVersion(name, version, body["system"], body["human"])
