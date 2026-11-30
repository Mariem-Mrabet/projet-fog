"""Outils de texte partagés : normalisation, mots utiles, détection de langue."""
import re
import unicodedata

_MOT = re.compile(r"[a-z0-9]+")

STOP_FR = set(
    """a au aux avec ce ces cet cette dans de des du elle en et est etre il ils je la le les leur lui
    ma mais me meme mes moi mon ne nos notre nous on ou par pas pour qu que qui sa se ses son sont sur ta te
    tes toi ton tu un une vos votre vous c d j l m n s t y ete etait sont ont avoir fait faire comme plus
    tres aussi donc alors quoi quel quelle quels quelles comment pourquoi quand combien ou entre sans sous
    cela ceci ca peut peuvent doit tout tous toute toutes""".split()
)
STOP_EN = set(
    """a an the and or but if of to in on at by for with from is are was were be been being it its this
    that these those i you he she we they them his her our your their what which who whom how why when where
    do does did done have has had not no can could should would will shall may might must as than then so
    there here about into over under also very just""".split()
)
STOP = STOP_FR | STOP_EN


def normaliser(texte: str) -> str:
    """Minuscules, sans accents."""
    t = unicodedata.normalize("NFKD", texte.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def mots(texte: str) -> list:
    return _MOT.findall(normaliser(texte))


def mots_contenu(texte: str) -> list:
    """Mots porteurs de sens (sans mots vides ni mots très courts)."""
    return [m for m in mots(texte) if len(m) > 2 and m not in STOP]


def detecter_langue(texte: str) -> str:
    """Renvoie 'fr', 'en' ou '?' (pas assez d'indices)."""
    ms = mots(texte)
    fr = sum(1 for m in ms if m in STOP_FR and m not in STOP_EN)
    en = sum(1 for m in ms if m in STOP_EN and m not in STOP_FR)
    if fr + en < 2:
        return "?"
    if fr >= 1.5 * en:
        return "fr"
    if en >= 1.5 * fr:
        return "en"
    return "?"
