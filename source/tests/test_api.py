import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app.api.feedback_store import FeedbackStore
from app.api.main import app
from app.config import get_settings

ADMIN_HEADERS = {"X-Admin-Token": "secret-token"}
REFUSAL = "Tôi không tìm thấy thông tin này trong tài liệu hiện có."


def _text_file(name: str, text: str) -> dict:
    return {"file": (name, text.encode(), "text/plain")}


@pytest.fixture
def client(pipeline, tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "secret-token")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    app.state.pipeline = pipeline
    app.state.feedback = FeedbackStore(tmp_path / "feedback.db")
    with TestClient(app) as test_client:
        yield test_client
    del app.state.pipeline
    del app.state.feedback
    get_settings.cache_clear()


def test_ready_indexed_store_returns_chunk_count(client):
    body = client.get("/ready").json()
    assert body["status"] == "ready" and body["chunks"] >= 2


def test_chat_valid_question_returns_answer_with_sources(client):
    response = client.post("/api/chat", json={"question": "Mỗi học phần bao nhiêu tín chỉ?"})
    body = response.json()
    assert response.status_code == 200
    assert "tín chỉ" in body["answer"] and len(body["sources"]) == 2


def test_chat_empty_question_returns_422(client):
    assert client.post("/api/chat", json={"question": ""}).status_code == 422


def test_chat_stream_emits_sources_tokens_done(client):
    response = client.post("/api/chat/stream", json={"question": "Đăng ký tối thiểu?"})
    events = [json.loads(line) for line in response.text.splitlines() if line]
    assert events[0]["type"] == "sources" and events[-1]["type"] == "done"
    assert any(event["type"] == "token" for event in events)


def test_chat_stream_answer_not_refusal_done_not_refused(client):
    response = client.post("/api/chat/stream", json={"question": "Đăng ký tối thiểu?"})
    done = json.loads(response.text.splitlines()[-1])
    assert done["refused"] is False


def test_chat_refusal_answer_returns_no_sources(client, pipeline):
    pipeline.llm = FakeListChatModel(responses=[REFUSAL])
    body = client.post("/api/chat", json={"question": "Thời tiết Hà Nội?"}).json()
    assert body["answer"] == REFUSAL and body["sources"] == []


def test_chat_stream_refusal_answer_done_marked_refused(client, pipeline):
    pipeline.llm = FakeListChatModel(responses=[REFUSAL])
    response = client.post("/api/chat/stream", json={"question": "Thời tiết Hà Nội?"})
    done = json.loads(response.text.splitlines()[-1])
    assert done["type"] == "done" and done["refused"] is True


def test_upload_without_token_returns_401(client):
    files = _text_file("a.txt", "Nội dung quy định nội bộ mới ban hành năm nay.")
    assert client.post("/api/documents", files=files).status_code == 401


def test_upload_with_token_indexes_document(client):
    files = _text_file("quy_dinh_moi.txt", "Điều 1. Nhân viên được nghỉ phép 12 ngày mỗi năm.")
    response = client.post("/api/documents", files=files, headers=ADMIN_HEADERS)
    assert response.status_code == 201 and response.json()["chunks"] >= 1
    sources = [item["source"] for item in client.get("/api/documents").json()]
    assert "quy_dinh_moi.txt" in sources


def test_upload_unsupported_type_returns_415(client):
    files = {"file": ("x.exe", b"MZ", "application/octet-stream")}
    response = client.post("/api/documents", files=files, headers=ADMIN_HEADERS)
    assert response.status_code == 415


def test_feedback_valid_rating_returns_201(client):
    payload = {"question": "Q?", "answer": "A", "rating": "up"}
    assert client.post("/api/feedback", json=payload).status_code == 201


def test_metrics_endpoint_exposes_docqa_metrics(client):
    client.post("/api/chat", json={"question": "Mỗi học phần bao nhiêu tín chỉ?"})
    assert "docqa_questions_total" in client.get("/metrics").text
