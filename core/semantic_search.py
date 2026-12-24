"""Vector semantic search over local ChromaDB."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.embedding_engine import embed_query
from core.vector_database import query_vectors


def semantic_search(
    query: str,
    *,
    top_k: int = 8,
    min_score: float = 0.25,
    memory_id: Optional[str] = None,
    namespace: Optional[str] = None,
) -> List[Dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []
    emb = embed_query(q)
    where = None
    if memory_id:
        where = {"memory_id": str(memory_id)}
    elif namespace:
        where = {"namespace": namespace}
    hits = query_vectors(emb, n_results=top_k, where=where)
    # Filter weak matches — do not pad with junk
    return [h for h in hits if float(h.get("score") or 0) >= min_score]
