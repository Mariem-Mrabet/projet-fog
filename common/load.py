"""Mesure de la charge locale (CPU / RAM) pour le mode allégé.

Règle du projet : un Fog qui dépasse SEUIL_CHARGE % de CPU ou de RAM ne se fait
pas contourner, il exécute une version réduite de sa tâche.
FORCE_LIGHT=1 dans l'environnement force le mode allégé (démonstration).
"""
import os

import psutil

from . import config

psutil.cpu_percent(interval=None)  # amorce la mesure (le 1er appel renvoie toujours 0)


def etat() -> dict:
    cpu = psutil.cpu_percent(interval=None)
    ram = psutil.virtual_memory().percent
    force = os.getenv("FORCE_LIGHT", "0").strip().lower() in ("1", "true", "oui", "yes", "on")
    surcharge = force or cpu > config.SEUIL_CHARGE or ram > config.SEUIL_CHARGE
    return {"cpu": cpu, "ram": ram, "surcharge": surcharge, "force": force}


def surcharge() -> bool:
    return etat()["surcharge"]
