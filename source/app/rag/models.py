"""Factory tạo Embedding model và Chat LLM theo key khai báo trong params.yaml.

Các provider HuggingFace (PhoBERT, E5) cần torch nên chỉ import lazy - image API
production không cài torch, chỉ dùng embedding qua Ollama/OpenAI.
"""

from __future__ import annotations

from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel

from app.config import get_settings, load_params

OLLAMA_CONTEXT_TOKENS = 8192
# Chặn vòng lặp sinh vô hạn (đã gặp ở Llama 3.1/Mistral: >100k ký tự, ~13 phút/câu);
# câu trả lời hợp lệ dài nhất quan sát được < 2.000 ký tự, tức dưới ~700 token.
OLLAMA_MAX_OUTPUT_TOKENS = 1024
DEEPSEEK_BASE_URL = "https://api.deepseek.com"


class ModelConfigError(ValueError):
    """Key mô hình không tồn tại hoặc thiếu API key."""


class PrefixedEmbeddings(Embeddings):
    """Bọc embedding để thêm tiền tố (E5) hoặc tách từ tiếng Việt (PhoBERT).

    PhoBERT được huấn luyện trên văn bản đã tách từ (word-segmented, vd
    "sinh_viên"), nên input phải được tách từ trước giống lúc huấn luyện.
    """

    def __init__(
        self,
        inner: Embeddings,
        query_prefix: str = "",
        passage_prefix: str = "",
        word_segment: bool = False,
    ) -> None:
        self.inner = inner
        self.query_prefix = query_prefix
        self.passage_prefix = passage_prefix
        self.word_segment = word_segment

    def _prepare(self, text: str, prefix: str) -> str:
        if self.word_segment:
            from pyvi import ViTokenizer  # lazy: chỉ cần khi chạy PhoBERT

            text = ViTokenizer.tokenize(text)
        return prefix + text

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.inner.embed_documents(
            [self._prepare(text, self.passage_prefix) for text in texts]
        )

    def embed_query(self, text: str) -> list[float]:
        return self.inner.embed_query(self._prepare(text, self.query_prefix))


def _get_model_config(section: str, key: str) -> dict[str, Any]:
    configs = load_params()[section]
    if key not in configs:
        raise ModelConfigError(f"Không có '{key}' trong params.yaml [{section}]")
    return configs[key]


def _require(value: str | None, name: str) -> str:
    if not value:
        raise ModelConfigError(f"Thiếu biến môi trường {name}")
    return value


def get_embeddings(key: str) -> Embeddings:
    config = _get_model_config("embeddings", key)
    settings = get_settings()
    provider = config["provider"]
    if provider == "ollama":
        from langchain_ollama import OllamaEmbeddings

        inner: Embeddings = OllamaEmbeddings(
            model=config["model"], base_url=settings.ollama_base_url
        )
    elif provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        inner = OpenAIEmbeddings(
            model=config["model"],
            api_key=_require(settings.openai_api_key, "OPENAI_API_KEY"),
        )
    elif provider == "huggingface":
        from langchain_huggingface import HuggingFaceEmbeddings

        inner = HuggingFaceEmbeddings(
            model_name=config["model"],
            encode_kwargs={"normalize_embeddings": True},
        )
    else:
        raise ModelConfigError(f"Provider embedding không hỗ trợ: {provider}")
    return PrefixedEmbeddings(
        inner,
        query_prefix=config.get("query_prefix", ""),
        passage_prefix=config.get("passage_prefix", ""),
        word_segment=config.get("word_segment", False),
    )


def get_chat_model(key: str, temperature: float = 0.1) -> BaseChatModel:
    config = _get_model_config("llms", key)
    settings = get_settings()
    provider = config["provider"]
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        # reasoning=False: tắt chế độ "thinking" của Qwen3 để giảm latency
        return ChatOllama(
            model=config["model"],
            base_url=settings.ollama_base_url,
            temperature=temperature,
            num_ctx=OLLAMA_CONTEXT_TOKENS,
            num_predict=OLLAMA_MAX_OUTPUT_TOKENS,
            reasoning=False,
        )
    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=config["model"],
            temperature=temperature,
            google_api_key=_require(settings.google_api_key, "GOOGLE_API_KEY"),
        )
    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=config["model"],
            temperature=temperature,
            api_key=_require(settings.openai_api_key, "OPENAI_API_KEY"),
        )
    if provider == "deepseek":
        from langchain_openai import ChatOpenAI

        # API tương thích OpenAI; tắt thinking (mặc định bật) vì judge chỉ cần trả JSON
        # ngắn, thinking làm chậm và tốn token output
        return ChatOpenAI(
            model=config["model"],
            temperature=temperature,
            base_url=DEEPSEEK_BASE_URL,
            api_key=_require(settings.deepseek_api_key, "DEEPSEEK_API_KEY"),
            extra_body={"thinking": {"type": "disabled"}},
        )
    raise ModelConfigError(f"Provider LLM không hỗ trợ: {provider}")
