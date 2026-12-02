#!/usr/bin/env bash
# Sobe uma versão no servidor (roda em /opt/hospaudit, chamado pelo deploy.sh do CD):
#   1. baixa as imagens (a da aplicação por digest, a que passou no CI);
#   2. espera o banco, roda as migrações com o usuário dono do schema e a carga do catálogo;
#   3. sobe tudo o que os perfis ativos pedem (API, worker, gateway, Keycloak, observabilidade);
#   4. confere /health/ready; se falhar, volta API e worker para a imagem anterior;
#   5. confere o caminho público (gateway TLS + token do Keycloak + chamada autenticada).
#
# Migrações precisam ser compatíveis com a versão anterior (padrão expandir/contrair), porque o
# rollback automático troca só a imagem, não desfaz o schema.
#
#   IMAGE_REF=ghcr.io/dono/repo@sha256:... bash scripts/sobe-versao.sh
#   SEM_PULL=1 → usa uma imagem local (ensaio na própria máquina)
set -euo pipefail

: "${IMAGE_REF:?IMAGE_REF obrigatório}"
cd "${DEST:-/opt/hospaudit}"
compose() { docker compose -f docker-compose.prod.yml --env-file .env "$@"; }
perfil_ativo() { grep -Eq "^COMPOSE_PROFILES=([^#]*,)?$1(,|$)" .env; }

previous="$(cat .current_image 2>/dev/null || true)"
echo "Implantando $IMAGE_REF (anterior: ${previous:-nenhuma})"
export HOSPAUDIT_IMAGE="$IMAGE_REF"

if [[ "${SEM_PULL:-0}" != 1 ]]; then
  compose pull --quiet
fi
if perfil_ativo banco; then
  compose up -d --wait postgres
fi
compose run --rm migrate
compose run --rm seed
compose up -d --remove-orphans

healthy=false
for _ in $(seq 1 30); do
  if compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)" 2>/dev/null; then
    healthy=true
    break
  fi
  sleep 2
done

if [[ "$healthy" != true ]]; then
  echo "Health check falhou; revertendo." >&2
  compose logs --no-color --tail=80 api worker >&2 || true
  if [[ -n "$previous" ]]; then
    export HOSPAUDIT_IMAGE="$previous"
    compose up -d api worker
  fi
  exit 1
fi

echo "$IMAGE_REF" > .current_image
bash scripts/verifica-producao.sh
docker image prune -f > /dev/null
echo "Deploy concluído."
