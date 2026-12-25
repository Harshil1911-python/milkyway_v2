"""
Milkyway ASGI entrypoint for Render / uvicorn.

  /mcp*  -> MCP Streamable HTTP (OAuth Bearer required)
  /*     -> Flask dashboard + OAuth endpoints
"""
from __future__ import annotations

import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.types import ASGIApp, Receive, Scope, Send

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import app as flask_app
import app as _app_module

def _milkyway_safe_log_activity(action, details):
    """Never raise — column may be `type` or `action` depending on schema age."""
    try:
        from flask import g
        import sqlite3
        from core.db import connect
        conn = connect()
        try:
            try:
                conn.execute(
                    "INSERT INTO activities (type, details) VALUES (?, ?)",
                    (str(action)[:200], str(details)[:2000]),
                )
            except Exception:
                try:
                    conn.execute(
                        "INSERT INTO activities (action, details) VALUES (?, ?)",
                        (str(action)[:200], str(details)[:2000]),
                    )
                except Exception as e:
                    print("[milkyway] log_activity skip:", e)
                    return
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print("[milkyway] log_activity skip:", e)

_app_module.log_activity = _milkyway_safe_log_activity
from routes.oauth import oauth_bp

if "oauth" not in flask_app.blueprints:
    flask_app.register_blueprint(oauth_bp)

from core.oauth_store import ensure_oauth_tables, get_user_for_token
from mcp_milkyway.context import set_user

try:
    ensure_oauth_tables()
except Exception as _oauth_init_err:
    print("[milkyway] ensure_oauth_tables deferred:", _oauth_init_err)

mcp_server = None
mcp_raw = None
_mcp_mount = "/mcp"
try:
    from mcp_milkyway.server import create_mcp_asgi_app, mcp as mcp_server
    try:
        mcp_raw = create_mcp_asgi_app(path="/mcp")
        _mcp_mount = "/mcp"
    except Exception as e:
        print(f"[milkyway] create with /mcp failed: {e}; trying root")
        try:
            mcp_raw = create_mcp_asgi_app(path="/")
            _mcp_mount = "/"
        except Exception as e2:
            print(f"[milkyway] MCP disabled:", e2)
            mcp_raw = None
except Exception as e:
    print(f"[milkyway] MCP import failed (dashboard still runs):", e)

try:
    from a2wsgi import WSGIMiddleware
except ImportError:
    from starlette.middleware.wsgi import WSGIMiddleware

flask_asgi = WSGIMiddleware(flask_app)


def _is_mcp(path: str) -> bool:
    return path == "/mcp" or path.startswith("/mcp/")


def _public_base(scope: Scope) -> str:
    configured = os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
    if configured:
        return configured.rstrip("/")
    headers = {
        k.decode("latin1").lower(): v.decode("latin1")
        for k, v in (scope.get("headers") or [])
    }
    host = headers.get("host", "localhost:5000")
    scheme = scope.get("scheme", "https")
    forwarded_proto = headers.get("x-forwarded-proto")
    if forwarded_proto in ("http", "https"):
        scheme = forwarded_proto
    return f"{scheme}://{host}".rstrip("/")


class MCPAuthASGI:
    def __init__(self, app: ASGIApp, mount: str = "/mcp"):
        self.app = app
        self.mount = mount

    async def _unauthorized(self, scope: Scope, send: Send):
        base = _public_base(scope)
        metadata_url = f"{base}/.well-known/oauth-protected-resource"
        body = b'{"error":"invalid_token","error_description":"Authentication required"}'
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"www-authenticate", f'Bearer realm="milkyway", resource_metadata="{metadata_url}"'.encode()),
            (b"access-control-allow-origin", b"*"),
            (b"access-control-allow-headers", b"Authorization, Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version"),
            (b"access-control-expose-headers", b"WWW-Authenticate, Mcp-Session-Id"),
        ]
        await send({"type": "http.response.start", "status": 401, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] == "http":
            if scope.get("method") == "OPTIONS":
                headers = [
                    (b"access-control-allow-origin", b"*"),
                    (b"access-control-allow-methods", b"GET, POST, DELETE, OPTIONS"),
                    (b"access-control-allow-headers", b"Authorization, Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version"),
                    (b"access-control-max-age", b"86400"),
                    (b"content-length", b"0"),
                ]
                await send({"type": "http.response.start", "status": 204, "headers": headers})
                await send({"type": "http.response.body", "body": b""})
                return

            headers = {
                k.decode("latin1").lower(): v.decode("latin1")
                for k, v in (scope.get("headers") or [])
            }
            auth = headers.get("authorization", "")
            token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            user = get_user_for_token(token) if token else None
            if not user:
                await self._unauthorized(scope, send)
                return

            set_user(user)

            scope = dict(scope)
            path = scope.get("path") or ""
            if self.mount in ("", "/") and path.startswith("/mcp"):
                new_path = path[4:] or "/"
                scope["path"] = new_path
                if "raw_path" in scope:
                    scope["raw_path"] = new_path.encode("utf-8")

            async def send_wrapper(message):
                if message["type"] == "http.response.start":
                    hdrs = list(message.get("headers") or [])
                    hdrs.append((b"access-control-allow-origin", b"*"))
                    hdrs.append((b"access-control-allow-headers", b"Authorization, Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version"))
                    hdrs.append((b"access-control-expose-headers", b"WWW-Authenticate, Mcp-Session-Id"))
                    message = {**message, "headers": hdrs}
                await send(message)

            try:
                await self.app(scope, receive, send_wrapper)
            finally:
                set_user(None)
            return

        await self.app(scope, receive, send)


mcp_asgi = MCPAuthASGI(mcp_raw, mount=_mcp_mount) if mcp_raw is not None else None


@asynccontextmanager
async def lifespan(app: Starlette):
    sm = getattr(mcp_server, "session_manager", None)
    if sm is not None and hasattr(sm, "run"):
        async with sm.run():
            yield
        return
    if mcp_raw is None:
        yield
        return
    for obj in (mcp_raw, getattr(mcp_raw, "router", None)):
        if obj is None:
            continue
        ctx = getattr(obj, "lifespan_context", None) or getattr(obj, "lifespan", None)
        if ctx is not None:
            try:
                async with ctx(mcp_raw):
                    yield
                return
            except TypeError:
                try:
                    async with ctx():
                        yield
                    return
                except Exception:
                    pass
    yield


class PathRouter:
    def __init__(self, mcp: ASGIApp, flask: ASGIApp, inner: ASGIApp):
        self.mcp = mcp
        self.flask = flask
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] == "lifespan":
            await self.inner(scope, receive, send)
            return
        if scope["type"] in ("http", "websocket"):
            path = scope.get("path") or ""
            if self.mcp is not None and _is_mcp(path):
                await self.mcp(scope, receive, send)
                return
        await self.flask(scope, receive, send)


_starlette = Starlette(routes=[], lifespan=lifespan)
app = PathRouter(mcp_asgi, flask_asgi, _starlette)
