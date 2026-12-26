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
        "call search_memories (semantic hybrid) or retrieve_memory(milk_id) or "
        "retrieve_namespace(ns_id) or list_memories_in_namespace or load_hub_context.\n"        "- milk_* and ns_* ids are REQUIRED when the user wants a specific memory or namespace.\n"
        "- Always ask for milk_id or ns_id if the user refers to a memory/namespace without one.\n"
        "- When the user gives a milk_* or ns_* id, call retrieve_memory / retrieve_namespace.\n"
        "- You can merge memories with merge_memories when the user asks to combine duplicates.\n"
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


def _semantic_chunks(text: str, max_chars: int = 900) -> list:
    """Structure-aware semantic chunks with dedupe. Indices stored 1-based elsewhere."""
    try:
        from core.chunking import semantic_chunks
        return semantic_chunks(text or "")
    except Exception:
        pass
    text = (text or "").strip()
    if not text:
        return []
    import re
    parts = [p.strip() for p in text.replace("\r\n", "\n").split("\n\n") if p.strip()]
    if len(parts) <= 1:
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
        for i, chunk in enumerate(chunks, start=1):
            conn.execute(
                "INSERT INTO memory_chunks (memory_id, chunk_index, content) VALUES (?,?,?)",
                (mem_id, i, chunk),
            )
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    finally:
        conn.close()
    try:
        from core.document_indexer import index_memory_chunks
        index_memory_chunks(mem_id, title, chunks, namespace=namespace, category="mcp", background=True)
    except Exception as e:
        print("[milkyway-mcp] vector index skip:", e)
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
    """Semantic + keyword search over Hub memories (local Chroma hybrid when available).

    Prefer this when the user asks a question, even if wording differs from stored text.
    Optionally pass a namespace name to focus results.
    """
    get_user()
    init_app_tables()
    q = (query or "").strip()
    limit = max(1, min(int(limit or 10), 50))
    ns = (namespace or "").strip() or None

    # 1) Hybrid vector search (local embeddings + BM25)
    hybrid_hits = []
    try:
        from core.hybrid_search import hybrid_search
        # Resolve namespace filter: name or ns_ id
        ns_filter = None
        mem_pk_filter = None
        if ns:
            if ns.lower().startswith("ns_"):
                conn = connect()
                try:
                    row = conn.execute(
                        "SELECT name FROM namespaces WHERE namespace_id = ? LIMIT 1", (ns,)
                    ).fetchone()
                    ns_filter = row["name"] if row else ns
                finally:
                    conn.close()
            else:
                ns_filter = ns
        hybrid_hits = hybrid_search(
            q, top_k=limit, min_score=0.12, namespace=ns_filter, memory_id=mem_pk_filter
        )
    except Exception as e:
        hybrid_hits = []
        print("[milkyway-mcp] hybrid search skip:", e)

    # 2) SQL keyword fallback / supplement
    like = f"%{q}%"
    conn = connect()
    try:
        if ns:
            rows = conn.execute(
                """SELECT DISTINCT m.id, m.memory_id, m.title, m.content, m.source_ai, m.project, m.namespace, m.created_at
                   FROM memories m
                   LEFT JOIN memory_chunks c ON c.memory_id = m.id
                   WHERE (m.namespace = ? OR m.project = ? OR m.namespace LIKE ? OR m.project LIKE ?)
                     AND (m.title LIKE ? OR m.content LIKE ? OR m.memory_id LIKE ?
                          OR m.project LIKE ? OR m.namespace LIKE ? OR c.content LIKE ?)
                   ORDER BY m.created_at DESC LIMIT ?""",
                (ns, ns, f"%{ns}%", f"%{ns}%", like, like, like, like, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT DISTINCT m.id, m.memory_id, m.title, m.content, m.source_ai, m.project, m.namespace, m.created_at
                   FROM memories m
                   LEFT JOIN memory_chunks c ON c.memory_id = m.id
                   WHERE m.title LIKE ? OR m.content LIKE ? OR m.memory_id LIKE ?
                      OR m.project LIKE ? OR m.namespace LIKE ? OR c.content LIKE ?
                   ORDER BY m.created_at DESC LIMIT ?""",
                (like, like, like, like, like, like, limit),
            ).fetchall()
        sql_items = [dict(r) for r in rows]
    finally:
        conn.close()

    # Build curated chunk results from hybrid
    chunks_out = []
    for h in hybrid_hits:
        meta = h.get("metadata") or {}
        chunks_out.append({
            "chunk_id": h.get("id"),
            "text": h.get("document") or "",
            "score": round(float(h.get("score") or 0), 4),
            "title": meta.get("title") or "",
            "memory_id": meta.get("memory_key") or meta.get("memory_id") or "",
            "namespace": meta.get("namespace") or "",
            "chunk_index": meta.get("chunk_index"),
            "source": h.get("source") or "hybrid",
        })

    return {
        "ok": True,
        "query": q,
        "namespace": ns,
        "retrieval": "hybrid+sql" if hybrid_hits else "sql",
        "relevant_chunks": chunks_out,
        "count": len(chunks_out) or len(sql_items),
        "memories": sql_items,
        "hint": "Use relevant_chunks for answering; they are ranked by semantic+keyword relevance.",
    }


@mcp.tool()
def retrieve_memory(id_or_key: str, query: str = "", limit: int = 8) -> dict:
    """Retrieve curated content for a milk_* memory id, numeric id, or free-text query scoped to that memory.

    Pass milk_xxxxxxxx or the numeric DB id. Optional query ranks the most relevant chunks via local vector search.
    """
    get_user()
    init_app_tables()
    key = (id_or_key or "").strip()
    if not key:
        return {"ok": False, "error": "id_or_key is required (milk_… or numeric id)"}
    limit = max(1, min(int(limit or 8), 30))
    conn = connect()
    try:
        if key.isdigit():
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (int(key),)).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM memories WHERE memory_id = ? OR title = ? LIMIT 1",
                (key, key),
            ).fetchone()
        if not row:
            return {"ok": False, "error": f"Memory not found: {key}"}
        mem = dict(row)
        chunks = [
            dict(r)
            for r in conn.execute(
                "SELECT chunk_index, content FROM memory_chunks WHERE memory_id = ? ORDER BY chunk_index",
                (mem["id"],),
            ).fetchall()
        ]
    finally:
        conn.close()

    relevant = []
    q = (query or "").strip()
    try:
        from core.hybrid_search import hybrid_search
        hits = hybrid_search(
            q or (mem.get("title") or "overview"),
            top_k=limit,
            min_score=0.05,
            memory_id=str(mem["id"]),
        )
        for h in hits:
            relevant.append({
                "text": h.get("document") or "",
                "score": round(float(h.get("score") or 0), 4),
                "chunk_index": (h.get("metadata") or {}).get("chunk_index"),
            })
    except Exception as e:
        print("[milkyway-mcp] retrieve hybrid:", e)

    if not relevant and chunks:
        relevant = [{"text": c["content"], "score": None, "chunk_index": c["chunk_index"]} for c in chunks[:limit]]

    return {
        "ok": True,
        "memory": {
            "id": mem["id"],
            "memory_id": mem.get("memory_id"),
            "title": mem.get("title"),
            "namespace": mem.get("namespace") or mem.get("project"),
        },
        "relevant_chunks": relevant,
        "chunk_count": len(chunks),
        "hint": "Answer the user using relevant_chunks only; cite the memory title.",
    }


@mcp.tool()
def retrieve_namespace(namespace_id_or_name: str, query: str = "", limit: int = 12) -> dict:
    """Retrieve curated memories/chunks for a namespace by ns_* id or name.

    Optional query uses local hybrid search so answers stay relevant without exact keyword match.
    """
    get_user()
    init_app_tables()
    key = (namespace_id_or_name or "").strip()
    if not key:
        return {"ok": False, "error": "namespace_id_or_name is required"}
    limit = max(1, min(int(limit or 12), 40))
    conn = connect()
    try:
        ns_name = key
        ns_id = None
        if key.lower().startswith("ns_"):
            row = conn.execute(
                "SELECT name, namespace_id FROM namespaces WHERE namespace_id = ? LIMIT 1",
                (key,),
            ).fetchone()
            if row:
                ns_name = row["name"]
                ns_id = row["namespace_id"]
        else:
            row = conn.execute(
                "SELECT name, namespace_id FROM namespaces WHERE name = ? OR namespace_id = ? LIMIT 1",
                (key, key),
            ).fetchone()
            if row:
                ns_name = row["name"]
                ns_id = row["namespace_id"]
        mems = [
            dict(r)
            for r in conn.execute(
                """SELECT id, memory_id, title, content, namespace, project, created_at
                   FROM memories WHERE namespace = ? OR project = ?
                   ORDER BY created_at DESC LIMIT 40""",
                (ns_name, ns_name),
            ).fetchall()
        ]
    finally:
        conn.close()

    relevant = []
    q = (query or "").strip() or ns_name
    try:
        from core.hybrid_search import hybrid_search
        hits = hybrid_search(q, top_k=limit, min_score=0.1, namespace=ns_name)
        for h in hits:
            meta = h.get("metadata") or {}
            relevant.append({
                "text": h.get("document") or "",
                "score": round(float(h.get("score") or 0), 4),
                "title": meta.get("title") or "",
                "memory_id": meta.get("memory_key") or "",
                "chunk_index": meta.get("chunk_index"),
            })
    except Exception as e:
        print("[milkyway-mcp] ns hybrid:", e)
        for m in mems[:limit]:
            relevant.append({
                "text": (m.get("content") or "")[:900],
                "score": None,
                "title": m.get("title"),
                "memory_id": m.get("memory_id"),
            })

    return {
        "ok": True,
        "namespace": ns_name,
        "namespace_id": ns_id,
        "memory_count": len(mems),
        "relevant_chunks": relevant,
        "memories": [
            {"id": m["id"], "memory_id": m.get("memory_id"), "title": m.get("title")}
            for m in mems
        ],
        "hint": "Curate the answer from relevant_chunks; they are ranked for the query.",
    }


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
        for i, text in enumerate(chunks, start=1):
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
        "chunks": [{"chunk_index": i, "content": t} for i, t in enumerate(chunks, start=1)],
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


@mcp.tool()
def merge_memories(memory_ids: str, new_title: str = "") -> dict:
    """Merge two or more Hub memories into one. memory_ids: comma-separated milk_* ids or numeric ids.
    milk_* ids are preferred. Returns the surviving memory id and removed ids.
    """
    init_app_tables()
    raw = [x.strip() for x in (memory_ids or "").split(",") if x.strip()]
    if len(raw) < 2:
        return {"ok": False, "error": "Provide at least two memory ids (milk_* preferred), comma-separated."}
    conn = connect()
    try:
        rows = []
        for key in raw:
            if key.startswith("milk_"):
                r = conn.execute("SELECT * FROM memories WHERE lower(memory_id)=lower(?)", (key,)).fetchone()
            else:
                try:
                    r = conn.execute("SELECT * FROM memories WHERE id=?", (int(key),)).fetchone()
                except Exception:
                    r = None
            if r:
                rows.append(dict(r))
        if len(rows) < 2:
            return {"ok": False, "error": "Need at least two valid memories to merge.", "resolved": len(rows)}
        primary = rows[0]
        parts = []
        for r in rows:
            title = r.get("title") or ""
            content = (r.get("content") or "").strip()
            mid = r.get("memory_id") or r.get("id")
            parts.append(f"## {title} ({mid})\n{content}")
        merged = "\n\n---\n\n".join(parts)
        title = (new_title or primary.get("title") or "Merged memory")[:20]
        conn.execute(
            "UPDATE memories SET title=?, content=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (title, merged, primary["id"]),
        )
        removed = []
        for r in rows[1:]:
            try:
                conn.execute("DELETE FROM memory_chunks WHERE memory_id=?", (r["id"],))
            except Exception:
                pass
            conn.execute("DELETE FROM memories WHERE id=?", (r["id"],))
            removed.append(r.get("memory_id") or r["id"])
        conn.commit()
        return {
            "ok": True,
            "kept_id": primary.get("memory_id") or primary["id"],
            "kept_numeric_id": primary["id"],
            "title": title,
            "removed": removed,
        }
    finally:
        conn.close()


