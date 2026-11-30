"""Ingestion de documents dans la base de Fog 2 (locale) ou du Cloud (complète).

Les embeddings sont calculés ICI (sur un PC Fog), avec le même modèle que Fog 1,
puis envoyés déjà calculés : le Cloud n'a jamais besoin de charger le modèle.

Exemples (depuis la racine du projet, .env rempli) :
  # données propres aux Fogs -> base locale de Fog 2
  python scripts/ingest.py --dossier data/docs_local --cible fog2
  # base complète -> Cloud (non diffusée aux Fogs)
  python scripts/ingest.py --dossier data/docs_cloud --cible cloud
  # documents du Cloud recopiés aussi chez Fog 2 lors de la synchro (toutes les 15 min)
  python scripts/ingest.py --dossier data/docs_partages --cible cloud --diffuser

Sans sentence-transformers installé sur ce PC : ajouter --via-fog1 (Fog 1 calcule les embeddings).
Formats lus : .txt, .md, .pdf (pypdf).
"""
import argparse
import hashlib
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import client, config  # noqa: E402


def lire(fichier: Path) -> str:
    if fichier.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return "\n\n".join((page.extract_text() or "") for page in PdfReader(str(fichier)).pages)
    return fichier.read_text(encoding="utf-8", errors="ignore")


def decouper(texte: str, taille: int, chevauchement: int) -> list:
    """Découpe par paragraphes, regroupés jusqu'à `taille` caractères."""
    paragraphes = []
    for p in (p.strip() for p in texte.replace("\r", "").split("\n\n")):
        if len(p) > taille:  # paragraphe trop long : on le coupe d'abord en phrases
            paragraphes.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+", p) if s.strip())
        elif p:
            paragraphes.append(p)
    morceaux, courant = [], ""
    for p in paragraphes:
        if len(p) > taille:  # paragraphe trop long : découpe en fenêtres glissantes
            if courant:
                morceaux.append(courant)
                courant = ""
            pas = max(1, taille - chevauchement)
            morceaux.extend(p[i:i + taille] for i in range(0, len(p), pas))
        elif len(courant) + len(p) + 2 <= taille:
            courant = f"{courant}\n\n{p}" if courant else p
        else:
            morceaux.append(courant)
            courant = p
    if courant:
        morceaux.append(courant)
    return [m for m in morceaux if len(m) >= 40]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dossier", required=True)
    ap.add_argument("--cible", choices=["fog2", "cloud"], required=True)
    ap.add_argument("--diffuser", action="store_true", help="(cloud) recopié chez Fog 2 lors de la synchro")
    ap.add_argument("--via-fog1", action="store_true", help="faire calculer les embeddings par Fog 1")
    ap.add_argument("--taille", type=int, default=500,
                    help="caractères par passage (le modèle MiniLM tronque vers 128 tokens ≈ 500 car.)")
    ap.add_argument("--chevauchement", type=int, default=80)
    ap.add_argument("--lot", type=int, default=32)
    a = ap.parse_args()

    dossier = Path(a.dossier)
    fichiers = sorted(f for f in dossier.rglob("*") if f.suffix.lower() in (".txt", ".md", ".pdf"))
    if not fichiers:
        sys.exit(f"Aucun fichier .txt/.md/.pdf dans {dossier}")

    ids, docs, metas = [], [], []
    maintenant = time.time()
    for f in fichiers:
        rel = f.relative_to(dossier).as_posix()
        for i, m in enumerate(decouper(lire(f), a.taille, a.chevauchement)):
            ids.append(hashlib.sha1(f"{dossier.name}/{rel}#{i}".encode()).hexdigest()[:20])
            docs.append(m)
            metas.append({"source": rel, "chunk": i, "updated_at": maintenant,
                          "diffuser": 1 if a.diffuser else 0, "origine": a.cible})
        print(f"  {rel}")
    print(f"{len(docs)} passages à indexer depuis {len(fichiers)} fichiers.")

    if a.via_fog1:
        def encoder(textes):
            return client.post(f"{config.FOG1_URL}/embed", {"texts": textes}, timeout=300)["embeddings"]
    else:
        from common.embedder import Embedder

        print(f"Chargement du modèle {config.EMBED_MODEL}…")
        emb = Embedder()
        encoder = emb.encode

    url = (config.FOG2_URL if a.cible == "fog2" else config.CLOUD_URL) + "/upsert"
    total = 0
    for d in range(0, len(docs), a.lot):
        vecs = encoder(docs[d:d + a.lot])
        r = client.post(url, {"ids": ids[d:d + a.lot], "documents": docs[d:d + a.lot],
                              "embeddings": vecs, "metadatas": metas[d:d + a.lot]}, timeout=300)
        total = r.get("total", total)
        print(f"  lot {d // a.lot + 1} envoyé ({min(d + a.lot, len(docs))}/{len(docs)})")
    print(f"Terminé. Base {a.cible} : {total} passages.")
    if a.cible == "cloud" and a.diffuser:
        print("Astuce : forcer la synchro tout de suite -> python scripts/sync_maintenant.py")


if __name__ == "__main__":
    main()
