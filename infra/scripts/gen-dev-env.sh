#!/usr/bin/env bash
# Gera infra/.env com senhas e chaves aleatórias para o ambiente local e para a subida efêmera do CI.
# Se o arquivo já existe, mantém os valores e só acrescenta as variáveis que faltarem (por exemplo,
# depois de uma versão nova acrescentar um serviço). O arquivo é ignorado pelo git.
set -euo pipefail

cd "$(dirname "$0")/.."
umask 077
touch .env
chmod 600 .env
# Garante quebra de linha no fim antes de acrescentar variáveis.
if [[ -s .env && -n "$(tail -c1 .env)" ]]; then echo >> .env; fi

senha() { openssl rand -hex 24; }
chave() { openssl rand -base64 32; } # 32 bytes em base64, como a aplicação exige

garante() {
  local nome="$1" valor="$2"
  if ! grep -q "^${nome}=" .env; then
    echo "${nome}=${valor}" >> .env
    echo "infra/.env: ${nome} gerada."
  fi
}

garante POSTGRES_PASSWORD "$(senha)"
garante OWNER_DB_PASSWORD "$(senha)"
garante APP_DB_PASSWORD "$(senha)"
garante KEYCLOAK_ADMIN_PASSWORD "$(senha)"
garante GRAFANA_ADMIN_PASSWORD "$(senha)"
garante PSEUDONYMIZATION_KEY "$(chave)"
garante ENCRYPTION_KEY "$(chave)"
garante AUDIT_CHAIN_KEY "$(chave)"
echo "infra/.env pronto."
