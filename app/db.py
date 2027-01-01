from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Small SQLite persistence layer for conversations and documents."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
                content TEXT NOT NULL,
                provider TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                content_type TEXT,
                char_count INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                text TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id);
            CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id, position);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # -- conversations -----------------------------------------------------
    def create_conversation(self, title: str = "محادثة جديدة") -> dict[str, Any]:
        now = _now()
        cur = self._conn.execute(
            "INSERT INTO conversations(title, created_at, updated_at) VALUES (?, ?, ?)",
            (title[:120] or "محادثة جديدة", now, now),
        )
        self._conn.commit()
        return self.get_conversation(int(cur.lastrowid), include_messages=False)

    def list_conversations(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def get_conversation(
        self, conversation_id: int, include_messages: bool = True
    ) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        if include_messages:
            result["messages"] = self.list_messages(conversation_id)
        return result

    def delete_conversation(self, conversation_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def add_message(
        self, conversation_id: int, role: str, content: str, provider: str | None = None
    ) -> dict[str, Any]:
        now = _now()
        cur = self._conn.execute(
            "INSERT INTO messages(conversation_id, role, content, provider, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (conversation_id, role, content, provider, now),
        )
        self._conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id)
        )
        self._conn.commit()
        row = self._conn.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_messages(self, conversation_id: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # -- documents ---------------------------------------------------------
    def add_document(self, filename: str, content_type: str | None, chunks: list[str]) -> dict[str, Any]:
        char_count = sum(len(c) for c in chunks)
        cur = self._conn.execute(
            "INSERT INTO documents(filename, content_type, char_count, created_at) VALUES (?, ?, ?, ?)",
            (filename, content_type, char_count, _now()),
        )
        document_id = int(cur.lastrowid)
        self._conn.executemany(
            "INSERT INTO chunks(document_id, position, text) VALUES (?, ?, ?)",
            [(document_id, i, text) for i, text in enumerate(chunks)],
        )
        self._conn.commit()
        return self.get_document(document_id)

    def get_document(self, document_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["chunk_count"] = self._conn.execute(
            "SELECT COUNT(*) FROM chunks WHERE document_id = ?", (document_id,)
        ).fetchone()[0]
        return result

    def list_documents(self) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM documents ORDER BY id DESC").fetchall()
        return [self.get_document(int(r["id"])) for r in rows]

    def delete_document(self, document_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def all_chunks(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT chunks.id, chunks.document_id, chunks.position, chunks.text,
                   documents.filename
            FROM chunks JOIN documents ON documents.id = chunks.document_id
            ORDER BY chunks.id
            """
        ).fetchall()
        return [dict(r) for r in rows]
