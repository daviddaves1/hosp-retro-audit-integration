#!/usr/bin/env bash
# Ensaio da produção na sua máquina, antes de mexer na AWS: sobe o compose de PRODUÇÃO (Keycloak em
# modo produção com banco PostgreSQL, realm sem segredos no repositório, gateway com a CA gerada)
# usando a imagem local, roda os mesmos passos do deploy e confere o caminho público.
# Antes: o build da interface (cd frontend && npm ci && npm run build), que vai no pacote.
#
#   bash infra/deploy/ensaio-local.sh            # sobe, confere e deixa no ar
#   bash infra/deploy/ensaio-local.sh derrubar   # derruba e apaga os dados do ensaio
#
# Fica em ~/hospaudit-ensaio, com projeto "hospaudit-ensaio" e gateway em https://localhost:9443,
# sem conflito com o ambiente de desenvolvimento.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export DEST="${DEST:-$HOME/hospaudit-ensaio}"
compose() { docker compose -f "$DEST/docker-compose.prod.yml" --env-file "$DEST/.env" "$@"; }

if [[ "${1:-}" == derrubar ]]; then
  HOSPAUDIT_IMAGE=hospaudit:local compose down -v --remove-orphans
  rm -rf "$DEST"
  echo "Ensaio removido."
  exit 0
fi

if [[ ! -f "$(dirname "$0")/../../frontend/dist/index.html" ]]; then
  echo "Falta o build da interface web: rode antes 'cd frontend && npm ci && npm run build'." >&2
  exit 1
fi
mkdir -p "$DEST"
chmod 700 "$DEST"
bash "$ROOT/infra/deploy/pacote.sh" | tar xzpf - --no-same-owner -C "$DEST"
docker build -q -t hospaudit:local "$ROOT" > /dev/null
SO_CONFIGURA=1 HTTPS_PORT=9443 bash "$DEST/scripts/servidor-bootstrap.sh" localhost
SEM_PULL=1 IMAGE_REF=hospaudit:local bash "$DEST/scripts/sobe-versao.sh"
echo "Ensaio no ar em https://localhost:9443 (CA em $DEST/certs/ca.crt). Para derrubar: bash infra/deploy/ensaio-local.sh derrubar"
