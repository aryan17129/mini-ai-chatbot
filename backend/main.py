"""FastAPI application entry point for Mini AI Chatbot."""

from collections.abc import AsyncIterator
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from backend.config import BASE_DIR, Settings, get_settings
from backend.llm_client import LLMClient, LLMError
from backend.storage import ChatStorage


class ChatRequest(BaseModel):
    """Payload for sending a user chat message."""

    message: str = Field(..., min_length=1, max_length=16000)
    conversation_id: str | None = Field(default=None)
    retry: bool = Field(default=False)

    @field_validator("message")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Message cannot be empty.")
        return trimmed


class CreateConversationRequest(BaseModel):
    """Payload for creating a new conversation."""

    title: str = Field(default="New Chat", max_length=100)


def _sse_event(payload: dict[str, Any]) -> str:
    """Format a dictionary as a Server-Sent Events data frame."""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = custom_settings or get_settings()
    storage = ChatStorage(settings.db_path)
    llm_client = LLMClient(settings)
    frontend_dir = BASE_DIR / "frontend"

    app = FastAPI(
        title="Mini AI Chatbot",
        description="Lightweight full-stack AI chatbot powered by FastAPI and LLM APIs.",
        version="1.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.settings = settings
    app.state.storage = storage
    app.state.llm_client = llm_client

    @app.get("/api/health")
    async def health_check() -> dict[str, Any]:
        """Return non-sensitive runtime status for the UI status badge."""
        return {
            "status": "ok",
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "api_key_configured": settings.is_api_key_configured,
            "demo_mode": settings.use_demo_mode,
        }

    @app.get("/api/conversations")
    async def list_conversations() -> dict[str, Any]:
        return {"conversations": storage.list_conversations()}

    @app.post("/api/conversations", status_code=201)
    async def create_conversation(body: CreateConversationRequest | None = None) -> dict[str, Any]:
        title = (body.title.strip() if body and body.title.strip() else "New Chat")
        conv = storage.create_conversation(title=title)
        return {"conversation": conv}

    @app.get("/api/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str) -> dict[str, Any]:
        conv = storage.get_conversation(conversation_id)
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        messages = storage.get_messages(conversation_id)
        return {"conversation": conv, "messages": messages}

    @app.post("/api/conversations/{conversation_id}/clear")
    async def clear_conversation(conversation_id: str) -> dict[str, Any]:
        cleared = storage.clear_conversation(conversation_id)
        if not cleared:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conv = storage.get_conversation(conversation_id)
        return {"status": "cleared", "conversation": conv}

    @app.delete("/api/conversations/{conversation_id}")
    async def delete_conversation(conversation_id: str) -> dict[str, Any]:
        deleted = storage.delete_conversation(conversation_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return {"status": "deleted", "id": conversation_id}

    @app.delete("/api/conversations")
    async def delete_all_conversations() -> dict[str, Any]:
        count = storage.delete_all_conversations()
        return {"status": "deleted", "count": count}

    def _prepare_chat_turn(body: ChatRequest) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        if body.conversation_id:
            conv = storage.get_conversation(body.conversation_id)
            if conv is None:
                raise HTTPException(status_code=404, detail="Conversation not found.")
        else:
            conv = storage.create_conversation()

        user_msg = None
        if body.retry:
            existing = storage.get_messages(conv["id"], limit=1)
            if existing and existing[-1]["role"] == "user" and existing[-1]["content"] == body.message:
                user_msg = existing[-1]

        if user_msg is None:
            user_msg = storage.add_message(conv["id"], "user", body.message)

        history = storage.get_messages(conv["id"], limit=settings.max_context_messages)
        updated_conv = storage.get_conversation(conv["id"]) or conv
        return updated_conv, user_msg, history

    @app.post("/api/chat")
    async def chat_once(body: ChatRequest) -> dict[str, Any]:
        """Non-streaming chat completion endpoint."""
        conv, user_msg, history = _prepare_chat_turn(body)
        chunks: list[str] = []
        try:
            async for chunk in llm_client.stream_response(history):
                chunks.append(chunk)
        except LLMError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

        full_text = "".join(chunks).strip()
        if not full_text:
            raise HTTPException(status_code=502, detail="The AI returned an empty response.")

        assistant_msg = storage.add_message(conv["id"], "assistant", full_text)
        updated_conv = storage.get_conversation(conv["id"]) or conv
        return {
            "conversation": updated_conv,
            "user_message": user_msg,
            "assistant_message": assistant_msg,
            "demo_mode": settings.use_demo_mode,
        }

    @app.post("/api/chat/stream")
    async def chat_stream(body: ChatRequest, request: Request) -> StreamingResponse:
        """Stream assistant response tokens in real time via Server-Sent Events."""
        conv, user_msg, history = _prepare_chat_turn(body)

        async def event_generator() -> AsyncIterator[str]:
            yield _sse_event(
                {
                    "type": "start",
                    "conversation": conv,
                    "user_message": user_msg,
                    "demo_mode": settings.use_demo_mode,
                }
            )

            collected: list[str] = []
            try:
                async for chunk in llm_client.stream_response(history):
                    if await request.is_disconnected():
                        break
                    collected.append(chunk)
                    yield _sse_event({"type": "delta", "content": chunk})

                full_text = "".join(collected).strip()
                if not full_text:
                    yield _sse_event(
                        {
                            "type": "error",
                            "error": "The AI returned an empty response.",
                            "status": 502,
                        }
                    )
                    return

                assistant_msg = storage.add_message(conv["id"], "assistant", full_text)
                updated_conv = storage.get_conversation(conv["id"]) or conv
                yield _sse_event(
                    {
                        "type": "done",
                        "conversation": updated_conv,
                        "user_message": user_msg,
                        "assistant_message": assistant_msg,
                    }
                )
            except LLMError as exc:
                yield _sse_event(
                    {
                        "type": "error",
                        "error": exc.message,
                        "status": exc.status_code,
                    }
                )
            except Exception:
                yield _sse_event(
                    {
                        "type": "error",
                        "error": "Unexpected server error while generating response.",
                        "status": 500,
                    }
                )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    if frontend_dir.exists():
        app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

        @app.get("/")
        async def serve_index() -> FileResponse:
            return FileResponse(str(frontend_dir / "index.html"))

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    cfg = get_settings()
    uvicorn.run("backend.main:app", host=cfg.host, port=cfg.port, reload=True)
