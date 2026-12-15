"""Shared SQLite helpers for dashboard + MCP — MUST use the same path everywhere."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def get_db_path() -> str:
    """Resolve SQLite path. Prefer explicit env so deploys can use a persistent disk.
    On Render without MILKYWAY_DB, falls back to /var/data if present, else /tmp (ephemeral).
    Locally always uses the project milkyway.db so restarts do not create a second empty DB.
    """
    if os.environ.get("MILKYWAY_DB"):
        return os.environ["MILKYWAY_DB"]
    if os.environ.get("DATABASE_PATH"):
        return os.environ["DATABASE_PATH"]
    if os.environ.get("RENDER") or os.environ.get("RENDER_EXTERNAL_URL"):
        # Prefer persistent disk mount if the operator attached one
        for candidate in ("/var/data/milkyway.db", "/data/milkyway.db", "/opt/render/project/src/milkyway.db"):
            parent = Path(candidate).parent
            if parent.exists() or candidate.startswith("/opt/render"):
                try:
                    parent.mkdir(parents=True, exist_ok=True)
                    return candidate
                except Exception:
                    continue
        return "/tmp/milkyway/milkyway.db"
    return str(ROOT / "milkyway.db")


def connect() -> sqlite3.Connection:
    path = get_db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_app_tables(conn: sqlite3.Connection | None = None):
    own = conn is None
    if own:
        conn = connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id TEXT UNIQUE,
                title TEXT NOT NULL,
                content TEXT,
                source_ai TEXT,
                project TEXT,
                namespace TEXT,
                user_id INTEGER,
                hub_pushed INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS connected_ais (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                status TEXT DEFAULT 'offline',
                last_sync TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT,
                file_type TEXT DEFAULT 'text',
                project TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT,
                tags TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS mcp_connections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                endpoint TEXT,
                status TEXT DEFAULT 'disconnected',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT DEFAULT 'Explorer',
                role TEXT DEFAULT 'Administrator',
                photo TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS automations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                trigger_type TEXT,
                action TEXT,
                status TEXT DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'admin',
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS namespaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                namespace_id TEXT UNIQUE,
                name TEXT NOT NULL,
                kind TEXT DEFAULT 'general',
                description TEXT,
                user_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS memory_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (memory_id) REFERENCES memories(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_memory_chunks_memory_id ON memory_chunks(memory_id);
            """
        )
        conn.commit()
        # Migrate memories columns if missing (existing DBs)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(memories)").fetchall()}
        if "memory_id" not in cols:
            try:
                conn.execute("ALTER TABLE memories ADD COLUMN memory_id TEXT")
            except Exception:
                pass
        if "namespace" not in cols:
            try:
                conn.execute("ALTER TABLE memories ADD COLUMN namespace TEXT")
            except Exception:
                pass
        if "user_id" not in cols:
            try:
                conn.execute("ALTER TABLE memories ADD COLUMN user_id INTEGER")
            except Exception:
                pass
        if "updated_at" not in cols:
            try:
                conn.execute("ALTER TABLE memories ADD COLUMN updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            except Exception:
                pass
        if "hub_pushed" not in cols:
            try:
                conn.execute("ALTER TABLE memories ADD COLUMN hub_pushed INTEGER DEFAULT 0")
            except Exception:
                pass
        # Backfill memory_id for existing rows
        try:
            rows = conn.execute("SELECT id FROM memories WHERE memory_id IS NULL OR memory_id = ''").fetchall()
            import secrets
            for r in rows:
                mid = "milk_" + secrets.token_hex(4)
                conn.execute("UPDATE memories SET memory_id = ? WHERE id = ?", (mid, r[0]))
            conn.commit()
        except Exception:
            pass
        # Unique index on memory_id (ignore if already exists)
        try:
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_memories_memory_id ON memories(memory_id)")
            conn.commit()
        except Exception:
            pass

        # namespaces.namespace_id + user_id migration
        try:
            ns_cols = {r[1] for r in conn.execute("PRAGMA table_info(namespaces)").fetchall()}
            if "namespace_id" not in ns_cols:
                conn.execute("ALTER TABLE namespaces ADD COLUMN namespace_id TEXT")
            if "user_id" not in ns_cols:
                conn.execute("ALTER TABLE namespaces ADD COLUMN user_id INTEGER")
            rows = conn.execute("SELECT id FROM namespaces WHERE namespace_id IS NULL OR namespace_id = ''").fetchall()
            import secrets as _sec
            for r in rows:
                nid = "ns_" + _sec.token_hex(2)
                conn.execute("UPDATE namespaces SET namespace_id = ? WHERE id = ?", (nid, r[0]))
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_namespaces_namespace_id ON namespaces(namespace_id)")
            conn.commit()
        except Exception:
            pass


        row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        if row[0] == 0:
            from werkzeug.security import generate_password_hash
            email = os.environ.get("MILKYWAY_ADMIN_EMAIL", "admin@milkyway.local")
            password = os.environ.get("MILKYWAY_ADMIN_PASSWORD", "admin123")
            conn.execute(
                "INSERT INTO users (email, full_name, password, role) VALUES (?,?,?,?)",
                (email, "Administrator", generate_password_hash(password), "admin"),
            )
            conn.commit()
        if conn.execute("SELECT COUNT(*) FROM namespaces").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO namespaces (name, kind, description) VALUES (?,?,?)",
                [
                    ("Personal", "person", "Preferences and personal context"),
                    ("Work", "task", "Work tasks and decisions"),
                    ("Research", "topic", "Research notes and findings"),
                ],
            )
            conn.commit()
        if conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO memories (title, content, source_ai, project) VALUES (?,?,?,?)",
                [
                    ("Project Architecture Decision", "Decided to use SQLite + MCP for context sharing between AIs", "Claude", "Milkyway Core"),
                    ("User Preference", "Prefers concise technical answers and always explain decisions.", "Grok", "Personal"),
                ],
            )
            conn.executemany(
                "INSERT INTO projects (name, description) VALUES (?,?)",
                [("Milkyway Core", "Shared memory via MCP"), ("Personal", "Preferences and notes")],
            )
            conn.commit()
    finally:
        if own:
            conn.close()
