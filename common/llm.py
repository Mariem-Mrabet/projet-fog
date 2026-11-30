"""Clients LLM.

- OllamaLLM : LLM local de Fog 3 (ex. qwen2.5:1.5b) via l'API Ollama.
- OpenAICompatLLM : LLM complet du Cloud via une API compatible OpenAI
  (Groq, OpenRouter, OpenAI, ou Ollama sur http://hote:11434/v1).
En cas d'échec, une exception LLMIndisponible est levée : l'appelant bascule alors
sur une réponse extractive (phrases tirées des passages) plutôt que de planter.
"""
import time

import requests

from . import config


class LLMIndisponible(Exception):
    pass


class OllamaLLM:
    def __init__(self, url: str = None, modele: str = None, timeout: float = None):
        self.url = (url or config.OLLAMA_URL).rstrip("/")
        self.modele = modele or config.OLLAMA_MODEL
        self.timeout = timeout or config.TIMEOUT_LLM_LOCAL

    def chat(self, systeme: str, utilisateur: str, max_tokens: int = 400, temperature: float = 0.2) -> str:
        try:
            r = requests.post(
                f"{self.url}/api/chat",
                json={
                    "model": self.modele,
                    "messages": [{"role": "system", "content": systeme},
                                 {"role": "user", "content": utilisateur}],
                    "stream": False,
                    "keep_alive": "30m",
                    "options": {"num_predict": max_tokens, "temperature": temperature},
                },
                timeout=self.timeout,
            )
            r.raise_for_status()
            texte = r.json()["message"]["content"].strip()
        except Exception as e:
            raise LLMIndisponible(f"Ollama ({self.url}, {self.modele}) : {e}") from e
        if not texte:
            raise LLMIndisponible("Ollama a renvoyé une réponse vide")
        return texte

    def disponible(self) -> bool:
        """Ollama répond et le modèle est installé (résultat gardé 10 s : la page /health est appelée souvent)."""
        maintenant = time.time()
        if maintenant - getattr(self, "_dispo_ts", 0) < 10:
            return self._dispo
        try:
            r = requests.get(f"{self.url}/api/tags", timeout=2)
            noms = [m.get("name", "") for m in r.json().get("models", [])]
            ok = any(n == self.modele or n.startswith(self.modele + ":") or n.split(":")[0] == self.modele
                     for n in noms)
        except Exception:
            ok = False
        self._dispo, self._dispo_ts = ok, maintenant
        return ok


class OpenAICompatLLM:
    def __init__(self, base: str = None, cle: str = None, modele: str = None, timeout: float = None):
        self.base = (base or config.CLOUD_LLM_BASE).rstrip("/")
        self.cle = config.CLOUD_LLM_KEY if cle is None else cle
        self.modele = modele or config.CLOUD_LLM_MODEL
        self.timeout = timeout or config.TIMEOUT_LLM_CLOUD

    def requete(self, systeme: str, utilisateur: str, max_tokens: int, temperature: float) -> dict:
        corps = {
            "model": self.modele,
            "messages": [{"role": "system", "content": systeme},
                         {"role": "user", "content": utilisateur}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if "gpt-oss" in self.modele.lower():
            # Modèle à raisonnement : la réflexion consomme aussi des tokens -> plus de marge,
            # effort réduit pour rester rapide, et réflexion non renvoyée (seule la réponse nous intéresse).
            corps["max_tokens"] = max(max_tokens, 2000)
            if config.CLOUD_LLM_REASONING:
                corps["reasoning_effort"] = config.CLOUD_LLM_REASONING
            corps["include_reasoning"] = False
        return corps

    def chat(self, systeme: str, utilisateur: str, max_tokens: int = 600, temperature: float = 0.2) -> str:
        entetes = {"Content-Type": "application/json"}
        if self.cle:
            entetes["Authorization"] = f"Bearer {self.cle}"
        try:
            r = requests.post(
                f"{self.base}/chat/completions",
                headers=entetes,
                json=self.requete(systeme, utilisateur, max_tokens, temperature),
                timeout=self.timeout,
            )
            if r.status_code >= 400:
                raise LLMIndisponible(f"HTTP {r.status_code} : {r.text[:300]}")
            texte = (r.json()["choices"][0]["message"].get("content") or "").strip()
        except LLMIndisponible as e:
            raise LLMIndisponible(f"LLM Cloud ({self.base}, {self.modele}) : {e}") from e
        except Exception as e:
            raise LLMIndisponible(f"LLM Cloud ({self.base}, {self.modele}) : {e}") from e
        if not texte:
            raise LLMIndisponible("LLM Cloud : réponse vide")
        return texte
