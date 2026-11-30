# Image du Cloud. Construire depuis la RACINE du projet :
#   docker build -f cloud/Dockerfile -t fog-cloud .
# ou plus simplement : cd cloud && docker compose up -d --build
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data

WORKDIR /app

COPY requirements/ ./requirements/
RUN pip install -r requirements/cloud.txt

COPY common/ ./common/
COPY cloud/ ./cloud/
COPY run.py ./

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1

CMD ["python", "run.py", "cloud", "--port", "8000"]
