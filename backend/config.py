"""Application configuration loaded securely from environment variables."""

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration for the chatbot backend."""

    llm_provider: str
    llm_model: str
    gemini_api_key: str
    openai_api_key: str
    llm_base_url: str
    system_prompt: str
    demo_mode: str
    host: str
    port: int
    db_path: Path
    max_context_messages: int = 30

    @property
    def active_api_key(self) -> str:
        """Return the API key for the configured provider."""
        if self.llm_provider == "openai":
            return self.openai_api_key
        return self.gemini_api_key

    @property
    def is_api_key_configured(self) -> bool:
        """Return True if a usable API key (or custom local base URL) is present."""
        if self.llm_provider == "openai" and self.llm_base_url and "localhost" in self.llm_base_url:
            return True
        return bool(self.active_api_key.strip())

    @property
    def use_demo_mode(self) -> bool:
        """Determine whether to route responses through the built-in demo responder."""
        mode = self.demo_mode.lower()
        if mode == "true":
            return True
        if mode == "false":
            return False
        return not self.is_api_key_configured


def get_settings() -> Settings:
    """Read fresh settings from environment variables."""
    load_dotenv(BASE_DIR / ".env", override=False)

    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider not in {"gemini", "openai"}:
        provider = "gemini"

    default_model = "gemini-3.5-flash-lite" if provider == "gemini" else "gpt-4o-mini"
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()

    db_env = os.getenv("CHATBOT_DB_PATH", "").strip()
    db_path = Path(db_env) if db_env else (BASE_DIR / "data" / "chatbot.db")

    return Settings(
        llm_provider=provider,
        llm_model=os.getenv("LLM_MODEL", default_model).strip() or default_model,
        gemini_api_key=gemini_key,
        openai_api_key=openai_key,
        llm_base_url=os.getenv("LLM_BASE_URL", "").strip().rstrip("/"),
        system_prompt=os.getenv(
            "SYSTEM_PROMPT",
            "You are a helpful, concise, and intelligent AI assistant. Format responses clearly using Markdown when appropriate.",
        ).strip(),
        demo_mode=os.getenv("DEMO_MODE", "auto").strip().lower(),
        host=os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=int(os.getenv("PORT", "8000")),
        db_path=db_path,
    )
