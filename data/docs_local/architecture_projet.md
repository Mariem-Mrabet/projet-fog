# Architecture du projet Fog RAG

Le projet répond à des questions à partir d'une base documentaire en combinant trois nœuds fog sur un réseau local Tailscale et un service cloud.

Fog 1, géré par Yessine, est le point d'entrée. Il reçoit toutes les questions, calcule l'embedding de la question une seule fois, vérifie le cache sémantique, évalue la complexité de la requête et la charge, renvoie la réponse à l'utilisateur et journalise la route suivie. Fog 1 ne communique qu'avec Fog 2.

Fog 2, géré par Anis, effectue la recherche locale dans sa base ChromaDB et calcule un score de confiance. Selon ce score, il choisit entre une réponse locale produite par Fog 3 et un appel au Cloud. Lorsqu'il appelle le Cloud, il envoie aussi ses passages locaux comme contexte. Fog 2 synchronise sa base avec le Cloud toutes les 15 minutes.

Fog 3, géré par Maryem, héberge le LLM local. Il génère la réponse locale ou valide la réponse du Cloud en vérifiant qu'elle s'appuie sur les passages, qu'elle a un format correct et qu'elle est dans la langue de la question.

Le Cloud complète le système avec la base complète ChromaDB et un LLM complet pour les cas difficiles. Il n'est jamais appelé seul : sa réponse est toujours validée par Fog 3.

Les seuils de routage sont les suivants : cache si la similarité atteint 0,92 ; chemin local si le score atteint 0,75 ; chemin local vérifié entre 0,55 et 0,75 ; Cloud assisté si le score est inférieur à 0,55, si la requête dépasse 300 mots ou si la vérification échoue. Si un Fog dépasse 85 % de CPU ou de RAM, il exécute une version allégée de sa tâche. Si le Cloud ne répond pas en 8 secondes, Fog 3 construit une réponse dégradée à partir des passages locaux.
