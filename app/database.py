from __future__ import annotations

from pathlib import Path
import aiosqlite


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self.connection: aiosqlite.Connection | None = None

    async def initialize(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = await aiosqlite.connect(self.path)
        self.connection.row_factory = aiosqlite.Row
        await self.connection.execute("PRAGMA journal_mode=WAL")
        await self.connection.execute("PRAGMA foreign_keys=ON")
        await self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                model TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_messages_user_id_id
                ON messages(user_id, id DESC);
            """
        )
        await self.connection.commit()

    def _db(self) -> aiosqlite.Connection:
        if self.connection is None:
            raise RuntimeError("Database is not initialized")
        return self.connection

    async def touch_user(self, user_id: int, username: str | None, first_name: str) -> None:
        db = self._db()
        await db.execute(
            """INSERT INTO users(user_id, username, first_name)
               VALUES (?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 username=excluded.username,
                 first_name=excluded.first_name,
                 updated_at=CURRENT_TIMESTAMP""",
            (user_id, username, first_name),
        )
        await db.commit()

    async def add_message(self, user_id: int, role: str, content: str) -> None:
        db = self._db()
        await db.execute(
            "INSERT INTO messages(user_id, role, content) VALUES (?, ?, ?)",
            (user_id, role, content),
        )
        await db.commit()

    async def get_context(self, user_id: int, limit: int) -> list[dict[str, str]]:
        cursor = await self._db().execute(
            "SELECT role, content FROM messages WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]

    async def get_model(self, user_id: int, default: str) -> str:
        cursor = await self._db().execute(
            "SELECT model FROM users WHERE user_id=?", (user_id,)
        )
        row = await cursor.fetchone()
        await cursor.close()
        return (row["model"] if row and row["model"] else default)

    async def set_model(self, user_id: int, model: str) -> None:
        await self._db().execute(
            "UPDATE users SET model=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
            (model, user_id),
        )
        await self._db().commit()

    async def clear_history(self, user_id: int) -> None:
        await self._db().execute("DELETE FROM messages WHERE user_id=?", (user_id,))
        await self._db().commit()

    async def stats(self) -> tuple[int, int]:
        db = self._db()
        users = await (await db.execute("SELECT COUNT(*) FROM users")).fetchone()
        messages = await (await db.execute("SELECT COUNT(*) FROM messages")).fetchone()
        return int(users[0]), int(messages[0])

    async def close(self) -> None:
        if self.connection is not None:
            await self.connection.close()
            self.connection = None
