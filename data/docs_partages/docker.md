# Docker et les conteneurs

Docker est un outil qui permet d'empaqueter une application avec toutes ses dépendances dans une image. Une image lancée devient un conteneur, un processus isolé qui fonctionne de la même façon sur n'importe quelle machine disposant de Docker.

Un conteneur est plus léger qu'une machine virtuelle, car il partage le noyau du système hôte au lieu d'embarquer un système d'exploitation complet. Il démarre en quelques secondes et consomme peu de mémoire.

Le fichier Dockerfile décrit la construction de l'image : image de base, copie du code, installation des dépendances et commande de démarrage. Docker Compose permet de décrire un ou plusieurs services dans un fichier docker-compose.yml et de les lancer avec la commande docker compose up.

Les volumes Docker conservent les données en dehors du conteneur : si le conteneur est recréé, les données du volume, par exemple une base ChromaDB, sont conservées.
