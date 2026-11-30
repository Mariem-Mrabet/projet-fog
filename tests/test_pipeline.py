"""Tests hors ligne de tous les chemins, sur UNE machine, sans réseau, sans modèle ni Ollama.

Les 4 services tournent dans le même processus ; les appels HTTP sont redirigés
vers les fonctions des services. Lancer depuis la racine du projet :
    python -m tests.test_pipeline
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="fogtest_")
os.environ.update({
    "EMBED_BACKEND": "hash", "DATA_DIR": TMP, "API_TOKEN": "", "FORCE_LIGHT": "0",
    "SEUIL_CHARGE": "101",  # la machine de test ne doit pas passer en mode allégé par hasard
    "FOG1_URL": "http://fog1", "FOG2_URL": "http://fog2", "FOG3_URL": "http://fog3", "CLOUD_URL": "http://cloud",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import client, config  # noqa: E402
from common.embedder import Embedder  # noqa: E402
from common.llm import LLMIndisponible  # noqa: E402
from common.prompts import PREFIXE_DEGRADE, reponse_extractive  # noqa: E402
from common.vectorstore import VectorStore  # noqa: E402
from cloud.service import Cloud  # noqa: E402
from fog1.service import Fog1  # noqa: E402
from fog2.service import Fog2  # noqa: E402
from fog3.service import Fog3  # noqa: E402


# ------------------------------------------------------------------ faux composants
class FauxLLM:
    """Répond avec les phrases des passages ; vérification = OUI. mode='insuffisant' ou 'panne'."""
    def __init__(self):
        self.mode = "normal"
        self.appels_verif = 0

    def chat(self, systeme, utilisateur, max_tokens=400, temperature=0.2):
        if self.mode == "panne":
            raise LLMIndisponible("panne simulée")
        if "OUI ou NON" in utilisateur:
            self.appels_verif += 1
            return "OUI"
        if self.mode == "insuffisant":
            return "INSUFFISANT"
        q = utilisateur.split("Question :")[-1].split("Réponse :")[0].strip()
        bloc = utilisateur.split("Passages :")[1].split("Question :")[0]
        passages = [{"texte": t, "score": 1} for t in bloc.split("\n\n")]
        return reponse_extractive(q, passages) or "INSUFFISANT"

    def disponible(self):
        return self.mode != "panne"


class FauxStore:
    """Base dont on impose le score (pour tester chaque seuil précisément)."""
    def __init__(self, texte):
        self.score, self.texte = 0.9, texte

    def search(self, emb, k):
        return [{"id": "x", "texte": self.texte, "source": "faux.md", "score": self.score}]

    def count(self):
        return 1


EN_PANNE = set()


def faux_post(url, payload, timeout):
    service = url.split("//")[1].split("/")[0]
    chemin = "/" + url.split("//")[1].split("/", 1)[1]
    if service in EN_PANNE:
        raise client.ErreurService(f"{url} injoignable (simulé)")
    import copy
    p = copy.deepcopy(payload)
    if service == "fog2" and chemin == "/answer_local":
        return fog2.answer_local(p["query"], p["embedding"], p.get("force_cloud", False))
    if service == "fog3" and chemin == "/generate":
        return fog3.generate(p["query"], p["passages"], p.get("verify", False), p.get("light", False),
                             p.get("degraded", False))
    if service == "fog3" and chemin == "/validate":
        return fog3.validate(p["query"], p["passages"], p["answer"], p.get("light", False))
    if service == "cloud" and chemin == "/answer":
        return cloud.answer(p["query"], p["embedding"], p.get("local_passages", []))
    raise AssertionError(f"POST inattendu {url}")


def faux_get(url, params=None, timeout=10):
    service = url.split("//")[1].split("/")[0]
    if service in EN_PANNE:
        raise client.ErreurService("injoignable (simulé)")
    if url.endswith("/export"):
        return cloud.store.export(depuis=params["since"], limite=params["limit"], decalage=params["offset"])
    raise AssertionError(f"GET inattendu {url}")


client.post = faux_post
client.get = faux_get

TEXTE = ("Le fog computing place des ressources de calcul entre les objets connectés et le cloud. "
         "Il réduit la latence car les requêtes sont traitées sur le réseau local. "
         "Il économise aussi de la bande passante.")
llm = FauxLLM()
store_fog2 = FauxStore(TEXTE)
fog2 = Fog2(store=store_fog2)
fog3 = Fog3(llm=llm)
cloud = Cloud(store=VectorStore(Path(TMP) / "cloud", "base_complete"), llm=FauxLLM())
fog1 = Fog1(embedder=Embedder("hash"))

Q = "Qu'est-ce que le fog computing et pourquoi réduit-il la latence ?"
resultats = []


def verifier(nom, cond, info=""):
    resultats.append(cond)
    print(f"{'OK ' if cond else 'ÉCHEC'}  {nom}  {info}")


def reset():
    EN_PANNE.clear()
    llm.mode = "normal"
    os.environ["FORCE_LIGHT"] = "0"
    fog1.cache.vider()


# ------------------------------------------------------------------ scénarios
reset()
store_fog2.score = 0.90
r = fog1.ask(Q)
verifier("score 0,90 -> local", r["route"] == "local" and r["validated"], r["route"])
r2 = fog1.ask(Q)
verifier("même question -> cache", r2["route"] == "cache" and r2["answer"] == r["answer"], r2["route"])
r3 = fog1.ask("Qu'est-ce que le fog computing, et pourquoi réduit-il la latence ?")
verifier("reformulation proche -> cache", r3["route"] == "cache", f"{r3['route']} sim={r3['score']}")

reset()
store_fog2.score = 0.65
n0 = llm.appels_verif
r = fog1.ask(Q)
verifier("score 0,65 -> local_verifie + vérif LLM", r["route"] == "local_verifie" and r["validated"]
         and llm.appels_verif == n0 + 1, f"{r['route']} ancrage={r['details']['fog3'].get('ancrage')}")

reset()
store_fog2.score = 0.65
llm.mode = "insuffisant"
r = fog1.ask(Q)
verifier("vérification ratée -> cloud", r["route"] == "cloud" and r["details"]["raison_cloud"] ==
         "verification_echouee", f"{r['route']} validée={r['validated']}")

reset()
store_fog2.score = 0.30
r = fog1.ask(Q)
verifier("score 0,30 -> cloud validé par Fog 3", r["route"] == "cloud" and r["validated"]
         and r["details"]["raison_cloud"] == "score_faible", f"validation={r['details'].get('validation')}")
verifier("contexte local transmis au Cloud", r["details"]["cloud"]["nb_passages_fog"] == 1)
verifier("réponse Cloud validée -> mise en cache", fog1.ask(Q)["route"] == "cache")

reset()
store_fog2.score = 0.95
longue = "Explique le fog computing et la latence du réseau local. " * 40
r = fog1.ask(longue)
verifier("> 300 mots -> cloud", r["route"] == "cloud" and r["details"]["raison_cloud"] == "requete_longue",
         f"{r['details']['nb_mots']} mots")

reset()
store_fog2.score = 0.30
EN_PANNE.add("cloud")
r = fog1.ask(Q)
verifier("Cloud en panne -> réponse dégradée par Fog 3", r["route"] == "degrade" and not r["validated"]
         and r["answer"].startswith(PREFIXE_DEGRADE.strip()[:20]))
verifier("réponse dégradée NON mise en cache", fog1.ask(Q)["route"] == "degrade")

reset()
store_fog2.score = 0.30
EN_PANNE.update({"cloud", "fog3"})
r = fog1.ask(Q)
verifier("Cloud + Fog 3 en panne -> dégradée par Fog 2", r["route"] == "degrade" and "fog computing" in r["answer"])

reset()
store_fog2.score = 0.90
EN_PANNE.add("fog3")
r = fog1.ask(Q)
verifier("Fog 3 en panne -> cloud non validé", r["route"] == "cloud" and not r["validated"])

reset()
EN_PANNE.add("fog2")
r = fog1.ask(Q)
verifier("Fog 2 en panne -> erreur propre", r["route"] == "erreur" and "indisponible" in r["answer"])

reset()
store_fog2.score = 0.65
os.environ["FORCE_LIGHT"] = "1"
n0 = llm.appels_verif
r = fog1.ask(Q)
verifier("surcharge -> vérif LLM sautée, aucun Fog sauté", r["route"] == "local_verifie"
         and llm.appels_verif == n0 and "sautée" in r["details"]["fog3"]["verif_llm"]
         and r["details"]["light_fog1"] and r["details"]["light_fog2"])

reset()
store_fog2.score = 0.90
llm.mode = "panne"
r = fog1.ask(Q)
verifier("Ollama absent -> réponse extractive", r["route"] == "local" and r["details"]["fog3"]["via_llm"] is False)

reset()
r = fog3.validate("What is fog computing?", [{"texte": TEXTE}], "Le fog computing réduit la latence.")
verifier("validation : langue différente refusée", not r["ok"], r["details"]["langue"])
r = fog3.validate(Q, [{"texte": TEXTE}], "La tour Eiffel mesure 330 mètres et fut construite en 1889.")
verifier("validation : réponse inventée refusée (ancrage)", not r["ok"], f"ancrage={r['details']['ancrage']}")
r = fog3.validate("Quelle est la capitale de l'Australie ?", [{"texte": TEXTE}], TEXTE)
verifier("validation : réponse hors sujet refusée (pertinence)", not r["ok"],
         f"pertinence={r['details']['pertinence']}")

# ------------------------------------------------------------------ vraie base + synchro
emb = Embedder("hash")
docs = {"d1": ("Docker empaquette une application dans une image et la lance en conteneur.", 1),
        "d2": ("Le modèle IaaS fournit des machines virtuelles au client.", 0)}
cloud.store.upsert(list(docs), [d[0] for d in docs.values()], emb.encode([d[0] for d in docs.values()]),
                   [{"source": k, "diffuser": d[1]} for k, d in docs.items()])
fog2_reel = Fog2(store=VectorStore(Path(TMP) / "fog2", "fog_local"))
s = fog2_reel.synchroniser()
verifier("synchro : seuls les passages diffusés arrivent chez Fog 2", s["importes"] == 1 and s["base_locale"] == 1,
         str(s))
verifier("synchro incrémentale : rien de neuf", fog2_reel.synchroniser()["importes"] == 0)
p = fog2_reel.store.search(emb.encode_un("Docker image conteneur application"), 3)
verifier("recherche dans la base synchronisée", p and p[0]["id"] == "d1", f"score={p[0]['score'] if p else None}")
fog2_relu = Fog2(store=VectorStore(Path(TMP) / "fog2", "fog_local"))
verifier("base et état de synchro persistés sur disque", fog2_relu.store.count() == 1 and fog2_relu.derniere_sync > 0)

# ------------------------------------------------------------------ tableaux de bord (journal d'activité)
ev2 = fog2.activite.depuis(0)["evenements"]
ev3 = fog3.activite.depuis(0)["evenements"]
evc = cloud.activite.depuis(0)["evenements"]
badges2 = {e["badge"] for e in ev2 if e["type"] == "question"}
verifier("Fog 2 journalise chaque route", {"local", "local_verifie", "cloud", "degrade"} <= badges2, str(sorted(badges2)))
ex_cloud = next(e for e in ev2 if e["badge"] == "cloud")
verifier("Fog 2 : décision et score affichés", any(k == "Décision" for k, _ in ex_cloud["lignes"])
         and any(k == "Score de confiance" for k, _ in ex_cloud["lignes"]))
types3 = {(e["type"], e["badge"]) for e in ev3}
verifier("Fog 3 journalise générations et validations",
         ("validation", "acceptée") in types3 and ("validation", "refusée") in types3
         and any(t == "génération" for t, _ in types3), str(sorted(types3))[:120])
refus = [e for e in ev3 if e["badge"] == "refusée"]
verifier("Fog 3 : motif du refus expliqué", all(any(k == "Motif du refus" for k, _ in e["lignes"]) for e in refus),
         next(v for k, v in refus[0]["lignes"] if k == "Motif du refus"))
verifier("Cloud journalise ses réponses", any(e["type"] == "question" for e in evc)
         and any(k == "Envoyés au LLM après fusion" for k, _ in evc[0]["lignes"]))
verifier("Fog 2 journalise la synchro", any(e["type"] == "synchro" for e in fog2_reel.activite.depuis(0)["evenements"]))
verifier("Lecture incrémentale du journal", fog2.activite.depuis(ev2[-1]["id"])["evenements"] == [])

stats = fog1.journal.stats()
verifier("statistiques calculées", stats["total"] > 10 and "taux_resolution_fog_pct" in stats,
         f"résolution Fog = {stats['taux_resolution_fog_pct']} %")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(resultats)}/{len(resultats)} tests réussis")
sys.exit(0 if all(resultats) else 1)
