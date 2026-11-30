"""Fog 2 (Anis) – recherche, score et pilotage. Lancer avec : python run.py fog2"""
import threading
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse

from common import client, config, load
from common.api import configurer_logs, verifier_token
from common.page_noeud import page_noeud
from common.schemas import AnswerLocalIn, SearchIn, UpsertIn

from .service import Fog2, score_confiance

log = configurer_logs("fog2")
etat = {}


@asynccontextmanager
async def lifespan(app):
    fog2 = Fog2()
    etat["fog2"] = fog2
    arret = threading.Event()
    if config.SYNC_ACTIVE:
        threading.Thread(target=fog2.boucle_sync, args=(arret,), daemon=True, name="sync").start()
    log.info("Fog 2 prêt : base locale = %d passages (%s) | Fog 3 = %s | Cloud = %s | synchro %s",
             fog2.store.count(), fog2.store.backend, config.FOG3_URL, config.CLOUD_URL,
             f"toutes les {config.SYNC_INTERVALLE_MIN:g} min" if config.SYNC_ACTIVE else "désactivée")
    yield
    arret.set()


app = FastAPI(title="Fog 2 – Recherche, score et pilotage", lifespan=lifespan)

PAGE = page_noeud("Fog 2 · Anis", "Recherche locale, score de confiance, choix du chemin, appel du Cloud, synchronisation",
                  "#0b6b4f", [("cpu", "CPU"), ("ram", "RAM"), ("base_locale", "Passages en base locale"),
                              ("backend", "Base"), ("seuils", "Seuils local / vérifié"),
                              ("derniere_sync", "Dernière synchro")])


@app.get("/", response_class=HTMLResponse)
def tableau_de_bord():
    return PAGE


@app.get("/activite")
def activite(apres: int = 0):
    return etat["fog2"].activite.depuis(apres)


@app.post("/answer_local", dependencies=[Depends(verifier_token)])
def answer_local(req: AnswerLocalIn):
    return etat["fog2"].answer_local(req.query, req.embedding, req.force_cloud)


@app.post("/search", dependencies=[Depends(verifier_token)])
def search(req: SearchIn):
    """Diagnostic / calibrage des seuils : passages et score sans générer de réponse."""
    p = etat["fog2"].store.search(req.embedding, req.k)
    return {"score": score_confiance(p), "passages": p}


@app.post("/upsert", dependencies=[Depends(verifier_token)])
def upsert(req: UpsertIn):
    n = etat["fog2"].store.upsert(req.ids, req.documents, req.embeddings, req.metadatas)
    sources = sorted({str(m.get("source", "?")) for m in (req.metadatas or [])})
    etat["fog2"].activite.ajouter("ingestion", f"{n} passages reçus pour la base locale", badge="ingestion",
                                  couleur="bleu", lignes=[("Documents", sources),
                                                          ("Base locale", etat["fog2"].store.count())])
    return {"ok": True, "ajoutes": n, "total": etat["fog2"].store.count()}


@app.post("/sync", dependencies=[Depends(verifier_token)])
def sync():
    try:
        return etat["fog2"].synchroniser()
    except client.ErreurService as e:
        return {"ok": False, "erreur": str(e)}


def _sonde(url):
    try:
        return {"ok": True, **client.get(f"{url}/health", timeout=3)}
    except client.ErreurService as e:
        return {"ok": False, "erreur": str(e)}


@app.get("/status")
def status():
    """État agrégé pour la supervision de Fog 1."""
    f = etat["fog2"]
    return {
        "fog2": {"ok": True, **load.etat(), "base_locale": f.store.count(), "backend": f.store.backend,
                 "derniere_sync": f.derniere_sync},
        "fog3": _sonde(config.FOG3_URL),
        "cloud": _sonde(config.CLOUD_URL),
    }


@app.get("/health")
def health():
    f = etat["fog2"]
    return {"service": "fog2", "ok": True, **load.etat(), "base_locale": f.store.count(), "backend": f.store.backend,
            "seuils": f"{config.SEUIL_LOCAL} / {config.SEUIL_VERIFIE}",
            "derniere_sync": time.strftime("%d/%m %H:%M:%S", time.localtime(f.heure_sync)) if f.heure_sync else "jamais"}
