"""Journal d'activité en mémoire, affiché par le tableau de bord de chaque nœud (page /).

Chaque service garde les derniers événements (questions reçues, décisions, contrôles,
synchros…) et les sert sur GET /activite ; la page web les affiche en direct.
"""
import itertools
import threading
import time
from collections import Counter, deque

COULEURS = ("vert", "violet", "orange", "rouge", "bleu", "gris")
DETAILLES = ("question", "génération", "validation")  # compteurs détaillés par badge (route, résultat…)


def _fmt(v):
    if isinstance(v, bool):
        return "oui" if v else "non"
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:.0f}"
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    return str(v)


class Activite:
    def __init__(self, taille: int = 300):
        self._ev = deque(maxlen=taille)
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self.compteurs = Counter()
        self.debut = time.time()

    def ajouter(self, type_: str, titre: str, badge: str = "", couleur: str = "gris", lignes=None,
                texte: str = "", duree_ms: float = None, ok=None) -> dict:
        ev = {
            "id": next(self._ids),
            "ts": round(time.time(), 3),
            "type": type_,
            "titre": (titre or "")[:300],
            "badge": badge,
            "couleur": couleur if couleur in COULEURS else "gris",
            "lignes": [[str(k), _fmt(v)] for k, v in (lignes or []) if v is not None and v != ""],
            "texte": (texte or "")[:3000],
            "duree_ms": round(duree_ms, 1) if duree_ms is not None else None,
            "ok": ok,
        }
        with self._lock:
            self._ev.append(ev)
            self.compteurs[type_] += 1
            if badge and type_ in DETAILLES:
                self.compteurs[f"{type_} · {badge}"] += 1
        return ev

    def depuis(self, apres: int = 0) -> dict:
        with self._lock:
            evs = [e for e in self._ev if e["id"] > apres]
            return {"evenements": evs, "compteurs": dict(self.compteurs), "depuis": self.debut}
