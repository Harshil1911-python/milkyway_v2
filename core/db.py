"""Shared SQLite helpers for dashboard + MCP — MUST use the same path everywhere."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_resolved_db_path: str | None = None


def _can_use_dir(parent: Path) -> bool:
    """True if we can create the directory and write a test file."""
    try:
        parent.mkdir(parents=True, exist_ok=True)
        probe = parent / ".milkyway_write_test"
        probe.write_text("ok", encoding="utf-8")
        try:
            probe.unlink()
        except Exception:
            pass
        return True
    except Exception:
        return False


def _pick_db_path() -> str:
    """Choose a writable SQLite path. Never crash the process on PermissionError."""
    candidates: list[str] = []

    env_db = (os.environ.get("MILKYWAY_DB") or os.environ.get("DATABASE_PATH") or "").strip()
    if env_db:
        candidates.append(env_db)

    if os.environ.get("RENDER") or os.environ.get("RENDER_EXTERNAL_URL"):
        # Common Render disk mounts — only used if writable
        candidates.extend(
            [
                "/var/data/milkyway.db",
                "/data/milkyway.db",
                "/opt/render/project/src/data/milkyway.db",
                "/opt/render/project/src/milkyway.db",
                "/tmp/milkyway/milkyway.db",
            ]
        )
    else:
        candidates.append(str(ROOT / "milkyway.db"))
        candidates.append(str(ROOT / "data" / "milkyway.db"))
        candidates.append("/tmp/milkyway/milkyway.db")

    # Always have a last-resort tmp path
    if "/tmp/milkyway/milkyway.db" not in candidates:
        candidates.append("/tmp/milkyway/milkyway.db")

    seen = set()
    for path in candidates:
        if not path or path in seen:
            continue
        seen.add(path)
        parent = Path(path).parent
        if _can_use_dir(parent):
            if path != env_db and env_db:
                print(
                    f"[milkyway] WARNING: MILKYWAY_DB={env_db!r} is not writable; "
                    f"using {path!r} instead. Attach a Persistent Disk and mount it "
                    f"at the path you set, or change MILKYWAY_DB to a writable path."
                )
            else:
                print(f"[milkyway] SQLite path: {path}")
            return path

    # Absolute last resort — may still fail, but we tried everything
    fallback = str(ROOT / "milkyway.db")
    print(f"[milkyway] WARNING: no writable data dir found; trying {fallback}")
    return fallback


def get_db_path() -> str:
    global _resolved_db_path
    if _resolved_db_path is None:
        _resolved_db_path = _pick_db_path()
    return _resolved_db_path


def connect() -> sqlite3.Connection:
    global _resolved_db_path
    path = get_db_path()
    parent = Path(path).parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        # Re-pick a path if the cached one became unusable
        _resolved_db_path = None
        path = get_db_path()
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
    except Exception:
        pass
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
            CREATE TABLE IF NOT EXISTS namespaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                kind TEXT,
                description TEXT,
                namespace_id TEXT,
                user_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'user',
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT,
                action TEXT,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS memory_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                content TEXT,
                source TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS connections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                kind TEXT,
                status TEXT DEFAULT 'connected',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.commit()

        # migrations
        try:
            mem_cols = {r[1] for r in conn.execute("PRAGMA table_info(memories)").fetchall()}
            if "user_id" not in mem_cols:
                conn.execute("ALTER TABLE memories ADD COLUMN user_id INTEGER")
            if "hub_pushed" not in mem_cols:
                conn.execute("ALTER TABLE memories ADD COLUMN hub_pushed INTEGER DEFAULT 0")
            if "indexed" not in mem_cols:
                conn.execute("ALTER TABLE memories ADD COLUMN indexed INTEGER DEFAULT 0")
            if "namespace" not in mem_cols:
                conn.execute("ALTER TABLE memories ADD COLUMN namespace TEXT")
            if "memory_id" not in mem_cols:
                conn.execute("ALTER TABLE memories ADD COLUMN memory_id TEXT")
            conn.commit()
        except Exception:
            pass

        try:
            ns_cols = {r[1] for r in conn.execute("PRAGMA table_info(namespaces)").fetchall()}
            if "user_id" not in ns_cols:
                conn.execute("ALTER TABLE namespaces ADD COLUMN user_id INTEGER")
            if "namespace_id" not in ns_cols:
                conn.execute("ALTER TABLE namespaces ADD COLUMN namespace_id TEXT")
            rows = conn.execute(
                "SELECT id FROM namespaces WHERE namespace_id IS NULL OR namespace_id = ''"
            ).fetchall()
            import secrets as _sec
            for r in rows:
                nid = "ns_" + _sec.token_hex(2)
                conn.execute("UPDATE namespaces SET namespace_id = ? WHERE id = ?", (nid, r[0]))
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_namespaces_namespace_id ON namespaces(namespace_id)"
            )
            conn.commit()
        except Exception:
            pass

        try:
            conn.execute(
                "INSERT OR IGNORE INTO profile (id, name, role, photo) VALUES (1, 'Explorer', 'Administrator', '')"
            )
            conn.commit()
        except Exception:
            pass

        # Single hardcoded admin password: admin123 (email admin@milkyway.com)
        admin_email = (os.environ.get("MILKYWAY_ADMIN_EMAIL") or "admin@milkyway.com").strip()
        admin_password = "admin123"  # fixed as requested
        try:
            from werkzeug.security import generate_password_hash
            pw_hash = generate_password_hash(admin_password)
        except Exception:
            import hashlib
            pw_hash = "plain:" + hashlib.sha256(admin_password.encode()).hexdigest()
        row = conn.execute(
            "SELECT id FROM users WHERE lower(email)=lower(?)", (admin_email,)
        ).fetchone()
        if not row:
            for leg in ("admin@milkyway.local", "admin@milkyway.com"):
                leg_row = conn.execute(
                    "SELECT id FROM users WHERE lower(email)=lower(?)", (leg,)
                ).fetchone()
                if leg_row:
                    conn.execute(
                        "UPDATE users SET email=?, password=?, full_name=?, role='admin', is_active=1 WHERE id=?",
                        (admin_email, pw_hash, "Administrator", leg_row[0]),
                    )
                    row = leg_row
                    break
        if not row:
            conn.execute(
                "INSERT INTO users (email, full_name, password, role, is_active) VALUES (?,?,?,?,1)",
                (admin_email, "Administrator", pw_hash, "admin"),
            )
        else:
            conn.execute(
                "UPDATE users SET password=?, role='admin', is_active=1 WHERE id=?",
                (pw_hash, row[0]),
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
                    (
                        "Project Architecture Decision",
                        "Decided to use SQLite + MCP for context sharing between AIs",
                        "Claude",
                        "Milkyway Core",
                    ),
                    (
                        "User Preference",
                        "Prefers concise technical answers and always explain decisions.",
                        "Grok",
                        "Personal",
                    ),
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
