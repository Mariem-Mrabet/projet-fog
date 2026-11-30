"""Logique de Fog 3 (Maryem) : génère la réponse locale ou valide la réponse du Cloud.

/generate : rédige une réponse avec le LLM local à partir des passages.
            verify=True ajoute l'ancrage + une vérification par le LLM.
            degraded=True : réponse de secours quand le Cloud n'a pas répondu.
/validate : contrôle la réponse du Cloud (ancrage, format, langue, puis LLM).

Sous charge (CPU ou RAM > SEUIL_CHARGE) : version réduite, la vérification par le
LLM est sautée et seuls les contrôles simples sont faits ; réponses plus courtes.
Si Ollama est indisponible : réponse extractive (phrases tirées des passages).
"""
import logging
import time

from common import config, load
from common.activite import Activite
from common.llm import LLMIndisponible, OllamaLLM
from common.prompts import (PREFIXE_DEGRADE, SYSTEME_LOCAL, SYSTEME_VERIF, prompt_reponse,
                            prompt_verification, reponse_extractive)
from common.texte import normaliser

from . import controles

log = logging.getLogger("fog3")

MSG_RIEN = "Je n'ai trouvé aucune information pertinente dans la base locale pour répondre à cette question."


def motif_refus(d: dict) -> str:
    """Premier contrôle qui a échoué, en clair (pour le tableau de bord)."""
    if d.get("format") not in (None, "ok"):
        return f"format : {d['format']}"
    langue = d.get("langue", "")
    if langue and "question=" in langue:
        q, r = langue.replace("question=", "").split(" réponse=")
        if q != "?" and r != "?" and q != r:
            return f"langue différente ({langue})"
    if d.get("ancrage") is not None and d["ancrage"] < config.SEUIL_ANCRAGE:
        return f"ancrage {d['ancrage']} < {config.SEUIL_ANCRAGE} : réponse peu appuyée sur les passages"
    if d.get("pertinence") is not None and d["pertinence"] == 0:
        return "pertinence nulle : aucun mot-clé de la question dans la réponse"
    if d.get("verif_llm") == "NON":
        return "le LLM local a répondu NON"
    return ""


def _lignes_controles(d: dict, nb_passages: int):
    return [
        ("Rédaction", None if "via_llm" not in d else ("LLM local (" + config.OLLAMA_MODEL + ")" if d["via_llm"]
                                                      else "extractive (LLM indisponible)")),
        ("Passages reçus", nb_passages),
        ("1. Format", d.get("format")),
        ("2. Langue", d.get("langue")),
        ("3. Ancrage dans les passages", f"{d['ancrage']}  (seuil {config.SEUIL_ANCRAGE})" if "ancrage" in d else None),
        ("4. Pertinence", f"{d['pertinence']}  (doit être > 0)" if "pertinence" in d else None),
        ("5. Vérification par le LLM", d.get("verif_llm")),
        ("Motif du refus", motif_refus(d) or None),
        ("Mode allégé (Fog 3)", d.get("light_fog3")),
    ]


class Fog3:
    def __init__(self, llm=None):
        self.llm = llm or OllamaLLM()
        self.activite = Activite()

    # ------------------------------------------------------------------ génération
    def generate(self, query: str, passages: list, verify: bool = False, light: bool = False,
                 degraded: bool = False) -> dict:
        t0 = time.perf_counter()
        res = self._generate(query, passages, verify, light, degraded)
        d = res.get("details", {})
        if degraded:
            badge, couleur = "réponse dégradée", "orange"
        else:
            badge = ("générée et vérifiée" if verify else "générée") if res["ok"] else "refusée"
            couleur = "vert" if res["ok"] else "rouge"
        lignes = [("Demande de Fog 2", "réponse de secours (Cloud muet)" if degraded else
                   ("générer + vérifier (score entre les seuils)" if verify else "générer (score élevé)"))]
        lignes += _lignes_controles(d, len(passages))
        self.activite.ajouter("génération", query, badge=badge, couleur=couleur, lignes=lignes,
                              texte=res.get("answer", ""), duree_ms=(time.perf_counter() - t0) * 1000, ok=res["ok"])
        return res

    def _generate(self, query: str, passages: list, verify: bool = False, light: bool = False,
                  degraded: bool = False) -> dict:
        t0 = time.perf_counter()
        light = light or load.surcharge()
        details = {"light_fog3": light, "verify": verify, "degraded": degraded}
        if not passages:
            texte = (PREFIXE_DEGRADE + MSG_RIEN) if degraded else MSG_RIEN
            return {"answer": texte, "ok": False, "details": {**details, "controle": "aucun passage"}}

        reponse, via_llm = self._rediger(query, passages, light)
        details["via_llm"] = via_llm
        details["generation_ms"] = round((time.perf_counter() - t0) * 1000, 1)

        if degraded:
            if controles.est_insuffisant(reponse):
                reponse = reponse_extractive(query, passages) or MSG_RIEN
            return {"answer": PREFIXE_DEGRADE + reponse, "ok": False, "details": details}

        ok, ctrl = self._controler(query, passages, reponse, approfondi=verify, light=light)
        details.update(ctrl)
        details["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return {"answer": reponse, "ok": ok, "details": details}

    # ------------------------------------------------------------------ validation
    def validate(self, query: str, passages: list, answer: str, light: bool = False) -> dict:
        t0 = time.perf_counter()
        light = light or load.surcharge()
        reponse = (answer or "").strip()
        ok, ctrl = self._controler(query, passages, reponse, approfondi=True, light=light)
        ms = (time.perf_counter() - t0) * 1000
        ctrl.update({"light_fog3": light, "validation_ms": round(ms, 1)})
        origines = sorted({p.get("origine", "fog") for p in passages})
        lignes = [("Réponse à contrôler", "réponse du Cloud"), ("Origine des passages", origines)]
        lignes += _lignes_controles(ctrl, len(passages))
        self.activite.ajouter("validation", query, badge="acceptée" if ok else "refusée",
                              couleur="vert" if ok else "rouge", lignes=lignes, texte=reponse, duree_ms=ms, ok=ok)
        return {"ok": ok, "answer": reponse, "details": ctrl}

    # ------------------------------------------------------------------ interne
    def _rediger(self, query, passages, light):
        try:
            texte = self.llm.chat(SYSTEME_LOCAL, prompt_reponse(query, passages),
                                  max_tokens=200 if light else 450)
            return texte, True
        except LLMIndisponible as e:
            log.warning("LLM local indisponible, réponse extractive : %s", e)
            return reponse_extractive(query, passages) or MSG_RIEN, False

    def _controler(self, query, passages, reponse, approfondi, light):
        ctrl = {}
        fmt, raison_fmt = controles.format_ok(reponse)
        lng, raison_lng = controles.langue_ok(query, reponse)
        ctrl["format"] = raison_fmt
        ctrl["langue"] = raison_lng
        ok = fmt and lng
        if approfondi:
            anc = controles.ancrage(reponse, passages)
            pert = controles.pertinence(query, reponse)
            ctrl["ancrage"] = round(anc, 3)
            ctrl["pertinence"] = round(pert, 3)
            # ancré dans les passages ET en rapport avec la question (au moins un mot-clé repris)
            ok = ok and anc >= config.SEUIL_ANCRAGE and pert > 0
            if not ok:
                ctrl["verif_llm"] = "non nécessaire (contrôles simples échoués)"
            elif light:
                ctrl["verif_llm"] = "sautée (mode allégé, surcharge)"
            else:
                verdict = self._verifier_llm(query, passages, reponse)
                ctrl["verif_llm"] = {True: "OUI", False: "NON", None: "indisponible"}[verdict]
                if verdict is False:
                    ok = False
        ctrl["ok"] = ok
        return ok, ctrl

    def _verifier_llm(self, query, passages, reponse):
        try:
            r = normaliser(self.llm.chat(SYSTEME_VERIF, prompt_verification(query, passages, reponse),
                                         max_tokens=5, temperature=0.0)).strip(" .*\"'")
        except LLMIndisponible:
            return None
        if r.startswith(("oui", "yes")):
            return True
        if r.startswith(("non", "no")):
            return False
        return None
