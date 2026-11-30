"""Calcul des embeddings.

En production, seul Fog 1 (et le script d'ingestion) charge le modèle : l'embedding
d'une question est calculé une seule fois puis transmis à Fog 2 et au Cloud.
IMPORTANT : la base (Fog 2 et Cloud) doit être indexée avec le MÊME modèle.
"""
import hashlib
from typing import List

import numpy as np

from . import config
from .texte import mots


class Embedder:
    def __init__(self, backend: str = None, modele: str = None):
        self.backend = backend or config.EMBED_BACKEND
        self.modele = modele or config.EMBED_MODEL
        if self.backend == "hash":
            # Uniquement pour les tests hors ligne : sac de mots haché (pas de sémantique).
            self.dim = 384
            self._model = None
        else:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.modele, device="cpu")
            self.dim = self._model.get_sentence_embedding_dimension()

    def encode(self, textes: List[str]) -> List[List[float]]:
        if not textes:
            return []
        if self._model is None:
            return [self._hash(t) for t in textes]
        vecs = self._model.encode(
            textes, normalize_embeddings=True, batch_size=32, show_progress_bar=False
        )
        return np.asarray(vecs, dtype=np.float32).round(6).tolist()

    def encode_un(self, texte: str) -> List[float]:
        return self.encode([texte])[0]

    def _hash(self, texte: str) -> List[float]:
        v = np.zeros(self.dim, dtype=np.float32)
        for m in mots(texte):
            h = int(hashlib.md5(m.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 9) % 2 else -1.0
        n = np.linalg.norm(v)
        return (v / n if n else v).round(6).tolist()
