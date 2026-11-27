"""Đồng bộ prompt registry (configs/prompts/*.yaml) lên MLflow Prompt Registry.

YAML trong Git là nguồn sự thật (review qua Pull Request); MLflow lưu lịch sử version,
alias (production/staging) và liên kết với các run đánh giá Ragas.

Usage:
    python scripts/register_prompts.py
"""

from __future__ import annotations

import os
import re

import yaml
from eval_common import logger, setup_logging

from app.config import get_settings

_PLACEHOLDER = re.compile(r"(?<!\{)\{(\w+)\}(?!\})")


def to_mlflow_template(text: str) -> str:
    """LangChain dùng {var}, MLflow dùng {{var}}."""
    return _PLACEHOLDER.sub(r"{{\1}}", text)


MAX_SCANNED_VERSIONS = 200


def existing_versions(name: str) -> dict[str, int]:
    """Map source_version (v1, v2...) -> số version MLflow đã đăng ký."""
    import mlflow.genai

    found: dict[str, int] = {}
    for number in range(1, MAX_SCANNED_VERSIONS + 1):
        prompt = mlflow.genai.load_prompt(name, version=number, allow_missing=True)
        if prompt is None:
            break
        found[prompt.tags.get("source_version", "")] = number
    return found


def main() -> None:
    setup_logging()
    import mlflow
    import mlflow.genai

    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    for path in sorted(get_settings().prompts_dir.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        name = f"docqa-{spec['name']}"
        version_numbers = existing_versions(name)
        for version, body in spec["versions"].items():
            if version in version_numbers:
                continue
            template = [
                {"role": "system", "content": to_mlflow_template(body["system"])},
                {"role": "user", "content": to_mlflow_template(body["human"])},
            ]
            registered = mlflow.genai.register_prompt(
                name=name,
                template=template,
                commit_message=body.get("note", ""),
                tags={"source_version": version, "created": str(body.get("created", ""))},
            )
            version_numbers[version] = registered.version
            logger.info("%s %s -> MLflow version %s", name, version, registered.version)
        for alias, version in spec.get("aliases", {}).items():
            mlflow.genai.set_prompt_alias(name, alias, version_numbers[version])
            logger.info("%s alias %s -> %s", name, alias, version)


if __name__ == "__main__":
    main()
