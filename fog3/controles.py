"""Contrôles simples (sans LLM) de Fog 3 : format, langue, ancrage dans les passages."""
import re

from common.prompts import MARQUEUR_INSUFFISANT
from common.texte import detecter_langue, mots_contenu, normaliser

_REFUS = re.compile(
    r"(je ne sais pas|je n'ai pas (assez d'|d')information|aucune information|"
    r"ne (me )?permettent pas de repondre|ne contiennent pas|i don'?t know|not enough information|"
    r"cannot answer|ne peux pas repondre)"
)
_FUITE = re.compile(r"(<\|im_(start|end)\|>|\[/?INST\]|<\/?s>|###\s*(question|passages))", re.I)


def est_insuffisant(reponse: str) -> bool:
    if MARQUEUR_INSUFFISANT in reponse.upper():
        return True
    return bool(_REFUS.search(normaliser(reponse)))


def format_ok(reponse: str):
    r = (reponse or "").strip()
    if len(r) < 2:
        return False, "réponse vide"
    if len(r) > 6000:
        return False, "réponse trop longue"
    if est_insuffisant(r):
        return False, "passages insuffisants"
    if _FUITE.search(r):
        return False, "fuite de balises du prompt"
    return True, "ok"


def langue_ok(question: str, reponse: str):
    lq, lr = detecter_langue(question), detecter_langue(reponse)
    return (lq == "?" or lr == "?" or lq == lr), f"question={lq} réponse={lr}"


def pertinence(question: str, reponse: str) -> float:
    """Part des mots porteurs de sens de la question repris dans la réponse (1.0 si la question n'en a pas)."""
    mq = set(m[:6] for m in mots_contenu(question))
    if not mq:
        return 1.0
    mr = set(m[:6] for m in mots_contenu(reponse))
    return len(mq & mr) / len(mq)


def ancrage(reponse: str, passages: list) -> float:
    """Part des mots porteurs de sens de la réponse que l'on retrouve dans les passages.
    Comparaison sur les 6 premières lettres (tolère pluriels et conjugaisons)."""
    mr = mots_contenu(reponse)
    if not mr:
        return 0.0
    vocab = set()
    for p in passages:
        vocab.update(m[:6] for m in mots_contenu(p.get("texte") or ""))
    return sum(1 for m in mr if m[:6] in vocab) / len(mr)
