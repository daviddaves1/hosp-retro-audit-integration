#!/usr/bin/env bash
# Gera infra/.env com senhas e chaves aleatórias para o ambiente local e para a subida efêmera do CI.
# Não sobrescreve um .env existente. O arquivo é ignorado pelo git.
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ -f .env ]]; then
  echo "infra/.env já existe; mantido como está."
  exit 0
fi

umask 077
senha() { openssl rand -hex 24; }
chave() { openssl rand -base64 32; } # 32 bytes em base64, como a aplicação exige

cat > .env <<ENV
POSTGRES_PASSWORD=$(senha)
OWNER_DB_PASSWORD=$(senha)
APP_DB_PASSWORD=$(senha)
KEYCLOAK_ADMIN_PASSWORD=$(senha)

PSEUDONYMIZATION_KEY=$(chave)
ENCRYPTION_KEY=$(chave)
AUDIT_CHAIN_KEY=$(chave)
ENV
echo "infra/.env gerado com valores aleatórios."
