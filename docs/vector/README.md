# Milkyway local vector search (ChromaDB)

Fully **local** semantic retrieval. No OpenAI / Groq / cloud embedding APIs.

## Components

| Module | Role |
|--------|------|
| `core/embedding_engine.py` | `all-MiniLM-L6-v2` via sentence-transformers |
| `core/vector_database.py` | Persistent ChromaDB client |
| `core/document_indexer.py` | Index / delete memory chunks |
| `core/semantic_search.py` | Vector similarity search |
| `core/hybrid_search.py` | BM25 + vector RRF fusion |

## Install (local)

```bash
pip install -r requirements.txt
# Optional OCR for images:
#   macOS: brew install tesseract
#   Ubuntu: sudo apt-get install tesseract-ocr
```

First run downloads MiniLM once into `models/` (or `MILKYWAY_MODEL_DIR`).

## Paths

- Chroma data: `data/chroma/` (or `MILKYWAY_CHROMA_DIR`)
- Model cache: `models/all-MiniLM-L6-v2/` (or `MILKYWAY_MODEL_DIR`)

On **Render**, attach a persistent disk and set:

```
MILKYWAY_CHROMA_DIR=/var/data/chroma
MILKYWAY_MODEL_DIR=/var/data/models
MILKYWAY_DB=/var/data/milkyway.db
```

## When indexing happens

- After **Generate / Re-generate chunks** on a memory
- Manual: `POST /api/vector/reindex/<memory_id>`
- Memory delete removes its vectors

## Search APIs

- `GET /api/vector/status` — model + chroma health
- `POST /api/vector/search` — `{ "query": "...", "top_k": 8, "min_score": 0.15 }`
- Playground chat automatically runs hybrid search for context

## Offline

After the model is cached, embedding + search work **without internet**.  
LLM answers in Playground still need your configured inference API (separate from vectors).
