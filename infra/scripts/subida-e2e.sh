#!/usr/bin/env bash
# Sobe o ambiente completo (PostgreSQL, Keycloak, migração, catálogo de regras, API, worker e
# gateway mTLS) e roda o teste de ponta a ponta contra ele. É a "subida" efêmera do CI e também
# serve para conferir tudo na máquina local antes de abrir um PR.
#
#   uv sync && bash infra/scripts/subida-e2e.sh   # constrói a imagem, sobe, testa e derruba
#   NO_BUILD=1 ...   usa a imagem hospaudit:local já construída (o CI usa a mesma imagem varrida)
#   KEEP=1 ...       deixa o ambiente no ar no final (derrube com: docker compose -f infra/docker-compose.yml down -v)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
COMPOSE=(docker compose -f "$ROOT/infra/docker-compose.yml")

bash "$ROOT/infra/scripts/gen-dev-env.sh"
[[ -f "$ROOT/infra/certs/ca.crt" ]] || bash "$ROOT/infra/scripts/gen-dev-certs.sh"

finaliza() {
  local status=$?
  if [[ $status -ne 0 ]]; then
    echo "Falhou (código $status). Estado e logs dos serviços:"
    "${COMPOSE[@]}" ps -a || true
    "${COMPOSE[@]}" logs --no-color --tail=200 || true
  fi
  if [[ "${KEEP:-0}" != 1 ]]; then
    "${COMPOSE[@]}" down -v --remove-orphans || true
  fi
  exit $status
}
trap finaliza EXIT

if [[ "${NO_BUILD:-0}" == 1 ]]; then
  "${COMPOSE[@]}" up -d --no-build
else
  "${COMPOSE[@]}" up -d --build
fi

# Migração e catálogo rodam uma vez e saem: os dois precisam terminar com código 0.
for servico in migrate seed; do
  id="$("${COMPOSE[@]}" ps -aq "$servico")"
  codigo="$(timeout 300 docker wait "$id")"
  if [[ "$codigo" != 0 ]]; then
    echo "O serviço $servico terminou com código $codigo."
    exit 1
  fi
  echo "$servico concluído."
done

cd "$ROOT"
uv run --locked --no-build --no-sync python infra/scripts/e2e_smoke.py
