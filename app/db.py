from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

LEGACY_OWNER = "guest:legacy"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """SQLite persistence with per-owner (user or guest) data isolation."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._migrate()

    # -- schema ------------------------------------------------------------
    def _columns(self, table: str) -> set[str]:
        return {row[1] for row in self._conn.execute(f"PRAGMA table_info({table})")}

    def _add_column(self, table: str, definition: str) -> None:
        name = definition.split()[0]
        if name not in self._columns(table):
            self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")

    def _migrate(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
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
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_key TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'manual',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(owner_key, key)
            );
            """
        )
        # v2 columns, added in place so v1 databases keep working.
        self._add_column("conversations", f"owner_key TEXT NOT NULL DEFAULT '{LEGACY_OWNER}'")
        self._add_column("conversations", "summary TEXT NOT NULL DEFAULT ''")
        self._add_column("messages", "model TEXT")
        self._add_column("messages", "feedback INTEGER")
        self._add_column("documents", f"owner_key TEXT NOT NULL DEFAULT '{LEGACY_OWNER}'")
        self._add_column("documents", "kind TEXT NOT NULL DEFAULT 'text'")
        self._add_column("documents", "status TEXT NOT NULL DEFAULT 'indexed'")
        self._add_column("documents", "metadata_json TEXT NOT NULL DEFAULT '{}'")
        self._conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
                ON messages(conversation_id, id);
            CREATE INDEX IF NOT EXISTS idx_chunks_document
                ON chunks(document_id, position);
            CREATE INDEX IF NOT EXISTS idx_conversations_owner
                ON conversations(owner_key, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_documents_owner
                ON documents(owner_key, id DESC);
            CREATE INDEX IF NOT EXISTS idx_memories_owner
                ON memories(owner_key, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- users & sessions --------------------------------------------------
    def create_user(self, email: str, display_name: str, password_hash: str) -> dict[str, Any]:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO users(email, display_name, password_hash, created_at) "
                "VALUES (?, ?, ?, ?)",
                (email, display_name[:80], password_hash, _now()),
            )
            self._conn.commit()
            return self.get_user(int(cur.lastrowid))  # type: ignore[return-value]

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, email, display_name, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE email = ?", (email,)
            ).fetchone()
            return dict(row) if row else None

    def create_session(self, token_hash: str, user_id: int, days: int) -> None:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions(token_hash, user_id, created_at, expires_at) "
                "VALUES (?, ?, ?, ?)",
                (token_hash, user_id, now.isoformat(), (now + timedelta(days=days)).isoformat()),
            )
            self._conn.commit()

    def user_for_session(self, token_hash: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT users.id, users.email, users.display_name, users.created_at,
                       sessions.expires_at
                FROM sessions JOIN users ON users.id = sessions.user_id
                WHERE sessions.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] <= _now():
                self._conn.execute(
                    "DELETE FROM sessions WHERE token_hash = ?", (token_hash,)
                )
                self._conn.commit()
                return None
            result = dict(row)
            result.pop("expires_at", None)
            return result

    def delete_session(self, token_hash: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
            self._conn.commit()

    def claim_guest_data(self, guest_owner: str, user_owner: str) -> None:
        """Move a guest workspace into the account after register/login."""
        if not guest_owner.startswith("guest:") or guest_owner == user_owner:
            return
        with self._lock:
            for table in ("conversations", "documents"):
                self._conn.execute(
                    f"UPDATE {table} SET owner_key = ? WHERE owner_key = ?",
                    (user_owner, guest_owner),
                )
            # Memories: keep existing account facts, add guest-only ones.
            self._conn.execute(
                """
                INSERT OR IGNORE INTO memories(owner_key, key, value, source, created_at, updated_at)
                SELECT ?, key, value, source, created_at, updated_at
                FROM memories WHERE owner_key = ?
                """,
                (user_owner, guest_owner),
            )
            self._conn.execute("DELETE FROM memories WHERE owner_key = ?", (guest_owner,))
            self._conn.commit()

    # -- conversations -----------------------------------------------------
    def create_conversation(
        self, title: str = "محادثة جديدة", owner_key: str = LEGACY_OWNER
    ) -> dict[str, Any]:
        now = _now()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO conversations(title, owner_key, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                (title[:120] or "محادثة جديدة", owner_key, now, now),
            )
            self._conn.commit()
            return self.get_conversation(
                int(cur.lastrowid), owner_key=owner_key, include_messages=False
            )  # type: ignore[return-value]

    def list_conversations(
        self, owner_key: str = LEGACY_OWNER, query: str = ""
    ) -> list[dict[str, Any]]:
        with self._lock:
            if query.strip():
                like = f"%{query.strip()}%"
                rows = self._conn.execute(
                    """
                    SELECT DISTINCT conversations.* FROM conversations
                    LEFT JOIN messages ON messages.conversation_id = conversations.id
                    WHERE conversations.owner_key = ?
                      AND (conversations.title LIKE ? OR messages.content LIKE ?)
                    ORDER BY conversations.updated_at DESC, conversations.id DESC
                    """,
                    (owner_key, like, like),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM conversations WHERE owner_key = ? "
                    "ORDER BY updated_at DESC, id DESC",
                    (owner_key,),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_conversation(
        self,
        conversation_id: int,
        owner_key: str = LEGACY_OWNER,
        include_messages: bool = True,
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM conversations WHERE id = ? AND owner_key = ?",
                (conversation_id, owner_key),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            if include_messages:
                result["messages"] = self.list_messages(conversation_id)
            return result

    def delete_conversation(
        self, conversation_id: int, owner_key: str = LEGACY_OWNER
    ) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM conversations WHERE id = ? AND owner_key = ?",
                (conversation_id, owner_key),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def rename_conversation(
        self, conversation_id: int, title: str, owner_key: str = LEGACY_OWNER
    ) -> dict[str, Any] | None:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? "
                "WHERE id = ? AND owner_key = ?",
                (title[:120], _now(), conversation_id, owner_key),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
            return self.get_conversation(
                conversation_id, owner_key=owner_key, include_messages=False
            )

    def set_conversation_summary(self, conversation_id: int, summary: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE conversations SET summary = ? WHERE id = ?",
                (summary[:2000], conversation_id),
            )
            self._conn.commit()

    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        provider: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        now = _now()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO messages(conversation_id, role, content, provider, model, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (conversation_id, role, content, provider, model, now),
            )
            self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return dict(row)

    def list_messages(self, conversation_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def set_message_feedback(
        self, message_id: int, feedback: int, owner_key: str = LEGACY_OWNER
    ) -> dict[str, Any] | None:
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE messages SET feedback = ?
                WHERE id = ? AND conversation_id IN (
                    SELECT id FROM conversations WHERE owner_key = ?
                )
                """,
                (feedback, message_id, owner_key),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
            row = self._conn.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
            return dict(row)

    # -- memories ----------------------------------------------------------
    def list_memories(self, owner_key: str = LEGACY_OWNER) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM memories WHERE owner_key = ? ORDER BY updated_at DESC",
                (owner_key,),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_memory(
        self,
        owner_key: str,
        key: str,
        value: str,
        source: str = "manual",
    ) -> dict[str, Any]:
        now = _now()
        key = key.strip()[:80]
        value = value.strip()[:1000]
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO memories(owner_key, key, value, source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_key, key) DO UPDATE SET
                    value = excluded.value,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                (owner_key, key, value, source, now, now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM memories WHERE owner_key = ? AND key = ?",
                (owner_key, key),
            ).fetchone()
            return dict(row)

    def delete_memory(self, memory_id: int, owner_key: str = LEGACY_OWNER) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE id = ? AND owner_key = ?",
                (memory_id, owner_key),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # -- documents ---------------------------------------------------------
    def add_document(
        self,
        filename: str,
        content_type: str | None,
        chunks: list[str],
        owner_key: str = LEGACY_OWNER,
        kind: str = "text",
        status: str = "indexed",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        char_count = sum(len(c) for c in chunks)
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO documents(
                    filename, content_type, char_count, owner_key, kind, status,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    content_type,
                    char_count,
                    owner_key,
                    kind,
                    status,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    _now(),
                ),
            )
            document_id = int(cur.lastrowid)
            self._conn.executemany(
                "INSERT INTO chunks(document_id, position, text) VALUES (?, ?, ?)",
                [(document_id, i, text) for i, text in enumerate(chunks)],
            )
            self._conn.commit()
            return self.get_document(document_id, owner_key=owner_key)  # type: ignore[return-value]

    def get_document(
        self, document_id: int, owner_key: str = LEGACY_OWNER
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM documents WHERE id = ? AND owner_key = ?",
                (document_id, owner_key),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["chunk_count"] = self._conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE document_id = ?", (document_id,)
            ).fetchone()[0]
            try:
                result["metadata"] = json.loads(result.pop("metadata_json") or "{}")
            except json.JSONDecodeError:
                result["metadata"] = {}
            return result

    def list_documents(self, owner_key: str = LEGACY_OWNER) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM documents WHERE owner_key = ? ORDER BY id DESC",
                (owner_key,),
            ).fetchall()
            return [
                self.get_document(int(r["id"]), owner_key=owner_key)  # type: ignore[misc]
                for r in rows
            ]

    def delete_document(self, document_id: int, owner_key: str = LEGACY_OWNER) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM documents WHERE id = ? AND owner_key = ?",
                (document_id, owner_key),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def document_text(
        self, document_id: int, owner_key: str = LEGACY_OWNER
    ) -> tuple[dict[str, Any], str] | None:
        document = self.get_document(document_id, owner_key=owner_key)
        if document is None:
            return None
        with self._lock:
            rows = self._conn.execute(
                "SELECT text FROM chunks WHERE document_id = ? ORDER BY position",
                (document_id,),
            ).fetchall()
        return document, "\n\n".join(row["text"] for row in rows)

    def all_chunks(
        self,
        owner_key: str = LEGACY_OWNER,
        document_ids: list[int] | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            sql = """
                SELECT chunks.id, chunks.document_id, chunks.position, chunks.text,
                       documents.filename
                FROM chunks JOIN documents ON documents.id = chunks.document_id
                WHERE documents.owner_key = ?
            """
            params: list[Any] = [owner_key]
            if document_ids:
                placeholders = ",".join("?" for _ in document_ids)
                sql += f" AND documents.id IN ({placeholders})"
                params.extend(document_ids)
            sql += " ORDER BY chunks.id"
            rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
