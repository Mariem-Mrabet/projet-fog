"""Cloud – API /answer + base complète. Lancer avec : python run.py cloud (ou Docker)."""
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse

from common import config, load
from common.api import configurer_logs, verifier_token
from common.page_noeud import page_noeud
from common.schemas import CloudAnswerIn, UpsertIn

from .service import Cloud

log = configurer_logs("cloud")
etat = {}


@asynccontextmanager
async def lifespan(app):
    etat["cloud"] = Cloud()
    log.info("Cloud prêt : base complète = %d passages (%s) | LLM %s @ %s | clé API %s",
             etat["cloud"].store.count(), etat["cloud"].store.backend, config.CLOUD_LLM_MODEL,
             config.CLOUD_LLM_BASE, "présente" if config.CLOUD_LLM_KEY else "ABSENTE")
    yield


app = FastAPI(title="Cloud – LLM complet et base complète", lifespan=lifespan)

PAGE = page_noeud("Cloud · PC 4", "Base complète (ChromaDB) et LLM complet (Groq) pour les questions difficiles",
                  "#4c3d99", [("cpu", "CPU"), ("ram", "RAM"), ("base_complete", "Passages en base complète"),
                              ("diffuses", "Diffusés aux Fogs"), ("llm", "LLM complet"), ("cle_llm", "Clé Groq")])


@app.get("/", response_class=HTMLResponse)
def tableau_de_bord():
    return PAGE


@app.get("/activite")
def activite(apres: int = 0):
    return etat["cloud"].activite.depuis(apres)


@app.post("/answer", dependencies=[Depends(verifier_token)])
def answer(req: CloudAnswerIn):
    return etat["cloud"].answer(req.query, req.embedding, [p.model_dump() for p in req.local_passages])


@app.post("/upsert", dependencies=[Depends(verifier_token)])
def upsert(req: UpsertIn):
    c = etat["cloud"]
    n = c.store.upsert(req.ids, req.documents, req.embeddings, req.metadatas)
    metas = req.metadatas or []
    diffuses = sum(1 for m in metas if int(m.get("diffuser", 0) or 0) == 1)
    c.activite.ajouter("ingestion", f"{n} passages reçus pour la base complète", badge="ingestion", couleur="bleu",
                       lignes=[("Documents", sorted({str(m.get("source", "?")) for m in metas})),
                               ("Dont diffusés aux Fogs", diffuses), ("Base complète", c.store.count())])
    return {"ok": True, "ajoutes": n, "total": c.store.count()}


@app.get("/export", dependencies=[Depends(verifier_token)])
def export(since: float = 0.0, limit: int = 500, offset: int = 0):
    """Synchro : passages marqués diffuser=1, modifiés après `since`."""
    r = etat["cloud"].store.export(depuis=since, limite=min(limit, 2000), decalage=offset)
    if offset == 0:  # une ligne par synchronisation, pas par page
        etat["cloud"].activite.ajouter("synchro", "Fog 2 demande les nouveaux passages diffusés",
                                       badge=f"{len(r['ids'])} envoyés", couleur="bleu",
                                       lignes=[("Modifiés depuis", time.strftime("%d/%m %H:%M:%S",
                                                                                 time.localtime(since)) if since else
                                                "le début (première synchro)")])
    return r


@app.get("/health")
def health():
    c = etat["cloud"]
    return {"service": "cloud", "ok": True, **load.etat(), "base_complete": c.store.count(),
            "diffuses": c.store.compter_diffuses(),
            "llm": config.CLOUD_LLM_MODEL, "cle_llm": bool(config.CLOUD_LLM_KEY)}
