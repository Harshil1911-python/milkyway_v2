"""Hybrid retrieval: local vector search + BM25 keyword search, fused with RRF."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def bm25_rank(
    query: str,
    corpus: Sequence[Tuple[str, str]],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> List[Tuple[str, float]]:
    """
    corpus: list of (doc_id, text)
    returns sorted (doc_id, score) descending
    """
    q_tokens = _tokenize(query)
    if not q_tokens or not corpus:
        return []
    docs = [(did, _tokenize(txt)) for did, txt in corpus]
    N = len(docs)
    avgdl = sum(len(toks) for _, toks in docs) / max(N, 1)
    df: Counter = Counter()
    for _, toks in docs:
        for t in set(toks):
            df[t] += 1
    scores: Dict[str, float] = defaultdict(float)
    for did, toks in docs:
        tf = Counter(toks)
        dl = len(toks) or 1
        for qt in q_tokens:
            if qt not in tf:
                continue
            n_q = df.get(qt, 0)
            idf = math.log(1 + (N - n_q + 0.5) / (n_q + 0.5))
            freq = tf[qt]
            denom = freq + k1 * (1 - b + b * dl / max(avgdl, 1e-9))
            scores[did] += idf * (freq * (k1 + 1)) / max(denom, 1e-9)
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    return ranked


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[str]],
    *,
    k: int = 60,
) -> List[Tuple[str, float]]:
    scores: Dict[str, float] = defaultdict(float)
    for ranked in ranked_lists:
        for rank, doc_id in enumerate(ranked, start=1):
            scores[doc_id] += 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda x: -x[1])


def hybrid_search(
    query: str,
    *,
    top_k: int = 8,
    min_score: float = 0.15,
    memory_id: Optional[str] = None,
    namespace: Optional[str] = None,
    sqlite_chunks: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Combine Chroma vector hits with BM25 over provided sqlite_chunks (or vector docs).
    sqlite_chunks items: {id, document, metadata}
    """
    from core.semantic_search import semantic_search

    vector_hits = semantic_search(
        query,
        top_k=max(top_k * 2, 10),
        min_score=0.0,  # filter later after fusion
        memory_id=memory_id,
        namespace=namespace,
    )
    by_id: Dict[str, Dict[str, Any]] = {}
    for h in vector_hits:
        by_id[h["id"]] = {
            "id": h["id"],
            "document": h.get("document") or "",
            "metadata": h.get("metadata") or {},
            "vector_score": float(h.get("score") or 0),
            "bm25_score": 0.0,
            "score": float(h.get("score") or 0),
            "source": "vector",
        }

    # Build BM25 corpus from vector docs + optional sqlite extras
    corpus: List[Tuple[str, str]] = []
    for h in vector_hits:
        corpus.append((h["id"], h.get("document") or ""))
    if sqlite_chunks:
        for row in sqlite_chunks:
            rid = str(row.get("id") or row.get("chunk_id") or "")
            if not rid:
                continue
            doc = row.get("document") or row.get("content") or ""
            if rid not in by_id:
                by_id[rid] = {
                    "id": rid,
                    "document": doc,
                    "metadata": row.get("metadata") or {},
                    "vector_score": 0.0,
                    "bm25_score": 0.0,
                    "score": 0.0,
                    "source": "bm25",
                }
            corpus.append((rid, doc))

    bm25 = bm25_rank(query, corpus)
    max_bm = bm25[0][1] if bm25 else 1.0
    for did, sc in bm25:
        if did in by_id:
            by_id[did]["bm25_score"] = sc / max(max_bm, 1e-9)
            by_id[did]["source"] = "hybrid" if by_id[did].get("vector_score") else "bm25"

    vec_order = [h["id"] for h in sorted(vector_hits, key=lambda x: -float(x.get("score") or 0))]
    bm_order = [did for did, _ in bm25]
    fused = reciprocal_rank_fusion([vec_order, bm_order])

    results: List[Dict[str, Any]] = []
    for did, rrf in fused:
        item = by_id.get(did)
        if not item:
            continue
        # Combined score: blend RRF with vector/bm25 signals
        item["rrf"] = rrf
        item["score"] = 0.55 * float(item.get("vector_score") or 0) + 0.25 * float(
            item.get("bm25_score") or 0
        ) + 0.20 * rrf
        results.append(item)

    results.sort(key=lambda x: -float(x.get("score") or 0))
    filtered = [r for r in results if float(r.get("score") or 0) >= min_score]
    return filtered[:top_k]
