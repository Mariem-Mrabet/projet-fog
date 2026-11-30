"""Aide au réglage des seuils : affiche le score de confiance de Fog 2 pour une liste de questions,
sans générer de réponse. Mettre des questions dont on connaît la bonne réponse dans la base
(et d'autres hors base), puis ajuster SEUIL_LOCAL / SEUIL_VERIFIE dans .env.

    python scripts/calibrer.py "question 1" "question 2" ...
    python scripts/calibrer.py --fichier mes_questions.txt   (une question par ligne)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import client, config  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("questions", nargs="*")
ap.add_argument("--fichier")
a = ap.parse_args()
qs = list(a.questions)
if a.fichier:
    qs += [l.strip() for l in Path(a.fichier).read_text(encoding="utf-8").splitlines() if l.strip()]
if not qs:
    sys.exit("Donne au moins une question.")

embs = client.post(f"{config.FOG1_URL}/embed", {"texts": qs}, timeout=120)["embeddings"]
print(f"Seuils actuels : local >= {config.SEUIL_LOCAL}, vérifié >= {config.SEUIL_VERIFIE}\n")
for q, e in zip(qs, embs):
    r = client.post(f"{config.FOG2_URL}/search", {"embedding": e, "k": 3}, timeout=30)
    s = r["score"]
    chemin = "local" if s >= config.SEUIL_LOCAL else "local_verifie" if s >= config.SEUIL_VERIFIE else "cloud"
    top = r["passages"][0]["source"] if r["passages"] else "-"
    print(f"{s:.3f}  {chemin:14} meilleur passage : {top:28} | {q[:70]}")
