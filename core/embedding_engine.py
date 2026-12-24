"""Local embedding engine — sentence-transformers all-MiniLM-L6-v2 only.

No external APIs. Model is downloaded once and cached on disk.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import List, Optional, Sequence, Union

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
_MODEL_CACHE = Path(os.environ.get("MILKYWAY_MODEL_DIR") or (ROOT / "models" / "all-MiniLM-L6-v2"))
_CHROMA_DIR = Path(os.environ.get("MILKYWAY_CHROMA_DIR") or (ROOT / "data" / "chroma"))

_lock = threading.Lock()
_model = None
_model_error: Optional[str] = None


def model_cache_dir() -> Path:
    return _MODEL_CACHE


def chroma_persist_dir() -> Path:
    return _CHROMA_DIR


def is_model_cached() -> bool:
    return (_MODEL_CACHE / "config.json").exists() or (
        (_MODEL_CACHE.parent / "sentence-transformers_all-MiniLM-L6-v2").exists()
    )


def is_model_ready() -> bool:
    return _model is not None


def embedding_status() -> dict:
    """Report whether the local model is ready."""
    global _model, _model_error
    return {
        "ready": _model is not None,
        "cached": is_model_cached(),
        "model": DEFAULT_MODEL,
        "cache_dir": str(_MODEL_CACHE),
        "error": _model_error,
    }


def load_embedding_model(force: bool = False):
    """Load all-MiniLM-L6-v2 from local cache (download once if missing)."""
    global _model, _model_error
    with _lock:
        if _model is not None and not force:
            return _model
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:
            _model_error = (
                "sentence-transformers is not installed. "
                "Run: pip install sentence-transformers torch"
            )
            raise RuntimeError(_model_error) from e
        try:
            _MODEL_CACHE.mkdir(parents=True, exist_ok=True)
            # Prefer local folder if it already has files; else download into cache
            if (_MODEL_CACHE / "config.json").exists():
                _model = SentenceTransformer(str(_MODEL_CACHE))
            else:
                # Avoid multi-minute model download inside a web request (causes 502 on Render)
                if os.environ.get("MILKYWAY_ALLOW_MODEL_DOWNLOAD", "0") != "1":
                    _model_error = (
                        "Embedding model not cached locally. "
                        "Set MILKYWAY_ALLOW_MODEL_DOWNLOAD=1 once to download, "
                        "or pre-bake models into the image."
                    )
                    raise RuntimeError(_model_error)
                _model = SentenceTransformer(DEFAULT_MODEL, cache_folder=str(_MODEL_CACHE.parent))
                # Attempt to persist under our fixed path for offline reuse
                try:
                    _model.save(str(_MODEL_CACHE))
                except Exception:
                    pass
            _model_error = None
            return _model
        except Exception as e:
            _model_error = (
                "Failed to load local embedding model all-MiniLM-L6-v2: %s. "
                "Ensure the model is installed offline after first download."
            ) % e
            _model = None
            raise RuntimeError(_model_error) from e


def embed_texts(
    texts: Sequence[str],
    batch_size: int = 32,
    normalize: bool = True,
) -> List[List[float]]:
    """Embed a batch of strings locally. Raises if model unavailable."""
    if not texts:
        return []
    model = load_embedding_model()
    cleaned = [(t or "").strip() or " " for t in texts]
    vectors = model.encode(
        cleaned,
        batch_size=batch_size,
        show_progress_bar=False,
        normalize_embeddings=normalize,
        convert_to_numpy=True,
    )
    return [v.tolist() for v in vectors]


def embed_query(text: str) -> List[float]:
    vecs = embed_texts([text or " "], batch_size=1)
    return vecs[0]
