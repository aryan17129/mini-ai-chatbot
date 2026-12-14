"""SQLite persistence layer for chat conversations and message history."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any
import uuid


def _utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


def _make_title(text: str, max_len: int = 44) -> str:
    """Derive a concise sidebar title from the first user message."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return "New Chat"
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


class ChatStorage:
    """Thread-safe SQLite store for conversations and messages."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id)
                        REFERENCES conversations(id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conv_created
                    ON messages(conversation_id, created_at);
                """
            )

    def create_conversation(self, title: str = "New Chat") -> dict[str, Any]:
        """Create and return a new empty conversation."""
        conv_id = str(uuid.uuid4())
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (conv_id, title, now, now),
            )
        return {
            "id": conv_id,
            "title": title,
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
        }

    def list_conversations(self) -> list[dict[str, Any]]:
        """List all conversations ordered by most recently updated."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    c.id,
                    c.title,
                    c.created_at,
                    c.updated_at,
                    COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        """Fetch a single conversation metadata dict, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, title, created_at, updated_at
                FROM conversations
                WHERE id = ?
                """,
                (conversation_id,),
            ).fetchone()
        return dict(row) if row else None

    def get_messages(self, conversation_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        """Fetch ordered messages for a conversation (optionally limited to most recent N)."""
        with self._connect() as conn:
            if limit is not None and limit > 0:
                rows = conn.execute(
                    """
                    SELECT id, conversation_id, role, content, created_at
                    FROM (
                        SELECT id, conversation_id, role, content, created_at, rowid AS _rid
                        FROM messages
                        WHERE conversation_id = ?
                        ORDER BY created_at DESC, rowid DESC
                        LIMIT ?
                    )
                    ORDER BY created_at ASC, _rid ASC
                    """,
                    (conversation_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, conversation_id, role, content, created_at
                    FROM messages
                    WHERE conversation_id = ?
                    ORDER BY created_at ASC, rowid ASC
                    """,
                    (conversation_id,),
                ).fetchall()
        return [dict(row) for row in rows]

    def add_message(self, conversation_id: str, role: str, content: str) -> dict[str, Any]:
        """Insert a message and update conversation timestamp (and title if first user message)."""
        msg_id = str(uuid.uuid4())
        now = _utc_now_iso()
        with self._connect() as conn:
            conv = conn.execute(
                "SELECT id, title FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if conv is None:
                raise KeyError(f"Conversation '{conversation_id}' not found")

            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM messages WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            is_first_message = count_row["cnt"] == 0

            conn.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (msg_id, conversation_id, role, content, now),
            )

            new_title = (
                _make_title(content)
                if is_first_message and role == "user" and conv["title"] == "New Chat"
                else conv["title"]
            )
            conn.execute(
                """
                UPDATE conversations
                SET title = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, now, conversation_id),
            )

        return {
            "id": msg_id,
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "created_at": now,
        }

    def clear_conversation(self, conversation_id: str) -> bool:
        """Delete all messages in a conversation and reset its title to New Chat."""
        now = _utc_now_iso()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if row is None:
                return False
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            conn.execute(
                "UPDATE conversations SET title = 'New Chat', updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        return True

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation and all its messages."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM conversations WHERE id = ?",
                (conversation_id,),
            )
        return cursor.rowcount > 0

    def delete_all_conversations(self) -> int:
        """Delete every conversation and message."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM conversations")
        return cursor.rowcount
