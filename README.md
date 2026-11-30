# Projet Fog RAG : 3 Fogs + Cloud

Système de questions-réponses réparti sur **3 PC reliés par Tailscale** (Fog 1, Fog 2, Fog 3) et un **Cloud** (conteneur Docker sur un 4e PC du même réseau Tailscale, LLM complet via l'API Groq).

```
                Utilisateur  (navigateur : http://<IP-Fog1>:8001)
                     │ question            ▲ réponse
                     ▼                     │
   ┌──────────── Réseau local : 3 PC (Tailscale) ───────────────────────┐
   │  Fog 1 : Yessine  ◄──────►  Fog 2 : Anis  ◄──────►  Fog 3 : Maryem │
   │  entrée, embedding,         recherche, score,       LLM local :    │
   │  cache, supervision         choix local/Cloud       génère/valide  │
   └──────────────────────────────────┬──────────▲──────────────────────┘
                 contexte local /     │          │ synchro toutes les 15 min
                 réponse              ▼          │
   ┌─────────────── Cloud : conteneur Docker sur un 4e PC ──────────────┐
   │  API /answer (LLM complet)          ChromaDB (base complète)       │
   └────────────────────────────────────────────────────────────────────┘
```

**Principe :** Fog 1 reçoit toutes les questions et ne parle qu'à Fog 2. Fog 2 cherche localement, puis choisit entre Fog 3 (réponse locale) et le Cloud. Quand le Cloud répond, Fog 3 valide sa réponse avant qu'elle ne remonte. Le Cloud n'est jamais appelé seul.

---

## Sommaire

1. [Contenu du projet](#1-contenu-du-projet)
2. [Les chemins de routage](#2-les-chemins-de-routage)
3. [Contrat d'interface](#3-contrat-dinterface)
4. [Ce qu'il faut sur chaque machine](#4-ce-quil-faut-sur-chaque-machine)
5. [Étape 0 : tester sur un seul PC (recommandé)](#5-étape-0--tester-sur-un-seul-pc-recommandé)
6. [Déploiement sur 3 PC + Cloud](#6-déploiement-sur-3-pc--cloud)
7. [Charger les données](#7-charger-les-données)
8. [Tester et mesurer](#8-tester-et-mesurer)
9. [Réglages](#9-réglages)
10. [Dépannage](#10-dépannage)

---

## 1. Contenu du projet

```
projet-fog/
├── run.py                  Lanceur : python run.py fog1 | fog2 | fog3 | cloud
├── .env.example            Configuration à copier en .env (même fichier sur toutes les machines)
├── common/                 Code partagé (config, client HTTP, base vectorielle, LLM, prompts…)
├── fog1/                   Yessine : /ask, embedding, cache sémantique, journal, interface web
├── fog2/                   Anis   : /answer_local, score, choix du chemin, appel Cloud, synchro
├── fog3/                   Maryem : /generate, /validate, contrôles, LLM local (Ollama)
├── cloud/                  Cloud  : /answer, /upsert, /export + Dockerfile + docker-compose.yml
├── scripts/
│   ├── ingest.py           Indexe des documents dans Fog 2 ou dans le Cloud
│   ├── sync_maintenant.py  Force la synchro Fog 2 ← Cloud
│   ├── verifier_reseau.py  Vérifie que les 4 nœuds répondent
│   ├── test_systeme.py     Scénario de démonstration + mini test de charge
│   └── calibrer.py         Aide au réglage des seuils
├── tests/test_pipeline.py  24 tests hors ligne de tous les chemins (sans réseau ni modèle)
├── requirements/           Dépendances par machine
└── data/
    ├── docs_local/         Données propres aux Fogs      → base locale de Fog 2
    ├── docs_cloud/         Base complète                 → Cloud seulement
    └── docs_partages/      Documents du Cloud recopiés chez Fog 2 par la synchro
```

## 2. Les chemins de routage

| Route renvoyée | Condition | Parcours |
|---|---|---|
| `cache` | similarité ≥ 0,92 avec une question déjà résolue et validée | Fog 1 seul |
| `local` | score ≥ 0,75 | Fog 1 → Fog 2 → Fog 3 (génère) → Fog 1 |
| `local_verifie` | 0,55 ≤ score < 0,75 | idem + vérification par Fog 3 (ancrage, pertinence, LLM). Échec → chemin Cloud |
| `cloud` | score < 0,55, requête > 300 mots, ou vérification ratée | Fog 1 → Fog 2 → Cloud → Fog 3 (valide) → Fog 1 |
| `degrade` | le Cloud n'a pas répondu en 8 s | Fog 3 construit une réponse à partir des passages locaux, signalée comme dégradée |
| `erreur` | Fog 2 injoignable | Fog 1 renvoie un message clair |

Points d'optimisation intégrés au code :

- **Embedding calculé une seule fois** par Fog 1, puis transmis à Fog 2 et au Cloud. Le Cloud ne charge aucun modèle (≈ 300 Mo de RAM).
- **Contexte local envoyé au Cloud** : le Cloud fusionne les passages de Fog 2 avec les siens.
- **Réponse du Cloud validée par Fog 3** : format, langue, ancrage dans les passages, pertinence par rapport à la question, puis vérification « OUI/NON » par le LLM local.
- **Le cache apprend** : toute réponse validée (`local`, `local_verifie`, `cloud`) est mise en cache. Les réponses dégradées ou non validées ne le sont jamais.
- **Sous charge (> 85 % CPU ou RAM), chaque Fog s'allège, aucun n'est sauté** :
  - Fog 1 ne compare la question qu'aux 200 dernières entrées du cache ;
  - Fog 2 cherche 3 passages au lieu de 5 ;
  - Fog 3 saute la vérification par le LLM (contrôles simples seulement) et produit des réponses plus courtes.
- **Pannes** : Cloud muet → réponse dégradée ; Fog 3 éteint → réponse du Cloud renvoyée « non validée » ; Fog 3 et Cloud éteints → Fog 2 construit lui-même une réponse extractive ; Ollama absent → réponse extractive (phrases tirées des passages).

## 3. Contrat d'interface

Toutes les routes internes exigent l'en-tête `X-API-Key: <API_TOKEN>` (si `API_TOKEN` est défini).

| Service | Endpoint | Entrée | Sortie |
|---|---|---|---|
| Fog 1 :8001 | `POST /ask` | `{query}` | `{answer, route, validated, score, latence_ms, sources, details}` |
| Fog 1 | `POST /embed` | `{texts}` | `{embeddings}` (utilisé par l'ingestion) |
| Fog 1 | `GET /stats`, `/status`, `/journal`, `/` | – | indicateurs, état des 4 nœuds, journal, interface web |
| Fog 2 :8002 | `POST /answer_local` | `{query, embedding, force_cloud}` | `{answer, route, score, validated, sources, details}` |
| Fog 2 | `POST /search`, `/upsert`, `/sync` ; `GET /status` | – | calibrage, ingestion, synchro, supervision |
| Fog 3 :8003 | `POST /generate` | `{query, passages, verify, light, degraded}` | `{answer, ok, details}` |
| Fog 3 | `POST /validate` | `{query, passages, answer, light}` | `{ok, answer, details}` |
| Cloud :8000 | `POST /answer` | `{query, embedding, local_passages}` | `{answer, sources, details}` |
| Cloud | `POST /upsert`, `GET /export` | – | ingestion, synchro vers Fog 2 |

Un passage a la forme `{id, texte, source, score, origine}` (`origine` = `fog` ou `cloud`).
Deux ajouts au contrat initial : `force_cloud` (posé par Fog 1 pour les requêtes > 300 mots) et `sources` dans la réponse du Cloud (les passages réellement utilisés, pour que Fog 3 puisse vérifier l'ancrage).

## 4. Ce qu'il faut sur chaque machine

| Machine | Logiciels | RAM conseillée | Ce qui tourne |
|---|---|---|---|
| **PC 1 – Yessine** | Python 3.11 ou 3.12, Tailscale | 4 Go | Fog 1 + modèle d'embedding (~470 Mo, téléchargé au 1er lancement) |
| **PC 2 – Anis** | Python 3.11 ou 3.12, Tailscale | 4 Go | Fog 2 + ChromaDB locale |
| **PC 3 – Maryem** | Python 3.11 ou 3.12, Tailscale, **Ollama** | 8 Go | Fog 3 + LLM `qwen2.5:1.5b` (~1 Go) |
| **PC 4 – Cloud** | Docker Desktop (ou Python 3.11), Tailscale | 4 Go (8 Go avec Docker Desktop) | Conteneur Cloud + ChromaDB, LLM complet via API (Groq) |

> Évitez Python 3.13 : certaines dépendances (ChromaDB, torch) n'y ont pas toujours de version prête.

## 5. Étape 0 : tester sur un seul PC (recommandé)

Avant de répartir, faites tourner les 4 services sur une seule machine. Cela valide l'installation et le code.

```bash
# 1. Récupérer le projet et créer un environnement Python
cd projet-fog
python -m venv .venv
# Windows :   .venv\Scripts\activate
# Linux/Mac : source .venv/bin/activate
pip install -r requirements/fog1.txt -r requirements/fog2.txt

# 2. Configuration
copy .env.example .env        # Windows   (Linux/Mac : cp .env.example .env)
# Dans .env, mettre les 4 adresses en http://localhost:... (lignes déjà prêtes en commentaire)
# Optionnel : CLOUD_LLM_KEY=<votre clé Groq>

# 3. Tests hors ligne (aucun réseau ni modèle nécessaire)
python -m tests.test_pipeline         # doit afficher 24/24 tests réussis

# 4. Ollama (pour le LLM local) : installer depuis https://ollama.com puis
ollama pull qwen2.5:1.5b

# 5. Lancer les 4 services, chacun dans son terminal (venv activé)
python run.py cloud
python run.py fog3
python run.py fog2
python run.py fog1

# 6. Charger les données d'exemple et tester (5e terminal)
python scripts/ingest.py --dossier data/docs_local    --cible fog2
python scripts/ingest.py --dossier data/docs_cloud    --cible cloud
python scripts/ingest.py --dossier data/docs_partages --cible cloud --diffuser
python scripts/sync_maintenant.py
python scripts/test_systeme.py
```

Ouvrez ensuite **http://localhost:8001** dans le navigateur.

## 6. Déploiement sur 3 PC + le PC Cloud

### 6.1 Tailscale (les 4 machines)

1. Une seule personne crée le réseau (tailnet) avec un compte **Gmail** et invite les autres (offre Personal gratuite : jusqu'à 6 utilisateurs, appareils illimités).
2. Installer Tailscale sur les 3 PC Fog et sur le PC Cloud : https://tailscale.com/download, puis se connecter avec le compte invité.
3. Sur chaque machine, relever son adresse : `tailscale ip -4` → par exemple `100.101.1.1`.
4. Vérifier depuis chaque PC : `ping 100.101.1.2`, etc.

Exemple de répartition (à remplacer par vos vraies adresses) :

| Machine | Adresse Tailscale | Port |
|---|---|---|
| PC Yessine (Fog 1) | 100.101.1.1 | 8001 |
| PC Anis (Fog 2) | 100.101.1.2 | 8002 |
| PC Maryem (Fog 3) | 100.101.1.3 | 8003 |
| 4e PC (Cloud) | 100.101.1.4 | 8000 |

### 6.2 Le même `.env` sur toutes les machines

Copier le dossier du projet sur chaque PC (clé USB, Git, zip…), puis créer `.env` à partir de `.env.example` :

```ini
FOG1_URL=http://100.101.1.1:8001
FOG2_URL=http://100.101.1.2:8002
FOG3_URL=http://100.101.1.3:8003
CLOUD_URL=http://100.101.1.4:8000
API_TOKEN=une-longue-chaine-identique-partout
# seulement utile sur le PC Cloud :
CLOUD_LLM_KEY=gsk_...
```

Générer un jeton : `python -c "import secrets; print(secrets.token_hex(24))"`.
Gardez les commentaires sur des lignes séparées : un `#` en fin de ligne peut être lu comme une partie de la valeur.

### 6.3 Ouvrir le port sur chaque PC Windows

Dans PowerShell **en administrateur**, sur chaque PC, avec son propre port :

```powershell
New-NetFirewallRule -DisplayName "Fog 1" -Direction Inbound -Protocol TCP -LocalPort 8001 -Action Allow   # PC Yessine
New-NetFirewallRule -DisplayName "Fog 2" -Direction Inbound -Protocol TCP -LocalPort 8002 -Action Allow   # PC Anis
New-NetFirewallRule -DisplayName "Fog 3" -Direction Inbound -Protocol TCP -LocalPort 8003 -Action Allow   # PC Maryem
New-NetFirewallRule -DisplayName "Cloud" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow   # 4e PC
```

Linux (ufw) : `sudo ufw allow in on tailscale0 to any port 8002`.

### 6.4 Le PC Cloud (4e PC)

Le Cloud tourne sur un 4e PC du réseau Tailscale. Il a besoin de peu de ressources (environ 300 Mo de RAM) : il ne charge aucun modèle, le LLM complet est appelé chez Groq. Deux façons de le lancer :

**A. En conteneur Docker (recommandé, fidèle à l'architecture)**

1. Installer **Docker Desktop** (gratuit pour un usage personnel ou éducatif) : https://www.docker.com/products/docker-desktop/ — il active WSL 2 au besoin (redémarrage demandé). Lancer Docker Desktop et attendre « Engine running ».
2. Copier le projet dans `C:\projet-fog`, y placer le `.env` commun et ajouter la clé Groq (`CLOUD_LLM_KEY=gsk_...`).
3. Puis :

```powershell
cd C:\projet-fog\cloud
docker compose up -d --build      # 1re construction : quelques minutes
docker compose logs -f            # attendre « Cloud prêt », puis Ctrl+C
curl.exe http://localhost:8000/health
```

**B. Sans Docker (plus léger)**

```powershell
cd C:\projet-fog
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements/cloud.txt
python run.py cloud
```

- **Clé LLM** : créer une clé gratuite sur https://console.groq.com/keys et la mettre dans `CLOUD_LLM_KEY`. Vérifiez sur la console Groq que le modèle `CLOUD_LLM_MODEL` est toujours proposé (sinon, choisissez-en un autre de la liste). Toute API compatible OpenAI fonctionne (OpenRouter, OpenAI, ou un Ollama plus puissant via `http://hote:11434/v1`).
- **Sans clé**, le Cloud fonctionne quand même, mais en mode extractif (il renvoie les phrases les plus pertinentes de ses passages).
- **Pas de 4e PC ?** La même procédure fonctionne sur l'un des 3 PC Fog (de préférence celui qui a le plus de RAM), avec `CLOUD_URL` pointant vers ce PC.
- Désactiver la mise en veille du PC Cloud pendant la démo.

### 6.5 PC de Maryem : Fog 3

```bash
# 1. Installer Ollama : https://ollama.com/download
ollama pull qwen2.5:1.5b           # PC faible : qwen2.5:0.5b (et OLLAMA_MODEL=qwen2.5:0.5b dans .env)
ollama run qwen2.5:1.5b "Bonjour"  # test rapide, puis /bye

# 2. Projet
cd projet-fog
python -m venv .venv
.venv\Scripts\activate             # Linux : source .venv/bin/activate
pip install -r requirements/fog3.txt
python run.py fog3
```

Au démarrage, le journal doit afficher `Fog 3 prêt : Ollama … modèle qwen2.5:1.5b`.

### 6.6 PC d'Anis : Fog 2

```bash
cd projet-fog
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements/fog2.txt
python run.py fog2
```

Au démarrage : `Fog 2 prêt : base locale = N passages (chromadb) … synchro toutes les 15 min`.
La base locale est stockée dans `data/runtime/fog2/`.

### 6.7 PC de Yessine : Fog 1

```bash
cd projet-fog
python -m venv .venv
.venv\Scripts\activate
# Linux uniquement, pour éviter de télécharger torch avec CUDA (2 Go) :
#   pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements/fog1.txt
python run.py fog1
```

Le 1er lancement télécharge le modèle d'embedding (connexion Internet nécessaire). Ensuite :
**interface web : http://100.101.1.1:8001** (accessible depuis n'importe quel appareil du tailnet).

### 6.8 Ordre de démarrage et vérification

Ordre conseillé : **Cloud (4e PC) → Fog 3 → Fog 2 → Fog 1**. Puis, depuis n'importe quel PC :

```bash
python scripts/verifier_reseau.py
```

```
[OK]    Fog 1 (Yessine)  http://100.101.1.1:8001   {'cpu': 12.0, 'ram': 61.2}
[OK]    Fog 2 (Anis)     http://100.101.1.2:8002   {'base_locale': 10, ...}
[OK]    Fog 3 (Maryem)   http://100.101.1.3:8003   {'llm_disponible': True, ...}
[OK]    Cloud            http://100.101.1.4:8000   {'base_complete': 23, 'cle_llm': True, ...}
```

## 7. Charger les données

L'ingestion se lance **sur le PC de Yessine** (il a déjà le modèle d'embedding) :

```bash
pip install pypdf                     # si vous indexez des PDF
python scripts/ingest.py --dossier data/docs_local    --cible fog2
python scripts/ingest.py --dossier data/docs_cloud    --cible cloud
python scripts/ingest.py --dossier data/docs_partages --cible cloud --diffuser
python scripts/sync_maintenant.py     # sinon la synchro se fait toute seule toutes les 15 min
```

- `--cible fog2` : données propres aux Fogs (base locale d'Anis).
- `--cible cloud` : base complète.
- `--diffuser` : le document reste dans le Cloud **et** est recopié chez Fog 2 à la synchro suivante.
- Depuis un autre PC sans `sentence-transformers` : ajouter `--via-fog1` (Fog 1 calcule les embeddings).
- Remplacez le contenu de `data/` par vos propres documents (.txt, .md, .pdf).

> ⚠️ Toute la base doit être indexée avec le **même** `EMBED_MODEL` que Fog 1. Si vous changez de modèle, videz `data/runtime/` (Fog 2), le volume Docker du Cloud (`docker compose down -v`) et le cache de Fog 1, puis réindexez.

## 8. Tester et mesurer

```bash
python scripts/test_systeme.py                        # scénario : local, cache, cloud, requête longue…
python scripts/test_systeme.py --bench 40 --concurrence 4   # mini test de charge
```

Scénarios de démonstration :

| Pour montrer | Comment |
|---|---|
| Chemin `local` / `local_verifie` | « Qu'est-ce que le fog computing ? » |
| Chemin `cache` | reposer la même question |
| Chemin `cloud` | « Quelle est la différence entre IaaS, PaaS et SaaS ? » (document seulement dans le Cloud) |
| Requête complexe | coller un texte de plus de 300 mots |
| Réponse dégradée | arrêter le Cloud (`docker compose stop`) puis poser une question Cloud |
| Mode allégé | `FORCE_LIGHT=1` dans `.env` du PC de Maryem, relancer Fog 3 : `details.fog3.verif_llm = "sautée (mode allégé, surcharge)"` |
| Panne de Fog 3 | arrêter Fog 3 : les réponses du Cloud arrivent avec `validated=false` |

Indicateurs : `http://<Fog1>:8001/stats` (exemple de forme, les valeurs dépendent de vos machines) :

```json
{ "total": 40, "par_route": {"cache": 14, "local_verifie": 12, "cloud": 11, "local": 3},
  "taux_resolution_fog_pct": 72.5, "taux_cache_pct": 35.0, "taux_cloud_pct": 27.5,
  "taux_valide_pct": 95.0, "latence_moyenne_ms": 2140.3, "latence_p95_ms": 7480.0,
  "latence_moyenne_par_route_ms": {"cache": 38.1, "local_verifie": 3900.4, "cloud": 5200.7} }
```

État de tous les nœuds : `http://<Fog1>:8001/status`. Journal détaillé : `data/runtime/fog1/routes.jsonl`.

### Tableaux de bord en direct (Fog 2, Fog 3, Cloud)

Chaque nœud sert une page qui montre en direct ce qui s'y passe : état (CPU, RAM, mode allégé, taille de la base…), compteurs et chaque événement avec son détail. Les liens sont aussi en haut de l'interface de Fog 1.

| Nœud | Adresse | Ce qu'on y voit |
|---|---|---|
| Fog 2 | `http://<Fog2>:8002/` | chaque question : score de confiance, décision (local, local vérifié, Cloud, dégradé) et sa raison, passages trouvés, appel au Cloud, validation ; ingestions et synchros |
| Fog 3 | `http://<Fog3>:8003/` | chaque génération et validation : les 5 contrôles (format, langue, ancrage, pertinence, LLM), le motif d'un refus, le texte produit |
| Cloud | `http://<PC4>:8000/` | chaque question reçue : contexte local reçu, passages de la base complète, fusion, rédaction par le LLM ; ingestions et synchros |

Les pages se mettent à jour toutes les 2 secondes ; le journal garde les 300 derniers événements en mémoire (remis à zéro au redémarrage du service). Pour la démo, ouvrir chaque page sur l'écran de son PC : on voit la question passer d'un nœud à l'autre.

## 9. Réglages

Tous dans `.env` (relancer le service concerné après modification).

| Variable | Défaut | Rôle |
|---|---|---|
| `SEUIL_CACHE` | 0.92 | similarité minimale pour servir depuis le cache |
| `SEUIL_LOCAL` / `SEUIL_VERIFIE` | 0.75 / 0.55 | seuils du score de confiance de Fog 2 |
| `MAX_MOTS` | 300 | au-delà, Cloud assisté |
| `SEUIL_CHARGE` | 85 | % CPU ou RAM déclenchant le mode allégé |
| `SEUIL_ANCRAGE` | 0.45 | part minimale des mots de la réponse retrouvés dans les passages |
| `TIMEOUT_CLOUD` | 8 | secondes avant la réponse dégradée |
| `TOP_K` / `TOP_K_LIGHT` | 5 / 3 | passages cherchés (normal / allégé) |
| `SYNC_INTERVALLE_MIN` | 15 | période de synchro Fog 2 ← Cloud |
| `OLLAMA_MODEL` | qwen2.5:1.5b | LLM local de Fog 3 |
| `CLOUD_LLM_*` | Groq, `openai/gpt-oss-20b` | LLM complet du Cloud (`CLOUD_LLM_REASONING=low` garde les réponses rapides) |

**Score de confiance (Fog 2)** = 0,8 × similarité du meilleur passage + 0,2 × moyenne des 3 meilleurs.

**Calibrer les seuils :** avec ce modèle d'embedding, une question bien couverte par la base obtient souvent un score entre 0,55 et 0,75 (donc `local_verifie`). Pour ajuster, lancez :

```bash
python scripts/calibrer.py "Qu'est-ce que le fog computing ?" "Horaires de la salle de TP ?" "Capitale de l'Australie ?"
```

Prenez des questions dont la réponse est dans la base et d'autres hors base, puis placez `SEUIL_VERIFIE` entre les deux groupes.

## 10. Dépannage

| Symptôme | Cause probable / solution |
|---|---|
| `verifier_reseau.py` : ÉCHEC sur un nœud | service non lancé ; Tailscale déconnecté (`tailscale status`) ; pare-feu Windows (§ 6.3) ; mauvaise adresse dans `.env` |
| `401 Jeton API invalide` | `API_TOKEN` différent entre les machines : mettre exactement le même partout |
| Toujours la route `degrade` | le Cloud répond en plus de 8 s ou pas du tout : `curl http://<cloud>:8000/health`, `docker compose logs` |
| Route `cloud` avec `validated=false` | normal si la réponse ne s'appuie pas sur les passages (question hors base, réponse « (Hors base) ») ; voir `details.validation` |
| Fog 3 : réponses « extractives » (`via_llm=false`) | Ollama non lancé ou modèle absent : `ollama list`, `ollama pull qwen2.5:1.5b` |
| Fog 3 très lent | modèle trop gros pour le PC : passer à `qwen2.5:0.5b` |
| Fog 2 : « ChromaDB absent : base NumPy de repli » | `pip install -r requirements/fog2.txt` ; le repli NumPy fonctionne aussi pour une démo |
| `docker compose` : « cannot connect to the Docker daemon » | Docker Desktop n'est pas lancé : l'ouvrir et attendre « Engine running » |
| Erreur de dimension d'embedding | base indexée avec un autre modèle : voir l'encadré du § 7 |
| Les nouvelles données n'apparaissent pas chez Fog 2 | elles ne sont recopiées que si ingérées avec `--diffuser` ; forcer : `python scripts/sync_maintenant.py` |
