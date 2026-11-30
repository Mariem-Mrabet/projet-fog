# La génération augmentée par récupération (RAG)

La génération augmentée par récupération, ou RAG (Retrieval-Augmented Generation), combine une recherche documentaire et un grand modèle de langage. Au lieu de répondre uniquement avec ce qu'il a appris, le modèle reçoit des passages pertinents extraits d'une base et rédige sa réponse à partir de ces passages.

Le RAG réduit les hallucinations, car la réponse est ancrée dans des documents vérifiables. Il permet aussi de mettre à jour les connaissances du système sans réentraîner le modèle : il suffit d'ajouter des documents dans la base.

Un pipeline RAG classique comprend quatre étapes : le découpage des documents en passages, le calcul des embeddings et leur stockage dans une base vectorielle, la recherche des passages les plus proches de la question, puis la génération de la réponse par le LLM avec ces passages dans le prompt.

La qualité d'un système RAG dépend fortement de la taille des passages, du modèle d'embedding, du nombre de passages fournis au modèle et des contrôles appliqués à la réponse, par exemple la vérification que chaque affirmation est appuyée par un passage.
