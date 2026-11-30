"""Fog 1 (Yessine) ? API d'entr?e. Lancer avec : python run.py fog1"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse

from common import client, config, load
from common.api import configurer_logs, verifier_token
from common.schemas import AskIn, EmbedIn

from .page import PAGE_HTML
from .service import Fog1

log = configurer_logs("fog1")
etat = {}


@asynccontextmanager
async def lifespan(app):
    log.info("Chargement du mod?le d'embedding (%s)?", config.EMBED_MODEL)
    etat["fog1"] = Fog1()
    log.info("Fog 1 pr?t. Fog 2 = %s | cache = %d entr?es", config.FOG2_URL, etat["fog1"].cache.taille())
    yield


app = FastAPI(title="Fog 1 ? Entr?e, cache et supervision", lifespan=lifespan)


LIENS = " ".join(f'<a href="{url}/" target="_blank">{nom}</a>' for nom, url in
                 (("Fog 2", config.FOG2_URL), ("Fog 3", config.FOG3_URL), ("Cloud", config.CLOUD_URL)))


@app.get("/", response_class=HTMLResponse)
def accueil():
    return PAGE_HTML.replace("__LIENS__", LIENS)


@app.post("/ask")
def ask(req: AskIn):
    """Point d'entr?e unique des utilisateurs : {query} -> {answer, route, validated, ...}"""
    return etat["fog1"].ask(req.query)


@app.post("/embed", dependencies=[Depends(verifier_token)])
def embed(req: EmbedIn):
    """Utilis? par le script d'ingestion pour indexer la base avec le m?me mod?le."""
    return {"embeddings": etat["fog1"].embed(req.texts), "modele": config.EMBED_MODEL}


@app.get("/stats")
def stats():
    s = etat["fog1"].journal.stats()
    s["taille_cache"] = etat["fog1"].cache.taille()
    return s


@app.get("/journal")
def journal(n: int = 50):
    return etat["fog1"].journal.lire(dernieres=n)


@app.get("/status")
def status():
    """Supervision : ?tat de Fog 1 + ?tat agr?g? renvoy? par Fog 2 (Fog 2, Fog 3, Cloud)."""
    s = {"fog1": {"ok": True, **load.etat(), "cache": etat["fog1"].cache.taille()}}
    try:
        s.update(client.get(f"{config.FOG2_URL}/status", timeout=8))
    except client.ErreurService as e:
        s["fog2"] = {"ok": False, "erreur": str(e)}
    return s


@app.post("/cache/vider", dependencies=[Depends(verifier_token)])
def vider_cache():
    etat["fog1"].cache.vider()
    return {"ok": True}


@app.get("/health")
def health():
    return {"service": "fog1", "ok": True, **load.etat()}
