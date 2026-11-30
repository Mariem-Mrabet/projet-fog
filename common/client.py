"""Client HTTP utilisé entre les services (ajoute le jeton X-API-Key)."""
import threading

import requests

from . import config

_local = threading.local()


class ErreurService(Exception):
    """Le service distant est injoignable, trop lent ou a renvoyé une erreur."""


def _session() -> requests.Session:
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
    return _local.session


def _entetes() -> dict:
    return {"X-API-Key": config.API_TOKEN} if config.API_TOKEN else {}


def _verifier(url: str, r: requests.Response) -> dict:
    if r.status_code >= 400:
        raise ErreurService(f"{url} a répondu {r.status_code} : {r.text[:200]}")
    try:
        return r.json()
    except ValueError as e:
        raise ErreurService(f"{url} a renvoyé une réponse non JSON") from e


def post(url: str, payload: dict, timeout: float) -> dict:
    try:
        r = _session().post(url, json=payload, headers=_entetes(), timeout=timeout)
    except requests.RequestException as e:
        raise ErreurService(f"{url} injoignable ou trop lent : {e.__class__.__name__}") from e
    return _verifier(url, r)


def get(url: str, params: dict = None, timeout: float = 10) -> dict:
    try:
        r = _session().get(url, params=params or {}, headers=_entetes(), timeout=timeout)
    except requests.RequestException as e:
        raise ErreurService(f"{url} injoignable ou trop lent : {e.__class__.__name__}") from e
    return _verifier(url, r)
