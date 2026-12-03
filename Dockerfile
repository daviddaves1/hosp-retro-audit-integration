# syntax=docker/dockerfile:1.7
# Imagem única para API, worker, migrações e carga inicial (muda só o comando).

ARG PYTHON_IMAGE=python:3.13-slim-bookworm

FROM ${PYTHON_IMAGE} AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
# Só as dependências travadas pelo uv.lock (com hashes), e só como wheels prontas: --locked falha se o
# lock estiver desatualizado e --no-build proíbe compilar pacote a partir do código-fonte. O próprio
# projeto não é empacotado: o código entra direto em /app/src (ver PYTHONPATH no estágio final).
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-build --no-install-project

FROM ${PYTHON_IMAGE} AS runtime
LABEL org.opencontainers.image.title="hospaudit" \
      org.opencontainers.image.description="Pré-auditoria de contas hospitalares antes do XML TISS" \
      org.opencontainers.image.licenses="MIT"
# O pip (e o urllib3 que ele traz embutido) não é usado em execução: as dependências já estão no
# /opt/venv montado pelo uv. Removê-lo elimina CVEs da imagem base e reduz a superfície de ataque.
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
    && apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes pip setuptools wheel \
    && rm -rf /usr/local/lib/python3.*/ensurepip /root/.cache
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
COPY infra/seed ./seed
# PROMETHEUS_MULTIPROC_DIR: os processos do uvicorn (--workers) gravam as métricas em arquivos que a
# coleta soma. Fica no /tmp, que nos composes é tmpfs (vazio a cada início do contêiner).
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/src \
    PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOSPAUDIT_ENVIRONMENT=production
USER 10001:10001
EXPOSE 8000 9101
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2)"]
CMD ["uvicorn", "hospaudit.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--workers", "2"]
