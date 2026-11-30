"""Aides FastAPI communes : vérification du jeton et journalisation."""
import logging
from typing import Optional

from fastapi import Header, HTTPException

from . import config


def verifier_token(x_api_key: Optional[str] = Header(default=None)):
    if config.API_TOKEN and x_api_key != config.API_TOKEN:
        raise HTTPException(status_code=401, detail="Jeton API invalide ou absent (en-tête X-API-Key).")


def configurer_logs(nom: str) -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format=f"%(asctime)s [{nom}] %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    return logging.getLogger(nom)
