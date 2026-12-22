# Semantic Chunking

This folder holds the **Intelligent Semantic Chunking** rules used when Milkyway imports webpages or pushes memories to the Hub.

| File | Purpose |
|------|---------|
| [RULES.md](./RULES.md) | Full single-document + multi-URL rules for the AI |

## How rules are applied

1. **Default** — content of `RULES.md` is loaded at runtime by `core/llm_memory.py`.
2. **Admin override** — Settings → **Semantic Chunking Rules** stores a custom version in the `app_settings` table (`semantic_chunking_rules` key). While a non-empty override exists, it replaces the file.
3. **Reset** — Settings “Reset to defaults” clears the override so `RULES.md` is used again.

The LLM prompt for `organize_and_chunk_text` always includes the active rules (truncated if extremely long).

## Name limits

Memory **name** and namespace **name** are limited to **20 characters** (UI `maxlength` + server validation).
