"""Cấu hình ứng dụng: biến môi trường (secret, URL) + params.yaml (tham số RAG)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Giá trị đọc từ env / .env; không chứa tham số mô hình (để ở params.yaml)."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    params_file: Path = ROOT_DIR / "configs" / "params.yaml"
    prompts_dir: Path = ROOT_DIR / "configs" / "prompts"
    data_dir: Path = ROOT_DIR / "data"
    chroma_dir: Path = ROOT_DIR / "data" / "chroma"
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: str | None = None
    google_api_key: str | None = None
    deepseek_api_key: str | None = None
    admin_token: str | None = None
    cors_origins: str = "*"
    # Cho phép override model production mà không sửa params.yaml (vd: A/B test)
    rag_llm: str | None = None
    rag_embedding: str | None = None
    # Chỉ dùng cho script đánh giá (không cần trong image API)
    hf_home: str | None = None
    mlflow_tracking_uri: str | None = None

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def load_document_titles() -> dict[str, str]:
    path = get_settings().params_file.parent / "document_titles.yaml"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def header_titles(contextual_header: bool) -> dict[str, str] | None:
    """Tham số titles cho split_documents: None = tắt contextual chunk header."""
    return load_document_titles() if contextual_header else None


@lru_cache
def load_params(params_file: Path | None = None) -> dict[str, Any]:
    path = params_file or get_settings().params_file
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)
