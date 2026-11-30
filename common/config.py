"""Configuration commune aux 3 Fogs et au Cloud.

Toutes les valeurs sont lues depuis le fichier `.env` placé à la racine du projet
(ou depuis les variables d'environnement, qui ont priorité). Le même fichier `.env`
peut être copié tel quel sur les 3 PC : chaque service ne lit que ce qui le concerne.
"""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

try:  # python-dotenv est optionnel (dans Docker, les variables viennent de env_file)
    from dotenv import load_dotenv

    load_dotenv(RACINE / ".env", override=False)
except ImportError:  # pragma: no cover
    pass


def _str(nom: str, defaut: str) -> str:
    return os.getenv(nom, defaut).strip()


def _float(nom: str, defaut: float) -> float:
    return float(os.getenv(nom, str(defaut)))


def _int(nom: str, defaut: int) -> int:
    return int(os.getenv(nom, str(defaut)))


def _bool(nom: str, defaut: bool = False) -> bool:
    return os.getenv(nom, "1" if defaut else "0").strip().lower() in ("1", "true", "oui", "yes", "on")


# --------------------------------------------------------------------------- réseau
# Adresses des services (IP Tailscale ou nom MagicDNS). Voir .env.example.
FOG1_URL = _str("FOG1_URL", "http://localhost:8001").rstrip("/")
FOG2_URL = _str("FOG2_URL", "http://localhost:8002").rstrip("/")
FOG3_URL = _str("FOG3_URL", "http://localhost:8003").rstrip("/")
CLOUD_URL = _str("CLOUD_URL", "http://localhost:8000").rstrip("/")

PORT_FOG1 = _int("PORT_FOG1", 8001)
PORT_FOG2 = _int("PORT_FOG2", 8002)
PORT_FOG3 = _int("PORT_FOG3", 8003)
PORT_CLOUD = _int("PORT_CLOUD", 8000)

# Jeton partagé envoyé dans l'en-tête X-API-Key entre les services (vide = désactivé).
API_TOKEN = _str("API_TOKEN", "")

# --------------------------------------------------------------------------- embeddings
# "sentence-transformers" en vrai ; "hash" uniquement pour les tests hors ligne.
EMBED_BACKEND = _str("EMBED_BACKEND", "sentence-transformers")
EMBED_MODEL = _str("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")

# --------------------------------------------------------------------------- routage
SEUIL_CACHE = _float("SEUIL_CACHE", 0.92)      # similarité min. pour servir depuis le cache
SEUIL_LOCAL = _float("SEUIL_LOCAL", 0.75)      # score min. pour le chemin "local"
SEUIL_VERIFIE = _float("SEUIL_VERIFIE", 0.55)  # score min. pour le chemin "local vérifié"
MAX_MOTS = _int("MAX_MOTS", 300)               # au-delà : requête complexe -> Cloud assisté
SEUIL_CHARGE = _float("SEUIL_CHARGE", 85.0)    # % CPU ou RAM au-delà duquel un Fog s'allège
SEUIL_ANCRAGE = _float("SEUIL_ANCRAGE", 0.45)  # part min. des mots de la réponse présents dans les passages

TOP_K = _int("TOP_K", 5)
TOP_K_LIGHT = _int("TOP_K_LIGHT", 3)
MAX_PASSAGES_CLOUD = _int("MAX_PASSAGES_CLOUD", 6)

# --------------------------------------------------------------------------- délais (secondes)
TIMEOUT_CLOUD = _float("TIMEOUT_CLOUD", 8)          # Fog 2 -> Cloud : au-delà, réponse dégradée
TIMEOUT_LLM_CLOUD = _float("TIMEOUT_LLM_CLOUD", 7)  # Cloud -> API LLM (doit rester < TIMEOUT_CLOUD)
TIMEOUT_FOG3 = _float("TIMEOUT_FOG3", 120)          # Fog 2 -> Fog 3 (LLM local sur CPU = lent)
TIMEOUT_LLM_LOCAL = _float("TIMEOUT_LLM_LOCAL", 100)
TIMEOUT_FOG2 = _float("TIMEOUT_FOG2", 300)          # Fog 1 -> Fog 2 (couvre tout le parcours)

# --------------------------------------------------------------------------- cache (Fog 1)
CACHE_MAX = _int("CACHE_MAX", 2000)
CACHE_TTL_H = _float("CACHE_TTL_H", 24)
CACHE_RECENT_LIGHT = _int("CACHE_RECENT_LIGHT", 200)  # sous charge : on ne compare qu'aux N dernières entrées

# --------------------------------------------------------------------------- synchro (Fog 2)
SYNC_ACTIVE = _bool("SYNC_ACTIVE", True)
SYNC_INTERVALLE_MIN = _float("SYNC_INTERVALLE_MIN", 15)
SYNC_LOT = _int("SYNC_LOT", 500)

# --------------------------------------------------------------------------- LLM local (Fog 3)
OLLAMA_URL = _str("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = _str("OLLAMA_MODEL", "qwen2.5:1.5b")

# --------------------------------------------------------------------------- LLM complet (Cloud)
# N'importe quelle API compatible OpenAI : Groq, OpenRouter, OpenAI, ou Ollama (/v1).
CLOUD_LLM_BASE = _str("CLOUD_LLM_BASE", "https://api.groq.com/openai/v1").rstrip("/")
CLOUD_LLM_KEY = _str("CLOUD_LLM_KEY", "")
CLOUD_LLM_MODEL = _str("CLOUD_LLM_MODEL", "llama-3.1-8b-instant")

# --------------------------------------------------------------------------- stockage
DATA_DIR = Path(_str("DATA_DIR", str(RACINE / "data" / "runtime")))
