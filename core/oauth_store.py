"""OAuth 2.0 (PKCE) store for Milkyway MCP — same pattern as Estacle."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

from core.db import connect, init_app_tables


def _conn():
    return connect()


def ensure_oauth_tables():
    try:
        init_app_tables()
    except Exception as e:
        print("[milkyway] init_app_tables in oauth:", e)
    try:
        conn = _conn()
    except Exception as e:
        print("[milkyway] oauth connect failed:", e)
        return
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS oauth_clients (
                client_id TEXT PRIMARY KEY,
                client_secret TEXT,
                name TEXT,
                redirect_uris TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS oauth_codes (
                code TEXT PRIMARY KEY,
                client_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                redirect_uri TEXT NOT NULL,
                code_challenge TEXT,
                code_challenge_method TEXT,
                scope TEXT,
                expires_at TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS oauth_tokens (
                access_token TEXT PRIMARY KEY,
                refresh_token TEXT,
                user_id INTEGER NOT NULL,
                client_id TEXT NOT NULL,
                scope TEXT,
                expires_at TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        row = conn.execute(
            "SELECT 1 FROM oauth_clients WHERE client_id = ?",
            ("milkyway-mcp-public",),
        ).fetchone()
        if not row:
            redirects = "\n".join(
                [
                    "https://claude.ai/api/mcp/auth_callback",
                    "https://claude.com/api/mcp/auth_callback",
                    "http://127.0.0.1:53280/callback",
                    "http://localhost:53280/callback",
                ]
            )
            conn.execute(
                """INSERT INTO oauth_clients (client_id, client_secret, name, redirect_uris)
                   VALUES (?, NULL, ?, ?)""",
                ("milkyway-mcp-public", "Milkyway MCP (public)", redirects),
            )
        conn.commit()
    finally:
        conn.close()


def get_client(client_id: str) -> Optional[dict]:
    ensure_oauth_tables()
    conn = _conn()
    try:
        row = conn.execute(
            "SELECT * FROM oauth_clients WHERE client_id = ?", (client_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def client_redirects(client: dict) -> list[str]:
    return [u.strip() for u in (client.get("redirect_uris") or "").splitlines() if u.strip()]


def create_auth_code(
    client_id: str,
    user_id: int,
    redirect_uri: str,
    code_challenge: str | None = None,
    code_challenge_method: str | None = None,
    scope: str = "mcp",
    ttl_minutes: int = 10,
) -> str:
    ensure_oauth_tables()
    code = secrets.token_urlsafe(32)
    exp = (datetime.utcnow() + timedelta(minutes=ttl_minutes)).isoformat()
    conn = _conn()
    try:
        conn.execute(
            """INSERT INTO oauth_codes
               (code, client_id, user_id, redirect_uri, code_challenge, code_challenge_method, scope, expires_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                code,
                client_id,
                user_id,
                redirect_uri,
                code_challenge,
                code_challenge_method,
                scope,
                exp,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return code


def consume_auth_code(code: str) -> Optional[dict]:
    ensure_oauth_tables()
    conn = _conn()
    try:
        row = conn.execute("SELECT * FROM oauth_codes WHERE code = ?", (code,)).fetchone()
        if not row:
            return None
        d = dict(row)
        conn.execute("DELETE FROM oauth_codes WHERE code = ?", (code,))
        conn.commit()
        try:
            if datetime.fromisoformat((d.get("expires_at") or "")[:26]) < datetime.utcnow():
                return None
        except Exception:
            pass
        return d
    finally:
        conn.close()


def verify_pkce(code_verifier: str, challenge: str, method: str | None) -> bool:
    if not challenge:
        return True
    method = (method or "S256").upper()
    if method == "PLAIN":
        return code_verifier == challenge
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    import base64
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return computed == challenge


def issue_tokens(
    user_id: int,
    client_id: str,
    scope: str = "mcp",
    access_hours: int = 720,
) -> dict:  # 30 days default so MCP clients do not drop within seconds/hours

    ensure_oauth_tables()
    access = secrets.token_urlsafe(48)
    refresh = secrets.token_urlsafe(48)
    exp = (datetime.utcnow() + timedelta(hours=access_hours)).isoformat()
    conn = _conn()
    try:
        conn.execute(
            """INSERT INTO oauth_tokens
               (access_token, refresh_token, user_id, client_id, scope, expires_at)
               VALUES (?,?,?,?,?,?)""",
            (access, refresh, user_id, client_id, scope or "mcp", exp),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": access_hours * 3600,
        "refresh_token": refresh,
        "scope": scope or "mcp",
    }


def get_user_for_token(access_token: str) -> Optional[dict]:
    if not access_token:
        return None
    ensure_oauth_tables()
    conn = _conn()
    try:
        row = conn.execute(
            "SELECT * FROM oauth_tokens WHERE access_token = ?", (access_token,)
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            exp_raw = (d.get("expires_at") or "")[:26]
            exp_dt = datetime.fromisoformat(exp_raw)
            if exp_dt < datetime.utcnow():
                return None
        except Exception:
            # If parse fails, do not kill the connection — treat as valid
            pass
        user = conn.execute(
            "SELECT id, email, full_name, role, is_active FROM users WHERE id = ?",
            (d["user_id"],),
        ).fetchone()
        if not user or not user["is_active"]:
            return None
        return dict(user)
    finally:
        conn.close()


def authenticate_user(email: str, password: str) -> Optional[dict]:
    ensure_oauth_tables()
    conn = _conn()
    try:
        try:
            row = conn.execute(
                "SELECT id, email, full_name, role, password, is_active FROM users WHERE lower(email)=lower(?)",
                ((email or "").strip(),),
            ).fetchone()
        except Exception:
            row = conn.execute(
                "SELECT id, email, full_name, role, password FROM users WHERE lower(email)=lower(?)",
                ((email or "").strip(),),
            ).fetchone()
        if not row:
            return None
        try:
            if "is_active" in row.keys() and row["is_active"] is not None and not row["is_active"]:
                return None
        except Exception:
            pass
        stored = row["password"] or ""
        ok = False
        if stored.startswith("plain:"):
            import hashlib
            ok = stored == "plain:" + hashlib.sha256(password.encode()).hexdigest()
        else:
            try:
                from werkzeug.security import check_password_hash
                ok = check_password_hash(stored, password)
            except Exception:
                ok = False
        if not ok:
            return None
        return {
            "id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"] if "full_name" in row.keys() else "",
            "role": row["role"] if "role" in row.keys() else "user",
        }
    finally:
        conn.close()
