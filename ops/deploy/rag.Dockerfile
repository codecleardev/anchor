# syntax=docker/dockerfile:1
# Python-only image for Anchor's /rag release endpoint.
# The Rails Dockerfile at the repository root is not changed; build this file
# from the repository root with:
#   docker build -f ops/deploy/rag.Dockerfile --target rag_service -t anchor-rag .
FROM docker.io/library/python:3.12-slim AS rag_service
WORKDIR /srv/anchor
ENV PYTHONPATH=/srv/anchor \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ANCHOR_LLM_PROVIDER=offline

# Same pinned requirements the tests ran with.
COPY anchor_ai/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Only the Python service, its evaluation data and the two config files it reads:
# no Rails code and no config/master.key.
COPY anchor_ai ./anchor_ai
COPY eval ./eval
COPY config/models.json config/retrieval.yml ./config/

USER 1000:1000
EXPOSE 8080
# 0.0.0.0, not 127.0.0.1: Fly's proxy and health checks connect from outside the container.
CMD ["python", "-m", "uvicorn", "anchor_ai.app:app", "--host", "0.0.0.0", "--port", "8080"]
