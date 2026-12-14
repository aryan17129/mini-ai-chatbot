"""Modular async LLM client supporting Google Gemini, OpenAI-compatible APIs, and Demo Mode."""

import asyncio
from collections.abc import AsyncIterator
import json
from typing import Any

import httpx

from backend.config import Settings


class LLMError(Exception):
    """Structured error raised when an LLM provider call fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _extract_error_message(raw_body: bytes, status_code: int) -> str:
    """Safely extract a readable error message from an upstream API response."""
    try:
        data = json.loads(raw_body.decode("utf-8", errors="replace"))
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])
            if isinstance(err, str):
                return err
            if data.get("message"):
                return str(data["message"])
    except Exception:
        pass

    if status_code in (401, 403):
        return "Authentication failed. Please check your API key in the .env file."
    if status_code == 404:
        return "The configured LLM model or endpoint was not found."
    if status_code == 429:
        return "Rate limit or quota exceeded. Please wait a moment and try again."
    return f"LLM provider returned HTTP {status_code}."


def _build_demo_reply(messages: list[dict[str, Any]]) -> str:
    """Create a helpful, markdown-formatted demo response when no API key is configured."""
    last_user_msg = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            last_user_msg = str(msg.get("content", "")).strip()
            break

    lower = last_user_msg.lower()
    history_turns = sum(1 for m in messages if m.get("role") == "user")

    if any(word in lower for word in ("hello", "hi", "hey", "greetings")):
        return (
            "Hello! I'm **Mini AI Chatbot**, running in **Demo Mode** because no live API key is configured yet.\n\n"
            "You can test every feature right now:\n"
            "- **Real-time streaming** typing animation\n"
            "- **Conversation history** saved in the sidebar\n"
            "- **Dark & Light themes** via the top-right toggle\n"
            "- **Copy responses** with one click\n\n"
            "To connect live Google Gemini responses, add your `GEMINI_API_KEY` to `.env` and restart the server."
        )

    if any(word in lower for word in ("code", "python", "javascript", "function", "example", "api")):
        return (
            "Here is a clean Python example using **FastAPI** to demonstrate syntax formatting and code copying:\n\n"
            "```python\n"
            "from fastapi import FastAPI\n\n"
            "app = FastAPI()\n\n"
            "@app.get('/ping')\n"
            "async def ping():\n"
            "    return {'status': 'ok', 'message': 'Pong!'}\n"
            "```\n\n"
            "You can click **Copy** on the code block or on this message bubble. "
            "Configure `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env` whenever you're ready for live AI answers."
        )

    return (
        f"**Demo Mode Response** (turn #{history_turns} in this conversation)\n\n"
        f"You asked:\n> {last_user_msg}\n\n"
        "Everything in the full-stack pipeline—FastAPI backend, SQLite persistence, SSE streaming, "
        "timestamps, and Markdown rendering—is running end-to-end.\n\n"
        "To switch from Demo Mode to live LLM answers:\n"
        "1. Open the `.env` file in the project root.\n"
        "2. Set `GEMINI_API_KEY=your_actual_key` (or `LLM_PROVIDER=openai` with `OPENAI_API_KEY`).\n"
        "3. Restart the backend server."
    )


class LLMClient:
    """Unified streaming client for Gemini, OpenAI-compatible APIs, and Demo Mode."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def stream_response(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        """Yield incremental text chunks from the configured LLM backend."""
        if self.settings.use_demo_mode:
            async for chunk in self._stream_demo(messages):
                yield chunk
            return

        if not self.settings.is_api_key_configured:
            raise LLMError(
                "No API key configured. Add GEMINI_API_KEY or OPENAI_API_KEY to your .env file.",
                status_code=400,
            )

        if self.settings.llm_provider == "openai":
            async for chunk in self._stream_openai(messages):
                yield chunk
        else:
            async for chunk in self._stream_gemini(messages):
                yield chunk

    async def _stream_demo(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        reply = _build_demo_reply(messages)
        words = reply.split(" ")
        for idx, word in enumerate(words):
            chunk = word if idx == 0 else f" {word}"
            yield chunk
            await asyncio.sleep(0.022)

    async def _stream_gemini(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        base = self.settings.llm_base_url or "https://generativelanguage.googleapis.com/v1beta"
        url = f"{base}/models/{self.settings.llm_model}:streamGenerateContent?alt=sse"

        contents = [
            {
                "role": "model" if msg["role"] == "assistant" else "user",
                "parts": [{"text": msg["content"]}],
            }
            for msg in messages
        ]

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": 0.7},
        }
        if self.settings.system_prompt:
            payload["system_instruction"] = {"parts": [{"text": self.settings.system_prompt}]}

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.settings.gemini_api_key,
        }

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=15.0)) as client:
                async with client.stream("POST", url, json=payload, headers=headers) as response:
                    if response.status_code >= 400:
                        raw = await response.aread()
                        raise LLMError(
                            _extract_error_message(raw, response.status_code),
                            status_code=response.status_code,
                        )

                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        candidates = event.get("candidates") or []
                        if not candidates:
                            continue
                        parts = (candidates[0].get("content") or {}).get("parts") or []
                        for part in parts:
                            text = part.get("text")
                            if text:
                                yield text
        except LLMError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMError("The AI service timed out. Please try again.", status_code=504) from exc
        except httpx.RequestError as exc:
            raise LLMError(
                f"Network error contacting Gemini API: {exc.__class__.__name__}.",
                status_code=502,
            ) from exc

    async def _stream_openai(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        base = self.settings.llm_base_url or "https://api.openai.com/v1"
        url = f"{base}/chat/completions"

        formatted: list[dict[str, str]] = []
        if self.settings.system_prompt:
            formatted.append({"role": "system", "content": self.settings.system_prompt})
        for msg in messages:
            formatted.append({"role": msg["role"], "content": msg["content"]})

        payload = {
            "model": self.settings.llm_model,
            "messages": formatted,
            "stream": True,
        }
        headers = {"Content-Type": "application/json"}
        if self.settings.openai_api_key:
            headers["Authorization"] = f"Bearer {self.settings.openai_api_key}"

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=15.0)) as client:
                async with client.stream("POST", url, json=payload, headers=headers) as response:
                    if response.status_code >= 400:
                        raw = await response.aread()
                        raise LLMError(
                            _extract_error_message(raw, response.status_code),
                            status_code=response.status_code,
                        )

                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        choices = event.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield content
        except LLMError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMError("The AI service timed out. Please try again.", status_code=504) from exc
        except httpx.RequestError as exc:
            raise LLMError(
                f"Network error contacting OpenAI-compatible API: {exc.__class__.__name__}.",
                status_code=502,
            ) from exc
