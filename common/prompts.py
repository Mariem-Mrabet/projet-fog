"""Prompts et outils de réponse partagés (Fog 3, Cloud, secours de Fog 2)."""
import re
from typing import List

from .texte import mots_contenu

MARQUEUR_INSUFFISANT = "INSUFFISANT"
PREFIXE_DEGRADE = ("[Réponse dégradée : le Cloud n'a pas répondu à temps. "
                   "Cette réponse est construite uniquement à partir des données locales.]\n")

SYSTEME_LOCAL = (
    "Tu es l'assistant d'un système de questions-réponses. Réponds UNIQUEMENT à partir des passages fournis. "
    "Réponds dans la même langue que la question, de façon claire et concise (5 phrases maximum). "
    f"Si les passages ne permettent pas de répondre, réponds exactement : {MARQUEUR_INSUFFISANT}"
)

SYSTEME_CLOUD = (
    "Tu es l'assistant d'un système de questions-réponses. Tu reçois des passages venant de deux bases : "
    "la base locale des Fogs (origine=fog) et la base complète du Cloud (origine=cloud). "
    "Réponds d'abord à partir de ces passages, dans la même langue que la question, de façon claire et "
    "précise (8 phrases maximum). Si et seulement si les passages ne suffisent pas, utilise tes connaissances "
    "générales et commence alors ta réponse par « (Hors base) »."
)

SYSTEME_VERIF = "Tu es un contrôleur qualité strict. Tu réponds uniquement par OUI ou NON."


def formater_passages(passages: List[dict], max_car: int = 1200) -> str:
    lignes = []
    for n, p in enumerate(passages, 1):
        texte = (p.get("texte") or "")[:max_car]
        lignes.append(f"[{n}] (source : {p.get('source', '?')}, origine : {p.get('origine', 'fog')})\n{texte}")
    return "\n\n".join(lignes)


def prompt_reponse(question: str, passages: List[dict]) -> str:
    return f"Passages :\n{formater_passages(passages)}\n\nQuestion : {question}\n\nRéponse :"


def prompt_verification(question: str, passages: List[dict], reponse: str) -> str:
    return (
        f"Passages :\n{formater_passages(passages, 800)}\n\nQuestion : {question}\n\n"
        f"Réponse proposée : {reponse}\n\n"
        "La réponse proposée est-elle correcte, pertinente pour la question, ET justifiée par les passages ? "
        "Réponds uniquement par OUI ou NON."
    )


def reponse_extractive(question: str, passages: List[dict], max_phrases: int = 3) -> str:
    """Réponse de secours sans LLM : les phrases des passages les plus proches de la question."""
    q = set(mots_contenu(question))
    candidats = []
    for i, p in enumerate(passages):
        for j, phrase in enumerate(re.split(r"(?<=[.!?])\s+|\n+", p.get("texte") or "")):
            phrase = phrase.strip(" -*#\t")
            if len(phrase) < 25:
                continue
            score = len(q & set(mots_contenu(phrase))) + 0.5 * float(p.get("score", 0))
            candidats.append((score, i, j, phrase))
    if not candidats:
        return ""
    meilleurs = sorted(candidats, key=lambda c: -c[0])[:max_phrases]
    meilleurs.sort(key=lambda c: (c[1], c[2]))  # on garde l'ordre de lecture
    return " ".join(c[3] for c in meilleurs)
