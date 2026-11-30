"""Base vectorielle utilisée par Fog 2 (base locale) et le Cloud (base complète).

- Si ChromaDB est installé : collection persistante, distance cosinus.
- Sinon : repli automatique sur une petite base NumPy persistée sur disque
  (pratique pour tester ou sur une machine très limitée).

Les embeddings sont TOUJOURS fournis de l'extérieur (calculés par Fog 1 ou par le
script d'ingestion) : aucun modèle n'est chargé ici, ce qui garde le Cloud léger.

Métadonnées standard d'un passage :
  source (str), chunk (int), updated_at (float, epoch), diffuser (0/1), origine (str)
"""
import json
import logging
import threading
import time
from pathlib import Path
from typing import List, Optional

import numpy as np

log = logging.getLogger("vectorstore")


def _meta_propre(m: Optional[dict]) -> dict:
    m = dict(m or {})
    propre = {}
    for k, v in m.items():
        if v is None:
            continue
        if isinstance(v, bool):
            propre[k] = int(v)
        elif isinstance(v, (int, float, str)):
            propre[k] = v
        else:
            propre[k] = str(v)
    propre.setdefault("source", "inconnue")
    propre.setdefault("updated_at", time.time())
    propre.setdefault("diffuser", 0)
    return propre


class VectorStore:
    def __init__(self, dossier, nom: str):
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.nom = nom
        self._lock = threading.RLock()
        self.backend = "numpy"
        try:
            import chromadb
            from chromadb.config import Settings

            self._client = chromadb.PersistentClient(
                path=str(self.dossier / "chroma"), settings=Settings(anonymized_telemetry=False)
            )
            self._col = self._client.get_or_create_collection(
                name=nom, metadata={"hnsw:space": "cosine"}, embedding_function=None
            )
            self.backend = "chromadb"
        except ImportError:
            log.warning("ChromaDB absent : utilisation de la base NumPy de repli.")
            self._init_numpy()
        except Exception as e:  # ex. version de sqlite trop ancienne
            log.warning("ChromaDB inutilisable (%s) : utilisation de la base NumPy de repli.", e)
            self._init_numpy()

    # ------------------------------------------------------------------ API publique
    def count(self) -> int:
        with self._lock:
            if self.backend == "chromadb":
                return self._col.count()
            return len(self._ids)

    def upsert(self, ids: List[str], documents: List[str], embeddings: List[List[float]],
               metadatas: Optional[List[dict]] = None) -> int:
        if not ids:
            return 0
        if not (len(ids) == len(documents) == len(embeddings)):
            raise ValueError("ids, documents et embeddings doivent avoir la même longueur")
        metas = [_meta_propre(m) for m in (metadatas or [{}] * len(ids))]
        embs = [[float(x) for x in e] for e in embeddings]
        with self._lock:
            if self.backend == "chromadb":
                self._col.upsert(ids=list(ids), documents=list(documents), embeddings=embs, metadatas=metas)
            else:
                self._upsert_numpy(list(ids), list(documents), embs, metas)
        return len(ids)

    def search(self, embedding: List[float], k: int = 5) -> List[dict]:
        """Renvoie les k passages les plus proches : [{id, texte, source, score}] (score = cosinus)."""
        with self._lock:
            n = self.count()
            if n == 0 or not embedding:
                return []
            k = max(1, min(k, n))
            if self.backend == "chromadb":
                res = self._col.query(
                    query_embeddings=[[float(x) for x in embedding]], n_results=k,
                    include=["documents", "metadatas", "distances"],
                )
                sortie = []
                for i, doc, meta, dist in zip(res["ids"][0], res["documents"][0],
                                              res["metadatas"][0], res["distances"][0]):
                    meta = meta or {}
                    sortie.append({
                        "id": i, "texte": doc or "", "source": str(meta.get("source", "")),
                        "score": round(max(0.0, min(1.0, 1.0 - float(dist))), 4),
                    })
                return sortie
            return self._search_numpy(embedding, k)

    def compter_diffuses(self) -> int:
        """Nombre de passages marqués « à diffuser » aux Fogs (sans charger les embeddings)."""
        with self._lock:
            if self.backend == "chromadb":
                return len(self._col.get(where={"diffuser": 1}, include=[])["ids"])
            return sum(1 for m in self._metas if int(m.get("diffuser", 0)) == 1)

    def export(self, depuis: float = 0.0, limite: int = 500, decalage: int = 0,
               seulement_diffuses: bool = True) -> dict:
        """Passages modifiés après `depuis` (pour la synchro Fog 2 <- Cloud)."""
        with self._lock:
            if self.backend == "chromadb":
                conds = [{"updated_at": {"$gt": float(depuis)}}]
                if seulement_diffuses:
                    conds.append({"diffuser": 1})
                where = conds[0] if len(conds) == 1 else {"$and": conds}
                res = self._col.get(where=where, limit=limite, offset=decalage,
                                    include=["documents", "metadatas", "embeddings"])
                embs = res.get("embeddings")
                embs = [] if embs is None else [[float(x) for x in e] for e in embs]
                return {"ids": list(res["ids"]), "documents": list(res["documents"] or []),
                        "embeddings": embs, "metadatas": list(res["metadatas"] or [])}
            idx = [i for i, m in enumerate(self._metas)
                   if float(m.get("updated_at", 0)) > depuis
                   and (not seulement_diffuses or int(m.get("diffuser", 0)) == 1)]
            idx = idx[decalage:decalage + limite]
            return {"ids": [self._ids[i] for i in idx], "documents": [self._docs[i] for i in idx],
                    "embeddings": [self._mat[i].tolist() for i in idx],
                    "metadatas": [self._metas[i] for i in idx]}

    # ------------------------------------------------------------------ repli NumPy
    def _init_numpy(self):
        self.backend = "numpy"
        self._f_json = self.dossier / f"{self.nom}.json"
        self._f_npy = self.dossier / f"{self.nom}.npy"
        self._ids, self._docs, self._metas = [], [], []
        self._mat = np.zeros((0, 0), dtype=np.float32)
        if self._f_json.exists() and self._f_npy.exists():
            d = json.loads(self._f_json.read_text(encoding="utf-8"))
            self._ids, self._docs, self._metas = d["ids"], d["documents"], d["metadatas"]
            self._mat = np.load(self._f_npy)
        self._pos = {i: n for n, i in enumerate(self._ids)}

    def _upsert_numpy(self, ids, docs, embs, metas):
        vecs = np.asarray(embs, dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        vecs = vecs / np.where(norms == 0, 1, norms)
        if self._mat.size == 0:
            self._mat = np.zeros((0, vecs.shape[1]), dtype=np.float32)
        nouveaux = []
        for j, i in enumerate(ids):
            if i in self._pos:
                n = self._pos[i]
                self._docs[n], self._metas[n], self._mat[n] = docs[j], metas[j], vecs[j]
            else:
                self._pos[i] = len(self._ids)
                self._ids.append(i)
                self._docs.append(docs[j])
                self._metas.append(metas[j])
                nouveaux.append(vecs[j])
        if nouveaux:
            self._mat = np.vstack([self._mat, np.asarray(nouveaux)])
        self._sauver_numpy()

    def _sauver_numpy(self):
        tmp = self._f_json.with_suffix(".tmp")
        tmp.write_text(json.dumps({"ids": self._ids, "documents": self._docs, "metadatas": self._metas},
                                  ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._f_json)
        with open(self._f_npy, "wb") as f:
            np.save(f, self._mat)

    def _search_numpy(self, embedding, k):
        v = np.asarray(embedding, dtype=np.float32)
        n = np.linalg.norm(v)
        v = v / n if n else v
        sims = self._mat @ v
        top = np.argsort(-sims)[:k]
        return [{"id": self._ids[i], "texte": self._docs[i],
                 "source": str(self._metas[i].get("source", "")),
                 "score": round(float(max(0.0, min(1.0, sims[i]))), 4)} for i in top]
