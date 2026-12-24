"""Professional semantic chunking — clean prose, topic units, strict dedupe, 1-indexed."""
from __future__ import annotations

import hashlib
import re
from typing import Dict, List, Optional, Tuple


def clean_text(text: str) -> str:
    """Strip markdown chrome, broken link syntax, and navigation noise."""
    if not text:
        return ""
    t = text.replace("\r\n", "\n").replace("\r", "\n")

    # Markdown images ![alt](url) → alt
    t = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", t)
    # Markdown links [label](url) → label
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    # Bare URLs (keep domain only if alone on a line is skipped later)
    t = re.sub(r"https?://[^\s\)\]]+", "", t)
    # Markdown emphasis / headings markers left as plain text headings
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"\*([^*]+)\*", r"\1", t)
    t = re.sub(r"__([^_]+)__", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    # Common scrape artifacts
    t = re.sub(r"\\+", "", t)
    t = re.sub(r"\[\s*\]|\(\s*\)", "", t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    # Drop pure nav crumbs, CTAs, and empty metric counters
    drop_exact = {
        "home", "menu", "skip to content", "cookie", "accept all", "privacy policy",
        "get free quote", "book now", "send message", "learn more", "read more",
        "our work", "prestiged clients", "schedule your free consultation",
        "book a consultation", "get a free quote", "our services",
    }
    drop_re = re.compile(
        r"^(?:"
        r"get free quote|book now|send message|learn more|read more|"
        r"schedule your free consultation|book a consultation|"
        r"\d+\s*(?:\+)?\s*(?:projects?|years?|clients?|reviews?|team members?|satisfaction)?|"
        r"0\s*%?"
        r")$",
        re.I,
    )
    lines = []
    for line in t.split("\n"):
        s = line.strip()
        if not s:
            lines.append("")
            continue
        low = s.lower()
        if low in drop_exact:
            continue
        if drop_re.match(s):
            continue
        if re.fullmatch(r"[\W_]+", s):
            continue
        # collapse repeated identical consecutive titles later
        lines.append(s)
    # Remove consecutive duplicate lines
    deduped = []
    for s in lines:
        if deduped and s and s == deduped[-1]:
            continue
        deduped.append(s)
    t = "\n".join(deduped)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t


def _normalize_for_dedupe(text: str) -> str:
    t = (text or "").lower().strip()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"[^\w\s]", "", t)
    return t


def _fingerprint(text: str) -> str:
    return hashlib.sha1(_normalize_for_dedupe(text).encode("utf-8")).hexdigest()[:16]


def _similarity_ratio(a: str, b: str) -> float:
    ta = set(_normalize_for_dedupe(a).split())
    tb = set(_normalize_for_dedupe(b).split())
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def dedupe_chunks(chunks: List[str], similarity_threshold: float = 0.72) -> List[str]:
    """Aggressive near-duplicate removal; keep the longer/more complete unit."""
    kept: List[str] = []
    for c in chunks:
        c = (c or "").strip()
        if not c or len(c) < 25:
            continue
        is_dup = False
        for i, existing in enumerate(kept):
            # substring containment
            na, nb = _normalize_for_dedupe(c), _normalize_for_dedupe(existing)
            if not na or not nb:
                continue
            if na in nb or nb in na:
                if len(c) > len(existing):
                    kept[i] = c
                is_dup = True
                break
            if _similarity_ratio(c, existing) >= similarity_threshold:
                if len(c) > len(existing) * 1.05:
                    kept[i] = c
                is_dup = True
                break
        if not is_dup:
            kept.append(c)
    return kept


def _split_by_headings(text: str) -> List[Tuple[str, str]]:
    """
    Split into (title, body) using heading-like lines.
    Returns at least one section.
    """
    lines = text.split("\n")
    sections: List[Tuple[str, List[str]]] = []
    current_title = ""
    current_body: List[str] = []

    def flush():
        nonlocal current_title, current_body
        body = "\n".join(current_body).strip()
        if current_title or body:
            sections.append((current_title.strip(), body))
        current_title, current_body = "", []

    heading_re = re.compile(
        r"^(?:"
        r"#{1,6}\s+.+"  # markdown heading (already stripped # but keep pattern)
        r"|[A-Z][A-Za-z0-9][A-Za-z0-9 &/|,\-]{1,60}"  # Title Case short line
        r")$"
    )

    for line in lines:
        s = line.strip()
        if not s:
            if current_body:
                current_body.append("")
            continue
        # Treat short title-like lines as headings when followed by body content
        is_heading = False
        if len(s) <= 80 and not s.endswith((".", ",", ";")):
            words = s.split()
            if 1 <= len(words) <= 12:
                # Starts with capital or looks like section label
                if s[0].isupper() or s.lower() in (
                    "our services", "who are we", "about us", "contact", "our work",
                    "clients", "testimonials", "faq", "services", "overview",
                ):
                    # Don't treat normal sentences as headings
                    if not re.search(r"\b(the|and|with|from|that|this|your|our)\b.*\b(the|and|with)\b", s.lower()) or len(words) <= 5:
                        is_heading = True
        if is_heading and (current_body or current_title):
            flush()
            current_title = s
        elif is_heading and not current_title and not current_body:
            current_title = s
        else:
            current_body.append(s)
    flush()
    if not sections:
        return [("", text.strip())]
    return [(t, b) for t, b in sections if t or b]


def _pack_paragraphs(text: str, ideal_max: int = 700, hard_max: int = 1200) -> List[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paras:
        return [text] if text.strip() else []
    out: List[str] = []
    buf = ""
    for p in paras:
        if not buf:
            buf = p
        elif len(buf) + 2 + len(p) <= ideal_max:
            buf = buf + "\n\n" + p
        else:
            out.append(buf)
            buf = p
        while len(buf) > hard_max:
            # sentence split
            parts = re.split(r"(?<=[.!?])\s+", buf)
            piece = ""
            rest = []
            for i, s in enumerate(parts):
                if not piece or len(piece) + 1 + len(s) <= ideal_max:
                    piece = (piece + " " + s).strip()
                else:
                    rest = parts[i:]
                    break
            if piece:
                out.append(piece)
            buf = " ".join(rest).strip()
            if not rest:
                buf = ""
                break
    if buf:
        out.append(buf)
    return out


def _drop_noise_lines(text: str) -> str:
    cta = re.compile(
        r"^(get\s+(a\s+)?free\s+quote|contact\s+us|learn\s+more|read\s+more|"
        r"sign\s+up|subscribe|book\s+(a\s+)?call|click\s+here|our\s+services)$",
        re.I,
    )
    out = []
    for line in text.split("\n"):
        s = line.strip()
        if not s:
            out.append("")
            continue
        if cta.match(s):
            continue
        # Drop lines that are only concatenated CTAs
        if len(s) < 40 and "quote" in s.lower() and "service" in s.lower():
            continue
        out.append(s)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def semantic_chunks(
    text: str,
    *,
    ideal_min: int = 50,
    ideal_max: int = 700,
    hard_max: int = 1200,
) -> List[str]:
    """
    Produce clean, self-contained knowledge units.
    Prefer one topic per chunk; strip markdown/URL noise; dedupe aggressively.
    """
    text = clean_text(text or "")
    text = _drop_noise_lines(text)
    if not text:
        return []

    sections = _split_by_headings(text)
    chunks: List[str] = []

    for title, body in sections:
        body = body.strip()
        if not body and not title:
            continue
        if not body:
            # title-only is useless
            continue
        # If body is long, pack paragraphs under same title
        parts = _pack_paragraphs(body, ideal_max=ideal_max, hard_max=hard_max)
        for i, part in enumerate(parts):
            part = part.strip()
            if len(part) < ideal_min and chunks and not title:
                # merge tiny fragment into previous
                chunks[-1] = chunks[-1] + "\n\n" + part
                continue
            if title:
                # Only prefix title on first part of section
                label = title if i == 0 else title
                unit = f"{label}\n\n{part}" if part else label
            else:
                unit = part
            chunks.append(unit.strip())

    # Expand "list of services" bodies into one chunk per service when clear
    expanded: List[str] = []
    service_line = re.compile(
        r"^([A-Z][A-Za-z0-9][A-Za-z0-9 /&()\-]{2,48})\s+([A-Z].{20,})$"
    )
    for c in chunks:
        lines = [ln.strip() for ln in c.split("\n") if ln.strip()]
        if len(lines) >= 3:
            hits = []
            other = []
            for ln in lines:
                m = service_line.match(ln)
                if m:
                    name, desc = m.group(1).strip(), m.group(2).strip()
                    # Title should be short label, not a sentence fragment
                    if "," in name or len(name.split()) > 6 or name.lower().startswith(("at ", "the ", "we ", "our ")):
                        other.append(ln)
                    else:
                        hits.append((name, desc))
                else:
                    other.append(ln)
            if len(hits) >= 2:
                head = other[0] if other else "Service"
                for name, desc in hits:
                    expanded.append(f"{name}\n\n{name}: {desc}")
                # keep leftover intro if substantial
                intro = "\n".join(other).strip()
                if intro and len(intro) > 80:
                    expanded.insert(0, intro)
                continue
        expanded.append(c)
    chunks = expanded

    chunks = dedupe_chunks(chunks)
    # Final cleanup pass
    cleaned = []
    for c in chunks:
        c = clean_text(c)
        if c and len(c.split()) >= 8:  # temporary; merge below to 50
            cleaned.append(c)

    # Merge consecutive undersized units until each has >= min_words (default 50)
    min_words = 50
    merged: List[str] = []
    buf = ""
    for c in cleaned:
        if not buf:
            buf = c
            continue
        if len(buf.split()) < min_words:
            buf = buf + "\n\n" + c
        else:
            merged.append(buf.strip())
            buf = c
    if buf:
        if merged and len(buf.split()) < min_words:
            merged[-1] = (merged[-1] + "\n\n" + buf).strip()
        else:
            merged.append(buf.strip())

    # Final pass: drop empty; if still under 50 and only one chunk, keep it
    final = []
    for c in merged:
        c = clean_text(c)
        if not c:
            continue
        if len(c.split()) >= min_words or not final:
            final.append(c)
        else:
            final[-1] = (final[-1] + "\n\n" + c).strip()
    return final or ([text[:hard_max]] if text else [])


def chunk_title_and_body(chunk: str) -> Tuple[str, str]:
    """Split a stored chunk into display title + body."""
    lines = [ln.strip() for ln in (chunk or "").split("\n") if ln.strip()]
    if not lines:
        return ("Untitled", "")
    if len(lines) == 1:
        s = lines[0]
        if len(s) <= 80:
            return (s, s)
        return (s[:72].rstrip() + "…", s)
    title = lines[0]
    if len(title) > 90:
        title = title[:87].rstrip() + "…"
    body = "\n".join(lines[1:]).strip()
    return (title, body or lines[0])


def try_llm_chunks(db, title: str, text: str, source_url: str = "") -> Optional[List[str]]:
    try:
        from core.llm_memory import llm_settings, organize_and_chunk_text

        cfg = llm_settings(db)
        if not (cfg.get("api_key") or "").strip():
            return None
        _, _, chunks = organize_and_chunk_text(db, title or "Memory", text, source_url=source_url)
        chunks = [clean_text(c) for c in (chunks or []) if (c or "").strip()]
        chunks = [c for c in chunks if len(c) >= 20]
        if not chunks:
            return None
        return dedupe_chunks(chunks)
    except Exception as e:
        print("[milkyway] try_llm_chunks:", e)
        return None


def chunk_memory_content(db, title: str, content: str, prefer_llm: bool = True) -> List[str]:
    text = (content or "").strip()
    if not text:
        return []
    if prefer_llm:
        llm_chunks = try_llm_chunks(db, title, text)
        if llm_chunks:
            return llm_chunks
    return semantic_chunks(text)


def format_chunk_card(index: int, content: str) -> Dict:
    t, b = chunk_title_and_body(content)
    preview = b if b else t
    if len(preview) > 220:
        preview = preview[:217].rstrip() + "…"
    return {
        "index": index,
        "title": t,
        "body": b,
        "preview": preview,
        "content": content,
        "word_count": len((content or "").split()),
    }
