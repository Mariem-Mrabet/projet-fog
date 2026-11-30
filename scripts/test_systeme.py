"""Test de bout en bout depuis n'importe quel PC : pose des questions à Fog 1 et affiche les routes.

    python scripts/test_systeme.py                 # scénario de démonstration
    python scripts/test_systeme.py --bench 40 --concurrence 4   # mini test de charge
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import requests  # noqa: E402

from common import config  # noqa: E402

QUESTIONS = [
    # base locale de Fog 2 -> attendu : local / local_verifie
    "Qu'est-ce que le fog computing ?",
    "Quels sont les horaires d'accès à la salle de TP réseau ?",
    "Quel est le rôle de Fog 3 dans le projet ?",
    # même question reformulée -> attendu : cache (après la 1re)
    "Qu'est-ce que le fog computing ?",
    # base complète du Cloud -> attendu : cloud
    "Quelle est la différence entre IaaS, PaaS et SaaS ?",
    "Comment fonctionne la recherche par similarité dans une base vectorielle ?",
    # hors de toute base -> attendu : cloud non validé, ou dégradé si le Cloud est coupé
    "Quelle est la capitale de l'Australie ?",
]


def poser(q):
    t0 = time.perf_counter()
    r = requests.post(f"{config.FOG1_URL}/ask", json={"query": q}, timeout=400)
    d = r.json()
    d["_client_ms"] = round((time.perf_counter() - t0) * 1000)
    return d


def scenario():
    longue = "Explique en détail l'architecture du système. " * 40  # > 300 mots -> Cloud assisté
    for q in QUESTIONS + [longue]:
        d = poser(q)
        print(f"\n> {q[:90]}{'…' if len(q) > 90 else ''}")
        print(f"  route={d.get('route')}  validée={d.get('validated')}  score={d.get('score')}  "
              f"{d.get('latence_ms')} ms  raison_cloud={d.get('details', {}).get('raison_cloud')}")
        print("  " + (d.get("answer") or "").replace("\n", " ")[:300])


def bench(n, c):
    qs = [QUESTIONS[i % len(QUESTIONS)] for i in range(n)]
    t0 = time.perf_counter()
    with ThreadPoolExecutor(c) as ex:
        res = list(ex.map(poser, qs))
    duree = time.perf_counter() - t0
    routes = {}
    for d in res:
        routes[d.get("route")] = routes.get(d.get("route"), 0) + 1
    lat = sorted(d["_client_ms"] for d in res)
    print(f"{n} requêtes, concurrence {c}, {duree:.1f} s ({n / duree:.2f} req/s)")
    print(f"routes : {routes}")
    print(f"latence médiane {lat[len(lat) // 2]} ms, p95 {lat[int(0.95 * (len(lat) - 1))]} ms")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", type=int, default=0)
    ap.add_argument("--concurrence", type=int, default=4)
    a = ap.parse_args()
    if a.bench:
        bench(a.bench, a.concurrence)
    else:
        scenario()
    print("\nIndicateurs (Fog 1 /stats) :")
    print(json.dumps(requests.get(f"{config.FOG1_URL}/stats", timeout=10).json(), indent=2, ensure_ascii=False))
