"""LLM helpers: settings, organize/chunk, chat with memories."""
from __future__ import annotations

import re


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


def call_llm(db, messages, temperature=0.2, max_tokens=4096):
    import httpx

    cfg = llm_settings(db)
    if not cfg["api_key"]:
        raise RuntimeError("No API key configured. Add one in Settings.")
    url = cfg["base_url"] + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": "Bearer " + cfg["api_key"],
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=90.0) as client:
        resp = client.post(url, json=payload, headers=headers)
    if resp.status_code >= 400:
        raise RuntimeError("LLM error %s: %s" % (resp.status_code, resp.text[:300]))
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def organize_and_chunk_text(db, title, raw_text, source_url=""):
    text = (raw_text or "").strip()
    if not text:
        return title or "Untitled", "", []
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    organized = text
    chunks = []
    try:
        prompt = (
            "You are a knowledge organizer for a memory system.\n"
            "Given webpage text, produce clean, well-structured memory content.\n\n"
            "Rules:\n"
            "- Remove navigation, ads, cookie notices, footers, and repeated chrome.\n"
            "- Keep useful facts, explanations, and lists.\n"
            "- Use clear markdown headings and short paragraphs.\n"
            "- Do not invent facts that are not in the source.\n"
            "- At the end, after the full organized content, output a line exactly:\n"
            "---CHUNKS---\n"
            'Then list 3 to 12 semantic chunks, each on its own line, prefixed with "CHUNK: ".\n'
            "Each chunk should be a self-contained idea (1 to 4 sentences).\n\n"
            "Source URL: %s\n"
            "Title hint: %s\n\n"
            "SOURCE TEXT:\n%s\n"
        ) % (source_url or "unknown", title or "unknown", text[:14000])
        out = call_llm(
            db,
            [
                {
                    "role": "system",
                    "content": "You organize web content into clean structured memory notes and semantic chunks.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=6000,
        )
        if "---CHUNKS---" in out:
            body, chunk_part = out.split("---CHUNKS---", 1)
            organized = body.strip()
            for line in chunk_part.splitlines():
                line = line.strip()
                if line.upper().startswith("CHUNK:"):
                    line = line[6:].strip()
                if line:
                    chunks.append(line)
        else:
            organized = out.strip()
    except Exception as e:
        print("[milkyway] organize_and_chunk_text LLM fallback:", e)
        organized = text

    if not chunks:
        parts = [p.strip() for p in re.split(r"\n\s*\n", organized) if p.strip()]
        buf = ""
        for p in parts:
            if len(buf) + len(p) < 900:
                buf = (buf + "\n\n" + p).strip()
            else:
                if buf:
                    chunks.append(buf)
                buf = p
        if buf:
            chunks.append(buf)
        if not chunks and organized:
            chunks = [organized[:1200]]
    chunks = [c[:2000] for c in chunks[:24]]
    return (title or "Imported page").strip(), organized, chunks
