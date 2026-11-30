"""Lanceur unique des services.

    python run.py fog1      # PC de Yessine  (port 8001)
    python run.py fog2      # PC d'Anis      (port 8002)
    python run.py fog3      # PC de Maryem   (port 8003)
    python run.py cloud     # 4e PC (Cloud)  (port 8000, ou via Docker : cloud/docker-compose.yml)

Options : --port N  --host 0.0.0.0
À lancer depuis la racine du projet, avec le fichier .env rempli.
"""
import argparse

import uvicorn

from common import config

SERVICES = {
    "fog1": ("fog1.app:app", config.PORT_FOG1),
    "fog2": ("fog2.app:app", config.PORT_FOG2),
    "fog3": ("fog3.app:app", config.PORT_FOG3),
    "cloud": ("cloud.app:app", config.PORT_CLOUD),
}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Lance un service du système Fog.")
    p.add_argument("service", choices=SERVICES)
    p.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = accessible depuis les autres PC")
    p.add_argument("--port", type=int)
    a = p.parse_args()
    module, port = SERVICES[a.service]
    uvicorn.run(module, host=a.host, port=a.port or port, log_level="info")
