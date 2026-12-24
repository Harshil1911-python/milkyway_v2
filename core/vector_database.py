"""ChromaDB persistent local vector store for Milkyway chunks."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from core.embedding_engine import chroma_persist_dir, embed_texts

_lock = threading.Lock()
_client = None
_collection = None
COLLECTION_NAME = "milkyway_chunks"


def _get_client():
    global _client
    if _client is not None:
        return _client
    try:
        import chromadb
        from chromadb.config import Settings
    except ImportError as e:
        raise RuntimeError(
            "chromadb is not installed. Run: pip install chromadb"
        ) from e
    path = chroma_persist_dir()
    path.mkdir(parents=True, exist_ok=True)
    _client = chromadb.PersistentClient(
        path=str(path),
        settings=Settings(anonymized_telemetry=False, allow_reset=True),
    )
    return _client


def get_collection():
    global _collection
    with _lock:
        if _collection is not None:
            return _collection
        client = _get_client()
        _collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine", "milkyway": "1"},
        )
        return _collection


def chroma_status() -> dict:
    try:
        col = get_collection()
        return {
            "ok": True,
            "path": str(chroma_persist_dir()),
            "collection": COLLECTION_NAME,
            "count": col.count(),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)[:300], "path": str(chroma_persist_dir())}


def upsert_chunks(
    ids: Sequence[str],
    documents: Sequence[str],
    metadatas: Sequence[Dict[str, Any]],
    embeddings: Optional[Sequence[Sequence[float]]] = None,
) -> int:
    """Upsert chunk rows. Generates local embeddings if not provided."""
    if not ids:
        return 0
    if embeddings is None:
        embeddings = embed_texts(list(documents))
    col = get_collection()
    # Chroma accepts batch upsert
    col.upsert(
        ids=list(ids),
        documents=list(documents),
        metadatas=[dict(m) for m in metadatas],
        embeddings=[list(e) for e in embeddings],
    )
    return len(ids)


def delete_by_memory_id(memory_id: str | int) -> int:
    """Remove all vectors for a memory."""
    col = get_collection()
    mid = str(memory_id)
    try:
        # Chroma where filter
        existing = col.get(where={"memory_id": mid}, include=[])
        ids = existing.get("ids") or []
        if ids:
            col.delete(ids=ids)
        return len(ids)
    except Exception:
        try:
            col.delete(where={"memory_id": mid})
            return 0
        except Exception:
            return 0


def query_vectors(
    query_embedding: Sequence[float],
    n_results: int = 8,
    where: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    col = get_collection()
    kwargs: Dict[str, Any] = {
        "query_embeddings": [list(query_embedding)],
        "n_results": max(1, min(n_results, 50)),
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where
    try:
        res = col.query(**kwargs)
    except Exception:
        # Retry without where if filter fails
        kwargs.pop("where", None)
        res = col.query(**kwargs)
    out: List[Dict[str, Any]] = []
    ids = (res.get("ids") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]
    for i, doc_id in enumerate(ids):
        dist = float(dists[i]) if i < len(dists) else 1.0
        # cosine distance → similarity
        sim = 1.0 - dist if dist <= 2 else 0.0
        out.append(
            {
                "id": doc_id,
                "document": docs[i] if i < len(docs) else "",
                "metadata": metas[i] if i < len(metas) else {},
                "distance": dist,
                "score": sim,
            }
        )
    return out
