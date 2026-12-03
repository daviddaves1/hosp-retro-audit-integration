#!/usr/bin/env bash
# Empacota (tar.gz na saída padrão) a configuração que vai para /opt/hospaudit no servidor.
# Usado pelo deploy do CD a cada versão e pelo preparo inicial: mudança de configuração também
# passa por PR e pipeline, sem editar arquivos no servidor à mão. Segredos (.env*) e certificados
# NÃO estão no pacote: são gerados no servidor e nunca saem de lá.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$tmp/keycloak" "$tmp/postgres" "$tmp/scripts" "$tmp/observability" "$tmp/nginx"
cp "$ROOT/infra/deploy/docker-compose.prod.yml" "$tmp/"
cp "$ROOT/infra/deploy/nginx.prod.conf" "$tmp/nginx/nginx.conf"
cp "$ROOT/infra/deploy/keycloak/realm-hospaudit.prod.json" "$tmp/keycloak/"
cp "$ROOT/infra/postgres/init-roles.sh" "$tmp/postgres/10-init-roles.sh"
cp "$ROOT/infra/deploy/postgres/20-keycloak-db.sh" "$tmp/postgres/"
cp -R "$ROOT/infra/observability/." "$tmp/observability/"
cp "$ROOT/infra/scripts/gen-dev-certs.sh" "$tmp/scripts/gen-certs.sh"
cp "$ROOT/infra/deploy/servidor-bootstrap.sh" "$ROOT/infra/deploy/sobe-versao.sh" \
   "$ROOT/infra/deploy/verifica-producao.sh" "$ROOT/infra/deploy/keycloak-web-client.sh" "$tmp/scripts/"

# Interface web: build do frontend (o CD roda "npm ci && npm run build" antes do deploy).
if [[ ! -f "$ROOT/frontend/dist/index.html" ]]; then
  echo "Sem o build da interface: rode 'cd frontend && npm ci && npm run build' antes." >&2
  exit 1
fi
cp -R "$ROOT/frontend/dist" "$tmp/web"

# Os contêineres (postgres, prometheus, grafana, gateway) leem estes arquivos com usuários próprios.
chmod -R a+rX,go-w "$tmp"
chmod 755 "$tmp"/scripts/*.sh "$tmp"/postgres/*.sh
tar czf - -C "$tmp" --owner=0 --group=0 .
