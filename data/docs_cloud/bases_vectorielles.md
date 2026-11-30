# Bases vectorielles et recherche par similarité

Une base vectorielle stocke des textes accompagnés de leur embedding, c'est-à-dire un vecteur de nombres qui représente le sens du texte. Deux textes de sens proche ont des embeddings proches.

La recherche par similarité fonctionne ainsi : la question est transformée en embedding avec le même modèle que celui utilisé pour indexer les documents, puis la base cherche les vecteurs les plus proches, généralement avec la similarité cosinus. Les passages correspondants sont renvoyés avec un score.

Pour aller vite sur de grandes bases, les bases vectorielles utilisent des index approximatifs comme HNSW, un graphe de voisinage qui permet de trouver les plus proches voisins sans comparer la question à tous les vecteurs.

ChromaDB est une base vectorielle open source simple à utiliser en Python. Elle peut fonctionner en mémoire ou de façon persistante sur disque, et accepte des embeddings calculés à l'extérieur.

Il est indispensable d'utiliser le même modèle d'embedding à l'indexation et à la recherche : des vecteurs produits par deux modèles différents ne sont pas comparables.
