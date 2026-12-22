"""Shared semantic chunking helpers — structure-aware, deduplicated, 1-indexed."""
from __future__ import annotations

import hashlib
import re
from typing import List, Optional


def _normalize_for_dedupe(text: str) -> str:
    t = (text or "").lower().strip()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"[^\w\s]", "", t)
    return t


def _fingerprint(text: str) -> str:
    return hashlib.sha1(_normalize_for_dedupe(text).encode("utf-8")).hexdigest()[:16]


def _similarity_ratio(a: str, b: str) -> float:
    """Cheap token Jaccard similarity for near-duplicate detection."""
    ta = set(_normalize_for_dedupe(a).split())
    tb = set(_normalize_for_dedupe(b).split())
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def dedupe_chunks(chunks: List[str], similarity_threshold: float = 0.82) -> List[str]:
    """Remove exact and near-duplicate chunks; keep the longer/more informative one."""
    kept: List[str] = []
    seen_fp = set()
    for c in chunks:
        c = (c or "").strip()
        if not c:
            continue
        fp = _fingerprint(c)
        if fp in seen_fp:
            continue
        is_dup = False
        for i, existing in enumerate(kept):
            if _similarity_ratio(c, existing) >= similarity_threshold:
                # Prefer the longer (more complete) version
                if len(c) > len(existing) * 1.1:
                    kept[i] = c
                    seen_fp.add(_fingerprint(c))
                is_dup = True
                break
        if not is_dup:
            kept.append(c)
            seen_fp.add(fp)
    return kept


def semantic_chunks(
    text: str,
    *,
    ideal_min: int = 80,
    ideal_max: int = 900,
    hard_max: int = 1600,
) -> List[str]:
    """
    Structure-aware chunking without an LLM:
    - Prefer paragraph boundaries, then sentences
    - Merge tiny fragments; split only oversized blocks
    - Deduplicate before return
    Chunk indices elsewhere should be 1-based (chunk 1, 2, 3…).
    """
    text = (text or "").strip()
    if not text:
        return []

    # Normalize newlines; keep markdown-ish headings as break points
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)

    # Split on blank lines first (paragraphs / sections)
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(parts) <= 1:
        # Sentence split as fallback
        parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

    # Further split any part that is still huge on sentence boundaries
    refined: List[str] = []
    for p in parts:
        if len(p) <= hard_max:
            refined.append(p)
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", p) if s.strip()]
        if not sentences:
            # hard cut as last resort
            for i in range(0, len(p), hard_max):
                refined.append(p[i : i + hard_max].strip())
            continue
        buf = ""
        for s in sentences:
            if not buf:
                buf = s
            elif len(buf) + 1 + len(s) <= hard_max:
                buf = buf + " " + s
            else:
                refined.append(buf)
                buf = s
        if buf:
            refined.append(buf)

    # Merge small consecutive parts toward ideal_max
    chunks: List[str] = []
    buf = ""
    for part in refined:
        if not buf:
            buf = part
            continue
        combined_len = len(buf) + 2 + len(part)
        # Don't merge if both are already substantial and different topics (heuristic: heading-like start)
        part_is_heading = bool(re.match(r"^#{1,6}\s+\S|^[A-Z][A-Za-z0-9 &/\-]{2,40}$", part.split("\n", 1)[0].strip()))
        if combined_len <= ideal_max and not part_is_heading:
            buf = buf + "\n\n" + part
        elif len(buf) < ideal_min and combined_len <= hard_max:
            buf = buf + "\n\n" + part
        else:
            chunks.append(buf)
            buf = part
    if buf:
        chunks.append(buf)

    chunks = dedupe_chunks(chunks)
    return chunks or [text[:hard_max]]


def number_chunks(chunks: List[str]) -> List[dict]:
    """Return list of {index: 1-based, content: str}."""
    out = []
    for i, c in enumerate(chunks, start=1):
        out.append({"index": i, "content": c})
    return out


def try_llm_chunks(db, title: str, text: str, source_url: str = "") -> Optional[List[str]]:
    """If LLM is configured, use organize_and_chunk_text; else return None."""
    try:
        from core.llm_memory import llm_settings, organize_and_chunk_text

        cfg = llm_settings(db)
        if not (cfg.get("api_key") or "").strip():
            return None
        _, _, chunks = organize_and_chunk_text(db, title or "Memory", text, source_url=source_url)
        chunks = [c.strip() for c in (chunks or []) if (c or "").strip()]
        if not chunks:
            return None
        return dedupe_chunks(chunks)
    except Exception as e:
        print("[milkyway] try_llm_chunks:", e)
        return None


def chunk_memory_content(db, title: str, content: str, prefer_llm: bool = True) -> List[str]:
    """Best-effort semantic chunks for a memory: LLM if available, else structure-aware local."""
    text = (content or "").strip()
    if not text:
        return []
    if prefer_llm:
        llm_chunks = try_llm_chunks(db, title, text)
        if llm_chunks:
            return llm_chunks
    return semantic_chunks(text)
