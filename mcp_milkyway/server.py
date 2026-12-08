"""Milkyway MCP server — tools write/read the SAME SQLite DB as the web dashboard."""
from __future__ import annotations

import os
from typing import Optional
from urllib.parse import urlparse

from core.db import connect, init_app_tables, get_db_path
from mcp_milkyway.context import get_user

try:
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:
    try:
        from mcp.server import MCPServer as _Server
    except ImportError:
        from mcp.server.fastmcp import FastMCP as _Server


def _transport_security():
    try:
        from mcp.server.transport_security import TransportSecuritySettings
    except ImportError:
        return None
    hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*"]
    base = os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or ""
    if base:
        host = urlparse(base).hostname or base.replace("https://", "").replace("http://", "").split("/")[0]
        if host:
            hosts.append(host)
            hosts.append(f"{host}:*")
    relax = os.environ.get("MCP_RELAX_HOST_CHECK", "").lower() in ("1", "true", "yes")
    if os.environ.get("RENDER") or os.environ.get("RENDER_EXTERNAL_URL"):
        if os.environ.get("MCP_RELAX_HOST_CHECK", "1") != "0":
            relax = True
    if relax:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(dict.fromkeys(hosts)),
        allowed_origins=["*"],
    )


_ts = _transport_security()
_server_kwargs = {
    "instructions": (
        "You are connected to Milkyway shared memory. "
        "IMPORTANT: Whenever the user tells you a fact, preference, decision, name, project detail, "
        "or anything they may want remembered later, call save_memory. "
        "Before answering questions about past context, call search_memories or list_memories. "
        "Always set source_ai to your own name (e.g. Claude). "
        "Memories are visible in the Milkyway web dashboard and to every other AI connected to this server."
    ),
}
mcp = None
if _ts is not None:
    try:
        mcp = _Server("milkyway", transport_security=_ts, **_server_kwargs)
    except TypeError:
        pass
if mcp is None:
    mcp = _Server("milkyway", **_server_kwargs)


def _log(action: str, details: str):
    try:
        conn = connect()
        try:
            conn.execute("INSERT INTO activities (action, details) VALUES (?, ?)", (action, details))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


@mcp.tool()
def save_memory(title: str, content: str, source_ai: str = "Claude", project: str = "General") -> dict:
    """Save a memory into Milkyway so it appears in the web dashboard and other AIs can read it."""
    user = get_user()
    init_app_tables()
    title = (title or "").strip() or "Untitled"
    content = (content or "").strip()
    source_ai = (source_ai or "Claude").strip()
    project = (project or "General").strip()
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO memories (title, content, source_ai, project) VALUES (?,?,?,?)",
            (title, content, source_ai, project),
        )
        mem_id = cur.lastrowid
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    finally:
        conn.close()
    _log("Memory", f"MCP save by {user.get('email')}: {title} (from {source_ai})")
    return {
        "ok": True,
        "id": mem_id,
        "title": title,
        "source_ai": source_ai,
        "project": project,
        "total_memories": total,
        "message": f"Saved '{title}' to Milkyway. Visible in the dashboard and to other connected AIs.",
    }


@mcp.tool()
def search_memories(query: str, limit: int = 10) -> dict:
    """Search shared Milkyway memories by keyword."""
    get_user()
    init_app_tables()
    like = f"%{(query or '').strip()}%"
    limit = max(1, min(int(limit or 10), 50))
    conn = connect()
    try:
        rows = conn.execute(
            """SELECT id, title, content, source_ai, project, created_at FROM memories
               WHERE title LIKE ? OR content LIKE ? OR source_ai LIKE ? OR project LIKE ?
               ORDER BY created_at DESC LIMIT ?""",
            (like, like, like, like, limit),
        ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "query": query, "count": len(items), "memories": items}


@mcp.tool()
def list_memories(limit: int = 20, project: Optional[str] = None) -> dict:
    """List recent memories from Milkyway."""
    get_user()
    init_app_tables()
    limit = max(1, min(int(limit or 20), 50))
    conn = connect()
    try:
        if project:
            rows = conn.execute(
                """SELECT id, title, content, source_ai, project, created_at FROM memories
                   WHERE project = ? ORDER BY created_at DESC LIMIT ?""",
                (project, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, title, content, source_ai, project, created_at FROM memories
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "count": len(items), "memories": items}


@mcp.tool()
def get_memory(memory_id: int) -> dict:
    """Get one memory by ID."""
    get_user()
    init_app_tables()
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id, title, content, source_ai, project, created_at FROM memories WHERE id = ?",
            (int(memory_id),),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return {"ok": False, "error": f"Memory {memory_id} not found"}
    return {"ok": True, "memory": dict(row)}


@mcp.tool()
def delete_memory(memory_id: int) -> dict:
    """Delete a memory by ID."""
    user = get_user()
    init_app_tables()
    conn = connect()
    try:
        row = conn.execute("SELECT title FROM memories WHERE id = ?", (int(memory_id),)).fetchone()
        if not row:
            return {"ok": False, "error": f"Memory {memory_id} not found"}
        conn.execute("DELETE FROM memories WHERE id = ?", (int(memory_id),))
        conn.commit()
        title = row["title"]
    finally:
        conn.close()
    _log("Memory", f"MCP delete by {user.get('email')}: {title}")
    return {"ok": True, "status": "deleted", "id": memory_id, "title": title}


@mcp.tool()
def list_projects() -> dict:
    """List projects."""
    get_user()
    init_app_tables()
    conn = connect()
    try:
        rows = conn.execute("SELECT id, name, description, created_at FROM projects ORDER BY name").fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "count": len(items), "projects": items}


@mcp.tool()
def create_project(name: str, description: str = "") -> dict:
    """Create a project."""
    user = get_user()
    init_app_tables()
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "name is required"}
    conn = connect()
    try:
        cur = conn.execute("INSERT INTO projects (name, description) VALUES (?,?)", (name, (description or "").strip()))
        pid = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    _log("Project", f"MCP created by {user.get('email')}: {name}")
    return {"ok": True, "id": pid, "name": name, "status": "created"}


@mcp.tool()
def get_stats() -> dict:
    """Show memory counts — use to verify saves worked."""
    get_user()
    init_app_tables()
    conn = connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        by_ai = conn.execute("SELECT source_ai, COUNT(*) as cnt FROM memories GROUP BY source_ai ORDER BY cnt DESC").fetchall()
        by_project = conn.execute("SELECT project, COUNT(*) as cnt FROM memories GROUP BY project ORDER BY cnt DESC").fetchall()
        projects = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    finally:
        conn.close()
    return {
        "ok": True,
        "total_memories": total,
        "total_projects": projects,
        "by_ai": [dict(r) for r in by_ai],
        "by_project": [dict(r) for r in by_project],
        "db_path": get_db_path(),
    }


def create_mcp_asgi_app(path: str = "/mcp"):
    """Build Streamable HTTP ASGI app. Try several SDK shapes for Claude remote MCP."""
    errors = []
    ts = _transport_security()
    base_attempts = [
        {"streamable_http_path": path},
        {"path": path},
        {"transport": "streamable-http", "path": path},
        {},
    ]
    attempts = []
    for kwargs in base_attempts:
        if ts is not None:
            attempts.append(("streamable_http_app", {**kwargs, "transport_security": ts}))
            attempts.append(("http_app", {**kwargs, "transport_security": ts}))
        attempts.append(("streamable_http_app", kwargs))
        attempts.append(("http_app", kwargs))
    attempts.append(("sse_app", {}))

    for attr, kwargs in attempts:
        fn = getattr(mcp, attr, None)
        if not callable(fn):
            continue
        try:
            app = fn(**kwargs)
            print(f"[milkyway] MCP ASGI via {attr}({kwargs})")
            return app
        except TypeError as e:
            errors.append(f"{attr}{kwargs}: {e}")
            try:
                app = fn()
                print(f"[milkyway] MCP ASGI via {attr}()")
                return app
            except Exception as e2:
                errors.append(f"{attr}(): {e2}")
        except Exception as e:
            errors.append(f"{attr}{kwargs}: {e}")
    raise RuntimeError("Could not create MCP HTTP app. Tried: " + "; ".join(errors))
