"""Index Milkyway memory chunks into local ChromaDB (optional dependency)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence


def index_memory_chunks(
    memory_pk: int,
    title: str,
    chunks: Sequence[str],
    *,
    memory_id: str = "",
    namespace: str = "",
    source_url: str = "",
    category: str = "memory",
    background: bool = False,
) -> Dict[str, Any]:
    """Index chunks into Chroma. Never raises — vector stack is optional."""
    if background:
        import threading

        def _run():
            try:
                _index_memory_chunks_sync(
                    memory_pk, title, list(chunks),
                    memory_id=memory_id, namespace=namespace,
                    source_url=source_url, category=category,
                )
            except Exception as e:
                print("[milkyway] vector index skip:", e)

        threading.Thread(target=_run, daemon=True, name="milkyway-index").start()
        return {"ok": True, "indexed": -1, "memory_id": str(memory_pk), "background": True}
    try:
        return _index_memory_chunks_sync(
            memory_pk, title, chunks,
            memory_id=memory_id, namespace=namespace,
            source_url=source_url, category=category,
        )
    except Exception as e:
        print("[milkyway] vector index skip:", e)
        return {"ok": False, "indexed": 0, "error": str(e)[:200]}


def _index_memory_chunks_sync(
    memory_pk: int,
    title: str,
    chunks: Sequence[str],
    *,
    memory_id: str = "",
    namespace: str = "",
    source_url: str = "",
    category: str = "memory",
) -> Dict[str, Any]:
    try:
        from core.vector_database import delete_by_memory_id, upsert_chunks
        from core.embedding_engine import embed_texts
    except Exception as e:
        print("[milkyway] vector deps missing:", e)
        return {"ok": False, "indexed": 0, "error": "vector deps not installed"}

    mid = str(memory_pk)
    try:
        delete_by_memory_id(mid)
    except Exception as e:
        print("[milkyway] chroma delete skip:", e)

    texts = [(c or "").strip() for c in chunks if (c or "").strip()]
    if not texts:
        return {"ok": True, "indexed": 0, "memory_id": mid}

    ids = ["mem%s_c%d" % (mid, i + 1) for i in range(len(texts))]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    metas = []
    for i, text in enumerate(texts):
        metas.append(
            {
                "memory_id": mid,
                "memory_key": memory_id or "",
                "title": (title or "")[:200],
                "chunk_index": i + 1,
                "chunk_id": ids[i],
                "source_url": (source_url or "")[:500],
                "namespace": (namespace or "")[:100],
                "category": category,
                "created_at": now,
            }
        )
    try:
        embeddings = embed_texts(texts)
        n = upsert_chunks(ids, texts, metas, embeddings)
        return {"ok": True, "indexed": n, "memory_id": mid}
    except Exception as e:
        print("[milkyway] embed/upsert skip:", e)
        return {"ok": False, "indexed": 0, "error": str(e)[:200]}


def remove_memory_index(memory_pk: int) -> Dict[str, Any]:
    try:
        from core.vector_database import delete_by_memory_id
        n = delete_by_memory_id(str(memory_pk))
        return {"ok": True, "removed": n}
    except Exception as e:
        print("[milkyway] vector delete skip:", e)
        return {"ok": False, "removed": 0, "error": str(e)[:200]}
