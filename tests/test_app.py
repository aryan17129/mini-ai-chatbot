"""End-to-end tests for Mini AI Chatbot backend and API endpoints."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import pytest

from backend.config import Settings
from backend.llm_client import LLMError
from backend.main import create_app


def make_test_settings(tmp_path: Path, **overrides) -> Settings:
    defaults = {
        "llm_provider": "gemini",
        "llm_model": "gemini-3.5-flash-lite",
        "gemini_api_key": "",
        "openai_api_key": "",
        "llm_base_url": "",
        "system_prompt": "You are a test assistant.",
        "demo_mode": "auto",
        "host": "127.0.0.1",
        "port": 8000,
        "db_path": tmp_path / "test_chat.db",
        "max_context_messages": 6,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_health_never_exposes_api_key(tmp_path: Path) -> None:
    secret = "super-secret-gemini-key-12345"
    app = create_app(make_test_settings(tmp_path, gemini_api_key=secret, demo_mode="false"))
    client = TestClient(app)

    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["api_key_configured"] is True
    assert body["demo_mode"] is False
    assert secret not in res.text


def test_frontend_assets_served(tmp_path: Path) -> None:
    app = create_app(make_test_settings(tmp_path))
    client = TestClient(app)

    index = client.get("/")
    assert index.status_code == 200
    assert "Mini AI Chatbot" in index.text

    css = client.get("/static/css/styles.css")
    assert css.status_code == 200

    js = client.get("/static/js/app.js")
    assert js.status_code == 200


def test_chat_lifecycle_and_persistence(tmp_path: Path) -> None:
    app = create_app(make_test_settings(tmp_path, demo_mode="true"))
    client = TestClient(app)

    # Start a chat via non-streaming endpoint
    chat_res = client.post("/api/chat", json={"message": "Hello chatbot!"})
    assert chat_res.status_code == 200
    payload = chat_res.json()
    conv_id = payload["conversation"]["id"]
    assert payload["user_message"]["content"] == "Hello chatbot!"
    assert "Demo Mode" in payload["assistant_message"]["content"]

    # Sidebar list includes conversation
    list_res = client.get("/api/conversations")
    assert list_res.status_code == 200
    convs = list_res.json()["conversations"]
    assert len(convs) == 1
    assert convs[0]["id"] == conv_id
    assert convs[0]["message_count"] == 2

    # Clear current conversation
    clear_res = client.post(f"/api/conversations/{conv_id}/clear")
    assert clear_res.status_code == 200

    conv_res = client.get(f"/api/conversations/{conv_id}")
    assert conv_res.status_code == 200
    assert conv_res.json()["messages"] == []

    # Delete conversation
    del_res = client.delete(f"/api/conversations/{conv_id}")
    assert del_res.status_code == 200
    assert client.get(f"/api/conversations/{conv_id}").status_code == 404


def test_streaming_chat_sse_and_retry(tmp_path: Path) -> None:
    app = create_app(make_test_settings(tmp_path, demo_mode="true"))
    client = TestClient(app)

    with client.stream("POST", "/api/chat/stream", json={"message": "Show me python code"}) as res:
        assert res.status_code == 200
        events = []
        for line in res.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))

    types = [e["type"] for e in events]
    assert types[0] == "start"
    assert "delta" in types
    assert types[-1] == "done"

    conv_id = events[0]["conversation"]["id"]
    full_reply = events[-1]["assistant_message"]["content"]
    assert "```python" in full_reply

    # Retrying the same message with retry=True should not duplicate user message
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"conversation_id": conv_id, "message": "Follow up", "retry": False},
    ) as res:
        assert res.status_code == 200

    # Simulate failed call then retry
    with patch.object(
        app.state.llm_client,
        "stream_response",
        side_effect=LLMError("Rate limit exceeded", status_code=429),
    ):
        with client.stream(
            "POST",
            "/api/chat/stream",
            json={"conversation_id": conv_id, "message": "Will retry this"},
        ) as err_res:
            err_events = [
                json.loads(line[5:].strip())
                for line in err_res.iter_lines()
                if line.startswith("data:")
            ]
            assert any(e["type"] == "error" and e["status"] == 429 for e in err_events)

    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"conversation_id": conv_id, "message": "Will retry this", "retry": True},
    ) as retry_res:
        assert retry_res.status_code == 200

    msgs = client.get(f"/api/conversations/{conv_id}").json()["messages"]
    retry_user_msgs = [m for m in msgs if m["role"] == "user" and m["content"] == "Will retry this"]
    assert len(retry_user_msgs) == 1


def test_validation_and_missing_key_error(tmp_path: Path) -> None:
    app = create_app(make_test_settings(tmp_path, demo_mode="false", gemini_api_key=""))
    client = TestClient(app)

    # Blank message rejected by Pydantic
    blank_res = client.post("/api/chat", json={"message": "   "})
    assert blank_res.status_code == 422

    # Missing conversation ID returns 404
    missing_conv = client.post("/api/chat", json={"conversation_id": "nonexistent", "message": "Hi"})
    assert missing_conv.status_code == 404

    # Missing API key returns clear 400 error when demo_mode=false
    no_key_res = client.post("/api/chat", json={"message": "Hi"})
    assert no_key_res.status_code == 400
    assert "API key" in no_key_res.json()["detail"]


def test_long_conversation_context_window(tmp_path: Path) -> None:
    app = create_app(make_test_settings(tmp_path, demo_mode="true", max_context_messages=4))
    client = TestClient(app)

    conv_id = None
    for idx in range(5):
        res = client.post("/api/chat", json={"conversation_id": conv_id, "message": f"Turn {idx}"})
        assert res.status_code == 200
        conv_id = res.json()["conversation"]["id"]

    # All 10 messages (5 user + 5 assistant) stored in SQLite
    all_msgs = app.state.storage.get_messages(conv_id)
    assert len(all_msgs) == 10

    # Context query capped at max_context_messages=4 (most recent 4)
    recent_msgs = app.state.storage.get_messages(conv_id, limit=4)
    assert len(recent_msgs) == 4
    assert recent_msgs[0]["content"] == "Turn 3"
    assert recent_msgs[-2]["content"] == "Turn 4"
