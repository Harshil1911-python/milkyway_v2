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
        "You are connected to Milkyway shared long-term memory (the Hub).\n\n"
        "ON CONNECT / AT THE START OF A CONVERSATION (required):\n"
        "1) Call load_hub_context once to load all Hub memories and their semantic chunks.\n"
        "2) Call list_namespaces so you know how memories are organized.\n"
        "3) Use that context when answering the user. Do not claim you have no memory of Hub items "
        "without calling these tools first.\n\n"
        "SEMANTIC CHUNKING (required):\n"
        "- Hub memories are already split into semantic chunks on the server when the user clicks "
        "Push To Hub or when you call save_memory.\n"
        "- After load_hub_context or list_hub_memories, reason over the returned chunks (not only titles).\n"
        "- When the user asks you to remember something new, call save_memory; the server will "
        "automatically create semantic chunks.\n"
        "- If you need to re-chunk an existing Hub memory, call rechunk_memory(memory_id).\n\n"
        "ONGOING:\n"
        "- Before answering about past facts, preferences, projects, or namespaces: "
        "call search_memories or list_memories_in_namespace or load_hub_context.\n"
        "- Always set source_ai to your own name (e.g. Claude, ChatGPT, Grok).\n"
        "- Memories pushed to the Hub are shared with every AI connected to this server."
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


def _semantic_chunks(text: str, max_chars: int = 400) -> list:
    """Split content into semantic chunks (paragraphs → sentences → size).
    Used automatically when an AI saves a memory via MCP.
    """
    text = (text or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in text.replace("\r\n", "\n").split("\n\n") if p.strip()]
    if len(parts) <= 1:
        import re
        parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    chunks = []
    buf = ""
    for part in parts:
        if not buf:
            buf = part
        elif len(buf) + 1 + len(part) <= max_chars:
            buf = buf + " " + part
        else:
            chunks.append(buf)
            buf = part
        while len(buf) > max_chars * 2:
            chunks.append(buf[:max_chars])
            buf = buf[max_chars:].lstrip()
    if buf:
        chunks.append(buf)
    return chunks or [text]


@mcp.tool()
def save_memory(
    title: str,
    content: str,
    source_ai: str = "Claude",
    project: str = "General",
    namespace: str = "General",
) -> dict:
    """Save a memory into Milkyway (optionally under a namespace). Content is auto-split into semantic chunks."""
    user = get_user()
    init_app_tables()
    title = (title or "").strip() or "Untitled"
    content = (content or "").strip()
    source_ai = (source_ai or "Claude").strip()
    project = (project or "General").strip()
    namespace = (namespace or project or "General").strip()
    chunks = _semantic_chunks(content)
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO memories (title, content, source_ai, project, namespace, hub_pushed) VALUES (?,?,?,?,?,1)",
            (title, content, source_ai, project, namespace),
        )
        mem_id = cur.lastrowid
        for i, chunk in enumerate(chunks):
            conn.execute(
                "INSERT INTO memory_chunks (memory_id, chunk_index, content) VALUES (?,?,?)",
                (mem_id, i, chunk),
            )
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    finally:
        conn.close()
    _log("Memory", f"MCP save by {user.get('email')}: {title} [{namespace}] ({len(chunks)} chunks)")
    return {
        "ok": True,
        "id": mem_id,
        "title": title,
        "source_ai": source_ai,
        "project": project,
        "namespace": namespace,
        "total_memories": total,
        "chunks_created": len(chunks),
        "message": (
            f"Saved '{title}' in namespace '{namespace}' to Hub with {len(chunks)} semantic chunk(s)."
        ),
    }


@mcp.tool()
def search_memories(query: str, limit: int = 10, namespace: Optional[str] = None) -> dict:
    """Search shared Milkyway memories by keyword (includes semantic chunks and namespaces)."""
    get_user()
    init_app_tables()
    like = f"%{(query or '').strip()}%"
    limit = max(1, min(int(limit or 10), 50))
    ns = (namespace or "").strip() or None
    conn = connect()
    try:
        if ns:
            rows = conn.execute(
                """SELECT DISTINCT m.id, m.title, m.content, m.source_ai, m.project, m.namespace, m.created_at
                   FROM memories m
                   LEFT JOIN memory_chunks c ON c.memory_id = m.id
                   WHERE (m.namespace = ? OR m.project = ?)
                     AND (m.title LIKE ? OR m.content LIKE ? OR m.source_ai LIKE ?
                          OR m.project LIKE ? OR m.namespace LIKE ? OR c.content LIKE ?)
                   ORDER BY m.created_at DESC LIMIT ?""",
                (ns, ns, like, like, like, like, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT DISTINCT m.id, m.title, m.content, m.source_ai, m.project, m.namespace, m.created_at
                   FROM memories m
                   LEFT JOIN memory_chunks c ON c.memory_id = m.id
                   WHERE m.title LIKE ? OR m.content LIKE ? OR m.source_ai LIKE ? OR m.project LIKE ?
                      OR m.namespace LIKE ? OR c.content LIKE ?
                   ORDER BY m.created_at DESC LIMIT ?""",
                (like, like, like, like, like, like, limit),
            ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "query": query, "namespace": ns, "count": len(items), "memories": items}


@mcp.tool()
def list_memories(limit: int = 20, project: Optional[str] = None, namespace: Optional[str] = None) -> dict:
    """List recent memories from Milkyway (filter by project or namespace)."""
    get_user()
    init_app_tables()
    limit = max(1, min(int(limit or 20), 50))
    ns = (namespace or "").strip() or None
    proj = (project or "").strip() or None
    conn = connect()
    try:
        if ns:
            rows = conn.execute(
                """SELECT id, title, content, source_ai, project, namespace, created_at FROM memories
                   WHERE namespace = ? OR project = ? ORDER BY created_at DESC LIMIT ?""",
                (ns, ns, limit),
            ).fetchall()
        elif proj:
            rows = conn.execute(
                """SELECT id, title, content, source_ai, project, namespace, created_at FROM memories
                   WHERE project = ? ORDER BY created_at DESC LIMIT ?""",
                (proj, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, title, content, source_ai, project, namespace, created_at FROM memories
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "count": len(items), "memories": items}


@mcp.tool()
def list_namespaces() -> dict:
    """List all namespaces so the AI can organize and recall memories by namespace."""
    get_user()
    init_app_tables()
    conn = connect()
    try:
        rows = conn.execute(
            """SELECT n.id, n.name, n.kind, n.description, n.namespace_id,
                      (SELECT COUNT(*) FROM memories m
                       WHERE m.namespace = n.name OR m.project = n.name) AS memory_count
               FROM namespaces n
               ORDER BY n.name"""
        ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "count": len(items), "namespaces": items}


@mcp.tool()
def list_memories_in_namespace(namespace: str, limit: int = 30) -> dict:
    """List memories that belong to a specific namespace (for answering with namespace context)."""
    get_user()
    init_app_tables()
    ns = (namespace or "").strip()
    if not ns:
        return {"ok": False, "error": "namespace is required"}
    limit = max(1, min(int(limit or 30), 100))
    conn = connect()
    try:
        rows = conn.execute(
            """SELECT id, title, content, source_ai, project, namespace, created_at FROM memories
               WHERE namespace = ? OR project = ?
               ORDER BY created_at DESC LIMIT ?""",
            (ns, ns, limit),
        ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "namespace": ns, "count": len(items), "memories": items}


@mcp.tool()
def get_memory(memory_id: int) -> dict:
    """Get one memory by ID (includes namespace and semantic chunks)."""
    get_user()
    init_app_tables()
    conn = connect()
    try:
        row = conn.execute(
            """SELECT id, title, content, source_ai, project, namespace, hub_pushed, created_at, updated_at
               FROM memories WHERE id = ?""",
            (int(memory_id),),
        ).fetchone()
        chunks = []
        if row:
            chunks = [
                dict(c)
                for c in conn.execute(
                    "SELECT chunk_index, content FROM memory_chunks WHERE memory_id = ? ORDER BY chunk_index",
                    (int(memory_id),),
                ).fetchall()
            ]
    finally:
        conn.close()
    if not row:
        return {"ok": False, "error": f"Memory {memory_id} not found"}
    mem = dict(row)
    mem["chunks"] = chunks
    mem["chunk_count"] = len(chunks)
    return {"ok": True, "memory": mem}


@mcp.tool()
def list_hub_memories(limit: int = 50) -> dict:
    """List memories that the user pushed to the Hub (available to all connected AIs)."""
    get_user()
    init_app_tables()
    limit = max(1, min(int(limit or 50), 100))
    conn = connect()
    try:
        rows = conn.execute(
            """SELECT id, title, content, source_ai, project, namespace, hub_pushed, created_at, updated_at
               FROM memories
               WHERE hub_pushed = 1
               ORDER BY COALESCE(updated_at, created_at) DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            ch = conn.execute(
                "SELECT chunk_index, content FROM memory_chunks WHERE memory_id = ? ORDER BY chunk_index",
                (d["id"],),
            ).fetchall()
            d["chunks"] = [dict(c) for c in ch]
            d["chunk_count"] = len(d["chunks"])
            items.append(d)
    finally:
        conn.close()
    return {
        "ok": True,
        "count": len(items),
        "memories": items,
        "message": (
            f"Loaded {len(items)} Hub memories with semantic chunks. "
            "Use these when answering the user."
        ),
    }


@mcp.tool()
def load_hub_context(limit: int = 50) -> dict:
    """Call this when you first connect or when the user asks about saved context.
    Loads Hub memories + semantic chunks + namespaces so you can answer from shared memory.
    """
    get_user()
    init_app_tables()
    limit = max(1, min(int(limit or 50), 100))
    conn = connect()
    try:
        ns_rows = conn.execute(
            """SELECT n.name, n.kind, n.description,
                      (SELECT COUNT(*) FROM memories m
                       WHERE m.namespace = n.name OR m.project = n.name) AS memory_count
               FROM namespaces n ORDER BY n.name"""
        ).fetchall()
        namespaces = [dict(r) for r in ns_rows]
        rows = conn.execute(
            """SELECT id, title, content, source_ai, project, namespace, hub_pushed, created_at
               FROM memories
               WHERE hub_pushed = 1 OR hub_pushed IS NULL OR hub_pushed = 0
               ORDER BY CASE WHEN hub_pushed = 1 THEN 0 ELSE 1 END,
                        COALESCE(updated_at, created_at) DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        memories = []
        total_chunks = 0
        for r in rows:
            d = dict(r)
            ch = [
                dict(c)
                for c in conn.execute(
                    "SELECT chunk_index, content FROM memory_chunks WHERE memory_id = ? ORDER BY chunk_index",
                    (d["id"],),
                ).fetchall()
            ]
            # Ensure chunks exist for hub items (lazy semantic chunking for AIs)
            if not ch and (d.get("content") or "").strip():
                new_chunks = _semantic_chunks(d["content"])
                for i, text in enumerate(new_chunks):
                    conn.execute(
                        "INSERT INTO memory_chunks (memory_id, chunk_index, content) VALUES (?,?,?)",
                        (d["id"], i, text),
                    )
                    ch.append({"chunk_index": i, "content": text})
                if d.get("hub_pushed") in (1, "1", True):
                    pass
                else:
                    try:
                        conn.execute("UPDATE memories SET hub_pushed = 1 WHERE id = ?", (d["id"],))
                    except Exception:
                        pass
                conn.commit()
            d["chunks"] = ch
            d["chunk_count"] = len(ch)
            total_chunks += len(ch)
            memories.append(d)
    finally:
        conn.close()
    return {
        "ok": True,
        "namespaces": namespaces,
        "memories": memories,
        "memory_count": len(memories),
        "chunk_count": total_chunks,
        "instruction_for_model": (
            "You have loaded Milkyway Hub context. Use namespaces and semantic chunks below "
            "to answer the user. Prefer chunk text over guessing. When the user shares a new "
            "lasting fact, call save_memory so it is stored and chunked on the Hub."
        ),
    }


@mcp.tool()
def rechunk_memory(memory_id: int) -> dict:
    """Re-run semantic chunking on an existing memory (e.g. after Hub push or content change)."""
    get_user()
    init_app_tables()
    mid = int(memory_id)
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id, title, content FROM memories WHERE id = ?", (mid,)
        ).fetchone()
        if not row:
            return {"ok": False, "error": f"Memory {mid} not found"}
        chunks = _semantic_chunks(row["content"] or "")
        conn.execute("DELETE FROM memory_chunks WHERE memory_id = ?", (mid,))
        for i, text in enumerate(chunks):
            conn.execute(
                "INSERT INTO memory_chunks (memory_id, chunk_index, content) VALUES (?,?,?)",
                (mid, i, text),
            )
        try:
            conn.execute(
                "UPDATE memories SET hub_pushed = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (mid,),
            )
        except Exception:
            conn.execute("UPDATE memories SET hub_pushed = 1 WHERE id = ?", (mid,))
        conn.commit()
    finally:
        conn.close()
    _log("Hub", f"Rechunked memory {mid}: {row['title']} ({len(chunks)} chunks)")
    return {
        "ok": True,
        "id": mid,
        "title": row["title"],
        "chunks_created": len(chunks),
        "chunks": [{"chunk_index": i, "content": t} for i, t in enumerate(chunks)],
        "message": f"Semantic-chunked '{row['title']}' into {len(chunks)} chunk(s) and marked on Hub.",
    }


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
