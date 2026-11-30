"""Journal des routes (JSONL) et indicateurs de Fog 1."""
import json
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

ROUTES_FOG = ("cache", "local", "local_verifie")  # résolues sans réponse du Cloud


class Journal:
    def __init__(self, chemin):
        self.chemin = Path(chemin)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def ecrire(self, entree: dict):
        entree = {"ts": round(time.time(), 3), **entree}
        with self._lock, open(self.chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(entree, ensure_ascii=False) + "\n")

    def lire(self, dernieres: int = None) -> list:
        if not self.chemin.exists():
            return []
        with self._lock:
            lignes = self.chemin.read_text(encoding="utf-8").splitlines()
        if dernieres:
            lignes = lignes[-dernieres:]
        sortie = []
        for l in lignes:
            try:
                sortie.append(json.loads(l))
            except ValueError:
                continue
        return sortie

    def stats(self) -> dict:
        entrees = self.lire()
        total = len(entrees)
        if not total:
            return {"total": 0, "message": "Aucune requête journalisée pour l'instant."}
        par_route = Counter(e.get("route", "?") for e in entrees)
        lat = defaultdict(list)
        for e in entrees:
            lat[e.get("route", "?")].append(float(e.get("latence_ms", 0)))
        toutes = sorted(x for v in lat.values() for x in v)

        def pct(n):
            return round(100.0 * n / total, 1)

        return {
            "total": total,
            "par_route": dict(par_route),
            "taux_resolution_fog_pct": pct(sum(par_route.get(r, 0) for r in ROUTES_FOG)),
            "taux_cache_pct": pct(par_route.get("cache", 0)),
            "taux_cloud_pct": pct(par_route.get("cloud", 0)),
            "taux_degrade_pct": pct(par_route.get("degrade", 0)),
            "taux_erreur_pct": pct(par_route.get("erreur", 0)),
            "taux_valide_pct": pct(sum(1 for e in entrees if e.get("validated"))),
            "latence_moyenne_ms": round(sum(toutes) / total, 1),
            "latence_p95_ms": round(toutes[min(total - 1, int(0.95 * total))], 1),
            "latence_moyenne_par_route_ms": {r: round(sum(v) / len(v), 1) for r, v in lat.items()},
        }
