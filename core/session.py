import json
import aiosqlite
from datetime import datetime
from config import DB_PATH
from core.character import Character


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS characters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                character_id INTEGER,
                keeper_state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (character_id) REFERENCES characters(id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS event_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
        """)
        await db.commit()


async def save_character(character: Character) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        now = datetime.now().isoformat()
        data = json.dumps(character.to_dict(), ensure_ascii=False)
        if character.id:
            await db.execute(
                "UPDATE characters SET name=?, data=?, updated_at=? WHERE id=?",
                (character.name, data, now, character.id),
            )
            await db.commit()
            return character.id
        else:
            cursor = await db.execute(
                "INSERT INTO characters (name, data, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (character.name, data, now, now),
            )
            await db.commit()
            return cursor.lastrowid


async def load_character(character_id: int) -> Character | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM characters WHERE id=?", (character_id,)) as cursor:
            row = await cursor.fetchone()
            if row:
                data = json.loads(row["data"])
                char = Character.from_dict(data)
                char.id = row["id"]
                return char
    return None


async def list_characters() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT id, name, created_at, updated_at FROM characters ORDER BY updated_at DESC") as cursor:
            rows = await cursor.fetchall()
            return [{"id": r["id"], "name": r["name"], "created_at": r["created_at"], "updated_at": r["updated_at"]} for r in rows]


async def delete_character(character_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM characters WHERE id=?", (character_id,))
        await db.commit()


async def save_session(name: str, character_id: int | None, keeper_state: dict) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        now = datetime.now().isoformat()
        state_json = json.dumps(keeper_state, ensure_ascii=False)
        cursor = await db.execute(
            "INSERT INTO sessions (name, character_id, keeper_state, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (name, character_id, state_json, now, now),
        )
        await db.commit()
        return cursor.lastrowid


async def load_session(session_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)) as cursor:
            row = await cursor.fetchone()
            if row:
                return {
                    "id": row["id"],
                    "name": row["name"],
                    "character_id": row["character_id"],
                    "keeper_state": json.loads(row["keeper_state"]),
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
    return None


async def list_sessions() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, name, character_id, created_at, updated_at FROM sessions ORDER BY updated_at DESC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [
                {"id": r["id"], "name": r["name"], "character_id": r["character_id"],
                 "created_at": r["created_at"], "updated_at": r["updated_at"]}
                for r in rows
            ]


async def delete_session(session_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM event_log WHERE session_id=?", (session_id,))
        await db.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        await db.commit()


async def append_event(event_type: str, payload: dict, session_id: int | None = None) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        now = datetime.now().isoformat()
        cursor = await db.execute(
            "INSERT INTO event_log (session_id, event_type, payload, created_at) VALUES (?, ?, ?, ?)",
            (session_id, event_type, json.dumps(payload, ensure_ascii=False), now),
        )
        await db.commit()
        return cursor.lastrowid


async def list_events(session_id: int | None = None, limit: int = 200) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if session_id is None:
            query = "SELECT * FROM event_log ORDER BY id DESC LIMIT ?"
            params = (limit,)
        else:
            query = "SELECT * FROM event_log WHERE session_id=? ORDER BY id DESC LIMIT ?"
            params = (session_id, limit)
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [
                {
                    "id": r["id"],
                    "session_id": r["session_id"],
                    "type": r["event_type"],
                    "payload": json.loads(r["payload"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
