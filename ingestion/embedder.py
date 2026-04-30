"""
embedder.py
-----------
100% FREE local embeddings using sentence-transformers.
Model: all-MiniLM-L6-v2 — fast, lightweight, excellent quality.
Downloads once (~90MB), then runs fully offline on CPU.
"""

import logging
from typing import List
import numpy as np
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# Best free model: fast on CPU, 384-dim embeddings, excellent semantic quality
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


class Embedder:
    """Singleton embedding model wrapper."""

    _instance = None
    _model = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            logger.info(f"Loading embedding model: {MODEL_NAME}")
            cls._instance._model = SentenceTransformer(MODEL_NAME)
            logger.info("Embedding model loaded successfully.")
        return cls._instance

    def embed(self, text: str) -> List[float]:
        """Embed a single string. Returns a list of floats."""
        if not text or not text.strip():
            return [0.0] * 384
        vec = self._model.encode(text, normalize_embeddings=True)
        return vec.tolist()

    def embed_batch(self, texts: List[str], batch_size: int = 64) -> List[List[float]]:
        """
        Embed a list of strings efficiently.
        Uses batched processing so even 10,000 chunks work fine on CPU.
        """
        if not texts:
            return []
        logger.info(f"Embedding {len(texts)} chunks (batch_size={batch_size})...")
        vecs = self._model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=len(texts) > 100,
        )
        logger.info(f"Embedding complete.")
        return [v.tolist() for v in vecs]
