"""Index Milkyway memory chunks into local ChromaDB."""
from __future__ import annotations

from datetime import datetime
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
) -> Dict[str, Any]:
    """Replace existing vectors for this memory with fresh chunk embeddings."""
    from core.vector_database import delete_by_memory_id, upsert_chunks
    from core.embedding_engine import embed_texts

    mid = str(memory_pk)
    delete_by_memory_id(mid)
    texts = [(c or "").strip() for c in chunks if (c or "").strip()]
    if not texts:
        return {"ok": True, "indexed": 0, "memory_id": mid}

    ids = ["mem%s_c%d" % (mid, i + 1) for i in range(len(texts))]
    now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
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
    embeddings = embed_texts(texts)
    n = upsert_chunks(ids, texts, metas, embeddings)
    return {"ok": True, "indexed": n, "memory_id": mid}


def remove_memory_index(memory_pk: int) -> Dict[str, Any]:
    from core.vector_database import delete_by_memory_id

    n = delete_by_memory_id(str(memory_pk))
    return {"ok": True, "removed": n}
