"""Vérifie, depuis n'importe quel PC, que les 4 nœuds répondent (à lancer en premier en cas de doute).

    python scripts/verifier_reseau.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import requests  # noqa: E402

from common import config  # noqa: E402

NOEUDS = [("Fog 1 (Yessine)", config.FOG1_URL), ("Fog 2 (Anis)", config.FOG2_URL),
          ("Fog 3 (Maryem)", config.FOG3_URL), ("Cloud", config.CLOUD_URL)]

tout_ok = True
for nom, url in NOEUDS:
    try:
        r = requests.get(f"{url}/health", timeout=4)
        d = r.json()
        extra = {k: d[k] for k in ("base_locale", "base_complete", "llm_disponible", "cle_llm", "cpu", "ram")
                 if k in d}
        print(f"[OK]    {nom:16} {url:32} {extra}")
    except Exception as e:
        tout_ok = False
        print(f"[ÉCHEC] {nom:16} {url:32} {e.__class__.__name__}")
print()
print("Tous les nœuds répondent." if tout_ok else
      "Au moins un nœud ne répond pas : service lancé ? Tailscale connecté ? pare-feu ? adresse dans .env ?")
