"""Fog 3 (Maryem) – LLM local : génère ou valide. Lancer avec : python run.py fog3"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse

from common import config, load
from common.api import configurer_logs, verifier_token
from common.page_noeud import page_noeud
from common.schemas import GenerateIn, ValidateIn

from .service import Fog3

log = configurer_logs("fog3")
etat = {}


@asynccontextmanager
async def lifespan(app):
    etat["fog3"] = Fog3()
    if etat["fog3"].llm.disponible():
        log.info("Fog 3 prêt : Ollama %s, modèle %s", config.OLLAMA_URL, config.OLLAMA_MODEL)
    else:
        log.warning("Ollama ou le modèle %s est introuvable sur %s : réponses extractives en attendant "
                    "(lancer : ollama pull %s)", config.OLLAMA_MODEL, config.OLLAMA_URL, config.OLLAMA_MODEL)
    yield


app = FastAPI(title="Fog 3 – LLM local (génération et validation)", lifespan=lifespan)

PAGE = page_noeud("Fog 3 · Maryem", "LLM local : génère la réponse locale ou valide la réponse du Cloud",
                  "#0b6b4f", [("cpu", "CPU"), ("ram", "RAM"), ("modele", "Modèle local"),
                              ("llm_disponible", "LLM disponible"), ("seuil_ancrage", "Seuil d'ancrage"),
                              ("surcharge", "Mode allégé")])


@app.get("/", response_class=HTMLResponse)
def tableau_de_bord():
    return PAGE


@app.get("/activite")
def activite(apres: int = 0):
    return etat["fog3"].activite.depuis(apres)


def _dicts(passages):
    return [p.model_dump() for p in passages]


@app.post("/generate", dependencies=[Depends(verifier_token)])
def generate(req: GenerateIn):
    return etat["fog3"].generate(req.query, _dicts(req.passages), req.verify, req.light, req.degraded)


@app.post("/validate", dependencies=[Depends(verifier_token)])
def validate(req: ValidateIn):
    return etat["fog3"].validate(req.query, _dicts(req.passages), req.answer, req.light)


@app.get("/health")
def health():
    return {"service": "fog3", "ok": True, **load.etat(), "modele": config.OLLAMA_MODEL,
            "llm_disponible": etat["fog3"].llm.disponible(), "seuil_ancrage": config.SEUIL_ANCRAGE}
