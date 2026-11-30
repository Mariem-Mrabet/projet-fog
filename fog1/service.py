"""Logique de Fog 1 (Yessine) : entrée, embedding, cache, complexité, charge, journal.

Fog 1 ne parle qu'à Fog 2. Parcours :
  1. embedding de la question (calculé une seule fois, transmis ensuite à tous)
  2. cache sémantique : similarité >= SEUIL_CACHE -> réponse immédiate (route "cache")
  3. sinon : évaluation de la complexité (> MAX_MOTS mots -> force_cloud) puis appel Fog 2
  4. mise en cache des réponses validées, journalisation de la route
"""
import logging
import time

from common import client, config, load
from common.embedder import Embedder

from .cache import CacheSemantique
from .journal import Journal

log = logging.getLogger("fog1")

ROUTES_CACHABLES = {"local", "local_verifie", "cloud"}


class Fog1:
    def __init__(self, embedder: Embedder = None, cache: CacheSemantique = None, journal: Journal = None):
        self.embedder = embedder or Embedder()
        self.cache = cache or CacheSemantique(config.DATA_DIR / "fog1" / "cache.json")
        self.journal = journal or Journal(config.DATA_DIR / "fog1" / "routes.jsonl")

    def ask(self, query: str) -> dict:
        t0 = time.perf_counter()
        q = " ".join((query or "").split())
        if not q:
            return {"answer": "La question est vide.", "route": "erreur", "validated": False}

        charge = load.etat()
        light = charge["surcharge"]
        emb = self.embedder.encode_un(q)
        t_emb = (time.perf_counter() - t0) * 1000

        entree, sim = self.cache.chercher(emb, light=light)
        nb_mots = len(q.split())
        force_cloud = nb_mots > config.MAX_MOTS

        if entree is not None and sim >= config.SEUIL_CACHE:
            res = {"answer": entree["answer"], "route": "cache", "validated": True,
                   "score": round(sim, 4), "sources": entree.get("sources", []),
                   "details": {"route_origine": entree.get("route")}}
        else:
            try:
                r = client.post(f"{config.FOG2_URL}/answer_local",
                                {"query": q, "embedding": emb, "force_cloud": force_cloud},
                                timeout=config.TIMEOUT_FOG2)
                res = {"answer": r.get("answer", ""), "route": r.get("route", "?"),
                       "validated": bool(r.get("validated")), "score": r.get("score"),
                       "sources": r.get("sources", []), "details": r.get("details", {})}
            except client.ErreurService as e:
                log.error("Fog 2 injoignable : %s", e)
                res = {"answer": "Le service est momentanément indisponible (Fog 2 injoignable). "
                                 "Réessayez dans un instant.",
                       "route": "erreur", "validated": False, "score": None, "sources": [],
                       "details": {"erreur": str(e)}}
            if res["validated"] and res["route"] in ROUTES_CACHABLES and res["answer"]:
                self.cache.ajouter(q, emb, res["answer"], res["route"], res["sources"])

        latence = (time.perf_counter() - t0) * 1000
        res["latence_ms"] = round(latence, 1)
        res.setdefault("details", {})
        res["details"].update({"embedding_ms": round(t_emb, 1), "nb_mots": nb_mots,
                               "light_fog1": light, "cpu_fog1": charge["cpu"], "ram_fog1": charge["ram"]})
        self.journal.ecrire({
            "question": q[:200], "route": res["route"], "validated": res["validated"],
            "score": res.get("score"), "latence_ms": res["latence_ms"], "nb_mots": nb_mots,
            "force_cloud": force_cloud, "light_fog1": light,
            "raison_cloud": res["details"].get("raison_cloud"),
        })
        log.info("route=%s validee=%s score=%s %.0f ms | %s", res["route"], res["validated"],
                 res.get("score"), latence, q[:60])
        return res

    def embed(self, textes):
        return self.embedder.encode(textes)
