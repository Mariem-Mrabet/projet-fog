"""Cache sémantique de Fog 1.

Une question dont l'embedding est à une similarité >= SEUIL_CACHE d'une question
déjà résolue et VALIDÉE reçoit directement la réponse mémorisée (chemin "cache").
Le cache apprend : chaque réponse validée (locale ou Cloud) y est ajoutée.
Persisté dans un fichier JSON pour survivre aux redémarrages.
"""
import json
import threading
import time
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from common import config

SEUIL_DOUBLON = 0.98  # au-dessus : on remplace l'entrée existante au lieu d'en ajouter une


def _normer(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v)
    return v / n if n else v


class CacheSemantique:
    def __init__(self, chemin, max_entrees: int = None, ttl_h: float = None):
        self.chemin = Path(chemin)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.max_entrees = max_entrees or config.CACHE_MAX
        self.ttl = (ttl_h if ttl_h is not None else config.CACHE_TTL_H) * 3600
        self._lock = threading.RLock()
        self.entrees: List[dict] = []
        self._mat: Optional[np.ndarray] = None
        self._charger()

    # ------------------------------------------------------------------ public
    def chercher(self, embedding, light: bool = False) -> Tuple[Optional[dict], float]:
        """Renvoie (entrée la plus proche, similarité) ou (None, 0.0)."""
        with self._lock:
            if self._mat is None or not len(self.entrees):
                return None, 0.0
            v = _normer(embedding)
            mat, decalage = self._mat, 0
            if light and len(self.entrees) > config.CACHE_RECENT_LIGHT:
                # Mode allégé : on ne compare qu'aux entrées les plus récentes.
                decalage = len(self.entrees) - config.CACHE_RECENT_LIGHT
                mat = mat[decalage:]
            sims = mat @ v
            i = int(np.argmax(sims))
            sim = float(sims[i])
            e = self.entrees[decalage + i]
            if time.time() - e["ts"] > self.ttl:
                return None, 0.0
            if sim >= config.SEUIL_CACHE:
                e["hits"] = e.get("hits", 0) + 1
            return e, sim

    def ajouter(self, question: str, embedding, reponse: str, route: str, sources: list = None):
        v = _normer(embedding)
        sources = [
            {"texte": (s.get("texte") or "")[:300], "source": s.get("source", ""),
             "score": s.get("score", 0), "origine": s.get("origine", "fog")}
            for s in (sources or [])[:3]
        ]
        entree = {"question": question[:500], "answer": reponse, "route": route,
                  "sources": sources, "emb": v.round(6).tolist(), "ts": time.time(), "hits": 0}
        with self._lock:
            if self._mat is not None and len(self.entrees):
                sims = self._mat @ v
                i = int(np.argmax(sims))
                if float(sims[i]) >= SEUIL_DOUBLON:
                    self.entrees[i] = entree
                    self._mat[i] = v
                    self._sauver()
                    return
            self.entrees.append(entree)
            self._purger()
            self._reconstruire()
            self._sauver()

    def vider(self):
        with self._lock:
            self.entrees = []
            self._mat = None
            self._sauver()

    def taille(self) -> int:
        return len(self.entrees)

    # ------------------------------------------------------------------ interne
    def _purger(self):
        maintenant = time.time()
        self.entrees = [e for e in self.entrees if maintenant - e["ts"] <= self.ttl]
        if len(self.entrees) > self.max_entrees:
            self.entrees = self.entrees[-self.max_entrees:]

    def _reconstruire(self):
        self._mat = (np.asarray([e["emb"] for e in self.entrees], dtype=np.float32)
                     if self.entrees else None)

    def _charger(self):
        if self.chemin.exists():
            try:
                self.entrees = json.loads(self.chemin.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                self.entrees = []
        self._purger()
        self._reconstruire()

    def _sauver(self):
        tmp = self.chemin.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.entrees, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.chemin)
