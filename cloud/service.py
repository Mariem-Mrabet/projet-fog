"""Logique du Cloud : complète avec la base complète (ChromaDB) et le LLM complet.

Le Cloud ne charge AUCUN modèle d'embedding : il reçoit l'embedding calculé par Fog 1
(via Fog 2) et cherche directement dans sa base. Il fusionne ses passages avec le
contexte local envoyé par Fog 2, puis renvoie la réponse ET les passages utilisés
(`sources`), pour que Fog 3 puisse vérifier l'ancrage.
"""
import logging
import time

from common import config
from common.activite import Activite
from common.llm import LLMIndisponible, OpenAICompatLLM
from common.prompts import SYSTEME_CLOUD, prompt_reponse, reponse_extractive
from common.texte import normaliser
from common.vectorstore import VectorStore

log = logging.getLogger("cloud")


def fusionner(locaux: list, cloud: list, maximum: int) -> list:
    vus, sortie = set(), []
    for p in sorted(locaux + cloud, key=lambda x: -float(x.get("score", 0))):
        cle = normaliser(p.get("texte", ""))[:200]
        if cle in vus:
            continue
        vus.add(cle)
        sortie.append(p)
    return sortie[:maximum]


class Cloud:
    def __init__(self, store: VectorStore = None, llm=None):
        self.store = store or VectorStore(config.DATA_DIR / "cloud", "base_complete")
        self.llm = llm or OpenAICompatLLM()
        self.activite = Activite()

    def answer(self, query: str, embedding: list, local_passages: list) -> dict:
        t0 = time.perf_counter()
        cloud_p = self.store.search(embedding, config.TOP_K) if embedding else []
        for p in cloud_p:
            p["origine"] = "cloud"
        for p in local_passages:
            p.setdefault("origine", "fog")
        sources = fusionner(list(local_passages), cloud_p, config.MAX_PASSAGES_CLOUD)
        details = {"nb_passages_fog": len(local_passages), "nb_passages_cloud": len(cloud_p)}
        try:
            reponse = self.llm.chat(SYSTEME_CLOUD, prompt_reponse(query, sources))
            details["via"] = "llm"
        except LLMIndisponible as e:
            log.warning("LLM complet indisponible : %s", e)
            reponse = reponse_extractive(query, sources, max_phrases=4) or \
                "Aucune information disponible dans la base pour répondre à cette question."
            details["via"] = "extractif (LLM indisponible)"
        ms = (time.perf_counter() - t0) * 1000
        details["cloud_total_ms"] = round(ms, 1)
        via_llm = details["via"] == "llm"
        self.activite.ajouter(
            "question", query, badge="LLM complet" if via_llm else "extractif", couleur="violet" if via_llm else "orange",
            lignes=[("Contexte local reçu de Fog 2", f"{len(local_passages)} passages"),
                    ("Trouvés dans la base complète", f"{len(cloud_p)} passages"),
                    ("Envoyés au LLM après fusion", f"{len(sources)} passages (sans doublons, {config.MAX_PASSAGES_CLOUD} max)"),
                    ("Sources", " · ".join(f"{p.get('source')} ({p.get('score')}, {p.get('origine')})" for p in sources)),
                    ("Rédaction", f"{config.CLOUD_LLM_MODEL} chez Groq" if via_llm else details["via"]),
                    ("Suite", "réponse renvoyée à Fog 2, qui la fait valider par Fog 3")],
            texte=reponse, duree_ms=ms, ok=via_llm)
        return {"answer": reponse, "sources": sources, "details": details}
