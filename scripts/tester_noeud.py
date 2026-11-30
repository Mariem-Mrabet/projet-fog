"""Teste UN nœud seul, avec une requête d'exemple (utile avant que les autres soient prêts).

    python scripts/tester_noeud.py fog3     # Maryem : /generate puis /validate
    python scripts/tester_noeud.py cloud    # /answer du Cloud
    python scripts/tester_noeud.py fog2     # Anis : recherche locale (/search)
    python scripts/tester_noeud.py fog1     # Yessine : question complète (/ask)
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import client, config  # noqa: E402

QUESTION = "Qu'est-ce que le fog computing et pourquoi réduit-il la latence ?"
PASSAGES = [{
    "id": "demo", "source": "fog_computing.md", "score": 0.8, "origine": "fog",
    "texte": "Le fog computing place des ressources de calcul entre les objets connectés et le cloud. "
             "Son objectif principal est de réduire la latence : une requête traitée sur un nœud fog "
             "n'a pas besoin de traverser Internet jusqu'à un centre de données distant.",
}]


def embedding(texte):
    """Embedding via Fog 1 si joignable, sinon vecteur aléatoire (test de plomberie seulement)."""
    try:
        return client.post(f"{config.FOG1_URL}/embed", {"texts": [texte]}, timeout=60)["embeddings"][0]
    except client.ErreurService:
        print("(Fog 1 injoignable : vecteur aléatoire utilisé, les scores ne veulent rien dire)")
        v = [random.gauss(0, 1) for _ in range(384)]
        n = sum(x * x for x in v) ** 0.5
        return [x / n for x in v]


def montrer(titre, d):
    print(f"\n=== {titre} ===")
    print(json.dumps(d, indent=2, ensure_ascii=False)[:2500])


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("fog1", "fog2", "fog3", "cloud"):
        sys.exit(__doc__)
    n = sys.argv[1]
    try:
        if n == "fog3":
            g = client.post(f"{config.FOG3_URL}/generate",
                            {"query": QUESTION, "passages": PASSAGES, "verify": True}, timeout=180)
            montrer("Fog 3 /generate (verify=True)", g)
            v = client.post(f"{config.FOG3_URL}/validate",
                            {"query": QUESTION, "passages": PASSAGES,
                             "answer": "La tour Eiffel mesure 330 mètres."}, timeout=180)
            montrer("Fog 3 /validate d'une réponse inventée (doit donner ok=false)", v)
        elif n == "cloud":
            c = client.post(f"{config.CLOUD_URL}/answer",
                            {"query": QUESTION, "embedding": embedding(QUESTION), "local_passages": PASSAGES},
                            timeout=30)
            montrer("Cloud /answer", c)
        elif n == "fog2":
            s = client.post(f"{config.FOG2_URL}/search", {"embedding": embedding(QUESTION), "k": 3}, timeout=30)
            montrer("Fog 2 /search", s)
        else:
            r = client.post(f"{config.FOG1_URL}/ask", {"query": QUESTION}, timeout=400)
            montrer("Fog 1 /ask", r)
    except client.ErreurService as e:
        sys.exit(f"\nÉCHEC : {e}\nLe service est-il lancé ? L'adresse dans .env est-elle correcte ?")


if __name__ == "__main__":
    main()
