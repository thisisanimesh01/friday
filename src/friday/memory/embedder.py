# Minimal embedder with lazy optional SentenceTransformer import.
# This module must not import heavy libraries at import time to keep CLI "m" activation lightweight.

import hashlib
import logging
import re
from typing import List

# Optional import of SentenceTransformer performed lazily inside embed() when needed.

def _load_sentence_transformer():
    """Attempt to import SentenceTransformer; return the class or None.
    Suppressed stdout/stderr to avoid side‑effects during import.
    """
    try:
        # Import inside function to avoid eager loading on module import.
        from sentence_transformers import SentenceTransformer  # type: ignore
        return SentenceTransformer
    except Exception as e:
        logging.getLogger("embedder").warning(f"SentenceTransformer unavailable: {e}")
        return None


def embed(text: str) -> List[float]:
    """Generate a deterministic embedding for *text*.

    If the optional ``sentence_transformers`` package is available, use it to produce a
    high‑quality semantic embedding. Otherwise fall back to a lightweight hashing‑based
    vector (dimension 128) that preserves lexical similarity and works offline.
    """
    # Try the heavy model first – only import when function is called.
    st_class = _load_sentence_transformer()
    if st_class is not None:
        try:
            model = st_class('all-MiniLM-L6-v2')
            return model.encode(text, show_progress_bar=False).tolist()
        except Exception as e:
            logging.getLogger("embedder").warning(f"SentenceTransformer model load failed: {e}")
            # Fall back to deterministic method.

    # Deterministic fallback: simple hashing‑based vector (dim=128)
    dim = 128
    vec = [0.0] * dim
    clean = text.lower().strip()
    words = re.findall(r"\b\w+\b", clean)
    if not words and clean:
        words = [clean]
    # Preserve the existing non-cryptographic buckets for stored vectors.
    for w in words:
        h = int(hashlib.md5(w.encode("utf-8"), usedforsecurity=False).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
        vec[idx] += 2.0 * sign
    # Character 3‑gram features
    padded = f" {clean} "
    for i in range(len(padded) - 2):
        ngram = padded[i:i+3]
        h = int(hashlib.md5(ngram.encode("utf-8"), usedforsecurity=False).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
        vec[idx] += 0.5 * sign
    # L2 normalise
    norm = sum(x * x for x in vec) ** 0.5
    if norm > 0:
        vec = [round(x / norm, 6) for x in vec]
    return vec
