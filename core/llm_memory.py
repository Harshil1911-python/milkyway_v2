"""LLM helpers: settings, organize/chunk, chat with memories."""
from __future__ import annotations

import os
import re
from pathlib import Path

# Max length for memory name / namespace name (enforced in app + UI)
NAME_MAX_LEN = 20

_DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "docs" / "semanticchunking" / "RULES.md"

_FALLBACK_RULES = """
Intelligent Semantic Chunking rules (summary):
- Split by meaning, not by character/word/token limits.
- One primary subject per chunk; keep related sentences, Q&A pairs, and table rows together.
- Ideal size 100–300 words (up to 500 for complex explanations); completeness > size.
- Deduplicate exact and paraphrased repeats; preserve unique details and mark conflicts.
- Every chunk must be independently understandable (expand pronouns with entity names).
- Preserve entity relationships, source facts only — never invent information.
- Multi-URL: process each URL independently first; classify same/complementary/overlapping/unrelated;
  never merge unrelated sources; keep source attribution; continue on partial URL failures.
""".strip()


def ensure_settings_table(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS app_settings ("
        " key TEXT PRIMARY KEY,"
        " value TEXT,"
        " updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
        ")"
    )
    db.commit()


def get_setting(db, key, default=None):
    ensure_settings_table(db)
    row = db.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    try:
        val = row["value"]
    except Exception:
        val = row[0]
    return val if val is not None else default


def set_setting(db, key, value):
    ensure_settings_table(db)
    db.execute(
        "INSERT INTO app_settings (key, value, updated_at) VALUES (?,?,CURRENT_TIMESTAMP) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
        (key, value),
    )
    db.commit()


def llm_settings(db):
    return {
        "api_key": (get_setting(db, "llm_api_key") or "").strip(),
        "base_url": (get_setting(db, "llm_base_url") or "https://api.groq.com/openai/v1").rstrip("/"),
        "model": (get_setting(db, "llm_model") or "openai/gpt-oss-20b").strip(),
    }


def load_default_semantic_rules() -> str:
    """Load RULES.md from docs/semanticchunking, with a short fallback."""
    try:
        if _DEFAULT_RULES_PATH.is_file():
            text = _DEFAULT_RULES_PATH.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                return text
    except Exception as e:
        print("[milkyway] load_default_semantic_rules:", e)
    return _FALLBACK_RULES


def get_semantic_rules(db) -> str:
    """
    Active semantic-chunking rules for the LLM.
    Priority: admin override in app_settings → docs/semanticchunking/RULES.md → built-in fallback.
    """
    override = (get_setting(db, "semantic_chunking_rules") or "").strip()
    if override:
        return override
    return load_default_semantic_rules()


def call_llm(db, messages, temperature=0.2, max_tokens=4096, model=None, api_key=None, base_url=None):
    import httpx

    cfg = llm_settings(db)
    key = (api_key or cfg["api_key"] or "").strip()
    base = (base_url or cfg["base_url"] or "https://api.groq.com/openai/v1").rstrip("/")
    mdl = (model or cfg["model"] or "openai/gpt-oss-20b").strip()
    if not key:
        raise RuntimeError("No API key configured. Add one in Settings or the Playground menu.")
    url = base + "/chat/completions"
    payload = {
        "model": mdl,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=45.0) as client:
        resp = client.post(url, json=payload, headers=headers)
    if resp.status_code >= 400:
        raise RuntimeError("LLM error %s: %s" % (resp.status_code, resp.text[:300]))
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def organize_and_chunk_text(db, title, raw_text, source_url="", multi_url_context=None):
    """
    Organize page text and produce semantic chunks using Intelligent Semantic Chunking rules.
    multi_url_context: optional list of other source summaries when processing multiple URLs.
    """
    text = (raw_text or "").strip()
    if not text:
        return title or "Untitled", "", []
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    organized = text
    chunks = []
    rules = get_semantic_rules(db)
    # Cap rules length so the prompt stays within model context
    rules_for_prompt = rules[:12000] if len(rules) > 12000 else rules

    multi_note = ""
    if multi_url_context:
        multi_note = (
            "\nThis page is part of a multi-URL import. Other sources in this batch:\n"
            + "\n".join("- %s" % s for s in multi_url_context[:12])
            + "\nApply Multi-URL / Cross-Document rules: keep source attribution, "
            "dedupe overlaps, do not merge unrelated topics.\n"
        )

    try:
        system_msg = (
            "You are a professional knowledge organizer. "
            "Produce clean plain-language semantic chunks for retrieval. "
            "Never invent facts. Never use markdown links, raw URLs, or **bold** markers in chunks."
        )
        prompt = (
            "SEMANTIC CHUNKING RULES (follow strictly):\n\n"
            "%s\n\n"
            "---\n"
            "TASK\n"
            "1. Clean SOURCE TEXT: remove navigation, ads, cookies, footers, repeated menus.\n"
            "2. Keep only useful facts, services, FAQs, contact info, and explanations.\n"
            "3. Write the full organized note in plain text (optional short headings).\n"
            "4. Then output a line exactly:\n"
            "---CHUNKS---\n"
            "5. Then one chunk per block, each starting with CHUNK: on its own line.\n"
            "   Format each chunk as:\n"
            "   CHUNK: <short title>\n"
            "   <2–6 sentences of self-contained plain text>\n"
            "   Rules for every chunk:\n"
            "   - One primary topic only (e.g. one service, company overview, one FAQ).\n"
            "   - Self-contained: expand pronouns with the company/entity name.\n"
            "   - NO markdown (no #, **, [], () links, no raw URLs).\n"
            "   - NO duplicate or overlapping facts across chunks.\n"
            "   - Each chunk MUST be at least 50 complete words (prefer 80–250); never mid-sentence cuts.\n   - Write dense, readable prose with minimal blank lines; no raw markdown tables or link syntax.\n"
            "%s"
            "Source URL: %s\n"
            "Title hint: %s\n\n"
            "SOURCE TEXT:\n%s\n"
        ) % (
            rules_for_prompt,
            multi_note,
            source_url or "unknown",
            title or "unknown",
            text[:14000],
        )
        out = call_llm(
            db,
            [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=6000,
        )
        if "---CHUNKS---" in out:
            body, chunk_part = out.split("---CHUNKS---", 1)
            organized = body.strip()
            current = []
            for line in chunk_part.splitlines():
                raw = line.rstrip()
                if raw.strip().upper().startswith("CHUNK:"):
                    if current:
                        chunks.append("\n".join(current).strip())
                    current = [raw.strip()[6:].strip()]
                elif raw.strip():
                    if current is not None:
                        current.append(raw.strip())
            if current:
                chunks.append("\n".join(current).strip())
            # strip accidental CHUNK: leftovers
            chunks = [c[6:].strip() if c.upper().startswith("CHUNK:") else c for c in chunks]
        else:
            organized = out.strip()
    except Exception as e:
        print("[milkyway] organize_and_chunk_text LLM fallback:", e)
        organized = text

    if not chunks:
        try:
            from core.chunking import semantic_chunks
            chunks = semantic_chunks(organized)
        except Exception:
            parts = [p.strip() for p in re.split(r"\n\s*\n", organized) if p.strip()]
            buf = ""
            for p in parts:
                if not buf:
                    buf = p
                elif len(buf) + 2 + len(p) <= 1200:
                    buf = buf + "\n\n" + p
                else:
                    chunks.append(buf)
                    buf = p
            if buf:
                chunks.append(buf)
            if not chunks and organized:
                chunks = [organized[:1500]]
    try:
        from core.chunking import dedupe_chunks, clean_text
        chunks = [clean_text(c) for c in chunks]
        chunks = dedupe_chunks(chunks)
        # Merge auto chunks shorter than 50 words
        min_words = 50
        merged = []
        buf = ""
        for c in chunks:
            if not buf:
                buf = c
            elif len(buf.split()) < min_words:
                buf = buf + "\n\n" + c
            else:
                merged.append(buf)
                buf = c
        if buf:
            if merged and len(buf.split()) < min_words:
                merged[-1] = merged[-1] + "\n\n" + buf
            else:
                merged.append(buf)
        chunks = merged
    except Exception:
        pass
    chunks = [c[:3500] for c in chunks[:32]]
    return (title or "Imported page").strip(), organized, chunks
