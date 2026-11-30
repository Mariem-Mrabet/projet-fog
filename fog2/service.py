"""Logique de Fog 2 (Anis) : recherche locale, score de confiance, choix du chemin,
appel du Cloud avec le contexte local, synchronisation de la base.

Chemins :
  score >= SEUIL_LOCAL                  -> Fog 3 /generate (verify=False)      route "local"
  SEUIL_VERIFIE <= score < SEUIL_LOCAL  -> Fog 3 /generate (verify=True)       route "local_verifie"
                                           (échec de vérification -> Cloud assisté)
  score < SEUIL_VERIFIE, requête longue -> Cloud /answer + Fog 3 /validate     route "cloud"
  Cloud sans réponse après TIMEOUT_CLOUD -> Fog 3 réponse dégradée             route "degrade"
"""
import json
import logging
import threading
import time

from common import client, config, load
from common.activite import Activite
from common.prompts import PREFIXE_DEGRADE, reponse_extractive
from common.vectorstore import VectorStore

log = logging.getLogger("fog2")

COULEUR_ROUTE = {"local": "vert", "local_verifie": "vert", "cloud": "violet", "degrade": "orange"}
DECISION = {
    "local": "Fog 3 génère la réponse (score ≥ seuil local)",
    "local_verifie": "Fog 3 génère puis vérifie la réponse (score entre les deux seuils)",
    "cloud": "Cloud assisté (contexte local envoyé), puis validation par Fog 3",
    "degrade": "Cloud sans réponse : réponse dégradée à partir des passages locaux",
}
RAISON_CLOUD = {
    "score_faible": "score de confiance inférieur au seuil vérifié",
    "requete_longue": "requête de plus de MAX_MOTS mots (complexe)",
    "verification_echouee": "Fog 3 a refusé la réponse locale",
    "fog3_injoignable": "Fog 3 injoignable",
}


def score_confiance(passages: list) -> float:
    """Score = 0,8 x meilleur passage + 0,2 x moyenne des 3 meilleurs (cosinus, 0..1)."""
    if not passages:
        return 0.0
    s = [float(p["score"]) for p in passages]
    top3 = s[:3]
    return round(0.8 * s[0] + 0.2 * sum(top3) / len(top3), 4)


class Fog2:
    def __init__(self, store: VectorStore = None):
        self.store = store or VectorStore(config.DATA_DIR / "fog2", "fog_local")
        self._f_sync = config.DATA_DIR / "fog2" / "sync_state.json"
        self._f_sync.parent.mkdir(parents=True, exist_ok=True)
        self._lock_sync = threading.Lock()
        self.derniere_sync = self._lire_sync()
        self.heure_sync = self._lire_sync("le")  # heure de la dernière synchro réussie
        self.activite = Activite()

    # ================================================================== question
    def answer_local(self, query: str, embedding: list, force_cloud: bool = False) -> dict:
        t0 = time.perf_counter()
        res = self._answer_local(query, embedding, force_cloud)
        self._noter(query, res, (time.perf_counter() - t0) * 1000)
        return res

    def _noter(self, query: str, res: dict, ms: float):
        d = res.get("details", {})
        route = res.get("route", "?")
        sources = res.get("sources") or []
        cloud = d.get("cloud") if isinstance(d.get("cloud"), dict) else {}
        validation = d.get("validation") if isinstance(d.get("validation"), dict) else {}
        lignes = [
            ("Score de confiance", f"{res.get('score')}  (local ≥ {config.SEUIL_LOCAL}, vérifié ≥ {config.SEUIL_VERIFIE})"),
            ("Décision", DECISION.get(route, route)),
            ("Raison de l'appel au Cloud", RAISON_CLOUD.get(d.get("raison_cloud"), d.get("raison_cloud"))),
            ("Passages trouvés en local", f"{d.get('nb_passages_locaux')} en {d.get('recherche_ms')} ms"),
            ("Passages utilisés" if route == "cloud" else "Meilleurs passages",
             " · ".join(f"{p.get('source')} ({p.get('score')}, {p.get('origine', 'fog')})" for p in sources[:4])),
            ("Cloud : passages fusionnés", f"{cloud.get('nb_passages_fog')} des Fogs + {cloud.get('nb_passages_cloud')} "
                                           f"de la base complète" if cloud else None),
            ("Cloud : temps de réponse", f"{d.get('cloud_ms')} ms" if d.get("cloud_ms") else None),
            ("Cloud", d.get("cloud") if isinstance(d.get("cloud"), str) else None),
            ("Validation Fog 3", ("acceptée" if validation.get("ok") else "refusée") if validation else
             (d.get("validation") if isinstance(d.get("validation"), str) else None)),
            ("Réponse validée", res.get("validated")),
            ("Mode allégé (Fog 2)", d.get("light_fog2")),
        ]
        self.activite.ajouter("question", query, badge=route, couleur=COULEUR_ROUTE.get(route, "gris"),
                              lignes=lignes, texte=res.get("answer", ""), duree_ms=ms, ok=res.get("validated"))

    def _answer_local(self, query: str, embedding: list, force_cloud: bool = False) -> dict:
        charge = load.etat()
        light = charge["surcharge"]
        k = config.TOP_K_LIGHT if light else config.TOP_K  # allégé : moins de passages
        t0 = time.perf_counter()
        passages = self.store.search(embedding, k)
        for p in passages:
            p["origine"] = "fog"
        score = score_confiance(passages)
        details = {"light_fog2": light, "cpu_fog2": charge["cpu"], "ram_fog2": charge["ram"],
                   "nb_passages_locaux": len(passages),
                   "recherche_ms": round((time.perf_counter() - t0) * 1000, 1)}

        if force_cloud:
            return self._chemin_cloud(query, embedding, passages, score, "requete_longue", details)
        if score < config.SEUIL_VERIFIE:
            return self._chemin_cloud(query, embedding, passages, score, "score_faible", details)

        verify = score < config.SEUIL_LOCAL
        try:
            g = client.post(f"{config.FOG3_URL}/generate",
                            {"query": query, "passages": passages, "verify": verify, "light": False},
                            timeout=config.TIMEOUT_FOG3)
        except client.ErreurService as e:
            log.warning("Fog 3 injoignable : %s", e)
            details["fog3"] = "injoignable"
            return self._chemin_cloud(query, embedding, passages, score, "fog3_injoignable", details)

        details["fog3"] = g.get("details", {})
        if g.get("ok"):
            return {"answer": g["answer"], "route": "local_verifie" if verify else "local",
                    "score": score, "validated": True, "sources": passages, "details": details}
        return self._chemin_cloud(query, embedding, passages, score, "verification_echouee", details)

    # ================================================================== Cloud assisté
    def _chemin_cloud(self, query, embedding, passages, score, raison, details) -> dict:
        details["raison_cloud"] = raison
        t0 = time.perf_counter()
        try:
            c = client.post(f"{config.CLOUD_URL}/answer",
                            {"query": query, "embedding": embedding, "local_passages": passages},
                            timeout=config.TIMEOUT_CLOUD)
        except client.ErreurService as e:
            log.warning("Cloud sans réponse (%s) -> réponse dégradée", e)
            details["cloud"] = f"sans réponse : {e}"
            return self._degrade(query, passages, score, details)
        details["cloud_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        details["cloud"] = c.get("details", {})
        reponse = c.get("answer", "")
        sources = c.get("sources") or passages

        # Validation locale de la réponse du Cloud par Fog 3 (le Cloud n'est jamais seul).
        try:
            v = client.post(f"{config.FOG3_URL}/validate",
                            {"query": query, "passages": sources, "answer": reponse, "light": False},
                            timeout=config.TIMEOUT_FOG3)
        except client.ErreurService as e:
            log.warning("Validation impossible, Fog 3 injoignable : %s", e)
            details["validation"] = "impossible (Fog 3 injoignable)"
            return {"answer": reponse, "route": "cloud", "score": score, "validated": False,
                    "sources": sources, "details": details}
        details["validation"] = v.get("details", {})
        return {"answer": v.get("answer") or reponse, "route": "cloud", "score": score,
                "validated": bool(v.get("ok")), "sources": sources, "details": details}

    def _degrade(self, query, passages, score, details) -> dict:
        try:
            g = client.post(f"{config.FOG3_URL}/generate",
                            {"query": query, "passages": passages, "verify": False, "degraded": True},
                            timeout=config.TIMEOUT_FOG3)
            reponse = g["answer"]
        except client.ErreurService:
            # Ni Cloud ni Fog 3 : réponse extractive construite par Fog 2 lui-même.
            extrait = reponse_extractive(query, passages)
            reponse = PREFIXE_DEGRADE + (extrait or "Aucune information locale pertinente n'a été trouvée.")
            details["fog3"] = "injoignable"
        return {"answer": reponse, "route": "degrade", "score": score, "validated": False,
                "sources": passages, "details": details}

    # ================================================================== synchronisation
    def synchroniser(self) -> dict:
        """Récupère auprès du Cloud les passages diffusés aux Fogs modifiés depuis la dernière synchro."""
        if not self._lock_sync.acquire(blocking=False):
            return {"ok": False, "message": "synchronisation déjà en cours"}
        try:
            depuis = self.derniere_sync
            plus_recent, decalage, total = depuis, 0, 0
            while True:
                r = client.get(f"{config.CLOUD_URL}/export",
                               {"since": depuis, "limit": config.SYNC_LOT, "offset": decalage}, timeout=60)
                ids = r.get("ids", [])
                if not ids:
                    break
                metas = r.get("metadatas") or [{} for _ in ids]
                for m in metas:
                    m["origine"] = "cloud_sync"
                self.store.upsert(ids, r["documents"], r["embeddings"], metas)
                total += len(ids)
                plus_recent = max([plus_recent] + [float(m.get("updated_at", 0)) for m in metas])
                if len(ids) < config.SYNC_LOT:
                    break
                decalage += len(ids)
            self.derniere_sync = plus_recent
            self.heure_sync = time.time()
            self._ecrire_sync()
            self.activite.ajouter("synchro", "Synchronisation avec la base complète du Cloud",
                                  badge=f"+{total} passages", couleur="bleu",
                                  lignes=[("Passages importés", total), ("Base locale après synchro", self.store.count())])
            log.info("Synchro terminée : %d passages importés (base locale : %d)", total, self.store.count())
            return {"ok": True, "importes": total, "base_locale": self.store.count(),
                    "derniere_maj": plus_recent}
        finally:
            self._lock_sync.release()

    def boucle_sync(self, arret: threading.Event):
        arret.wait(5)  # laisse le temps aux autres services de démarrer
        while not arret.is_set():
            try:
                self.synchroniser()
            except client.ErreurService as e:
                log.warning("Synchro impossible (Cloud injoignable) : %s", e)
                self.activite.ajouter("synchro", "Synchronisation impossible", badge="Cloud injoignable",
                                      couleur="rouge", lignes=[("Erreur", str(e)[:200])])
            except Exception as e:  # la synchro ne doit jamais faire tomber Fog 2
                log.exception("Erreur de synchro : %s", e)
            arret.wait(config.SYNC_INTERVALLE_MIN * 60)

    def _lire_sync(self, cle: str = "derniere_maj") -> float:
        try:
            return float(json.loads(self._f_sync.read_text())[cle])
        except (OSError, ValueError, KeyError):
            return 0.0

    def _ecrire_sync(self):
        self._f_sync.write_text(json.dumps({"derniere_maj": self.derniere_sync, "le": time.time()}))
