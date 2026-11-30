#!/usr/bin/env bash
# Deploy remoto via SSH, chamado pelo CD. Executa no servidor (em /opt/hospaudit):
#   1. baixa a imagem exata (por digest) que passou no CI;
#   2. roda as migrações com o usuário dono do schema;
#   3. sobe API e worker;
#   4. confere /health/ready; se falhar, volta para a imagem anterior.
#
# Migrações precisam ser compatíveis com a versão anterior (padrão expandir/contrair), porque o
# rollback automático troca só a imagem, não desfaz o schema.
set -euo pipefail

: "${IMAGE_REF:?IMAGE_REF (imagem@sha256:...) obrigatório}"
: "${DEPLOY_SSH_HOST:?}" "${DEPLOY_SSH_USER:?}" "${DEPLOY_SSH_KEY:?}" "${DEPLOY_SSH_KNOWN_HOSTS:?}"

if [[ ! "$IMAGE_REF" =~ ^[a-z0-9./_-]+@sha256:[0-9a-f]{64}$ ]]; then
  echo "IMAGE_REF inválido: $IMAGE_REF" >&2
  exit 1
fi

if [[ ! "$DEPLOY_SSH_HOST" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ || ! "$DEPLOY_SSH_USER" =~ ^[a-z_][a-z0-9_-]*$ ]]; then
  echo "DEPLOY_SSH_HOST/DEPLOY_SSH_USER inválidos" >&2
  exit 1
fi

workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT
umask 077
printf '%s\n' "$DEPLOY_SSH_KEY" > "$workdir/key"
printf '%s\n' "$DEPLOY_SSH_KNOWN_HOSTS" > "$workdir/known_hosts"

ssh -i "$workdir/key" \
    -o IdentitiesOnly=yes \
    -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$workdir/known_hosts" \
    -- "$DEPLOY_SSH_USER@$DEPLOY_SSH_HOST" \
    "IMAGE_REF='$IMAGE_REF' bash -s" <<'REMOTE'
set -euo pipefail
cd /opt/hospaudit
compose() { docker compose -f docker-compose.prod.yml --env-file .env "$@"; }

previous="$(cat .current_image 2>/dev/null || true)"
echo "Implantando $IMAGE_REF (anterior: ${previous:-nenhuma})"

export HOSPAUDIT_IMAGE="$IMAGE_REF"
compose pull api worker
compose run --rm migrate
compose up -d --remove-orphans api worker

healthy=false
for _ in $(seq 1 30); do
  if compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)" 2>/dev/null; then
    healthy=true
    break
  fi
  sleep 2
done

if [ "$healthy" != true ]; then
  echo "Health check falhou; revertendo." >&2
  if [ -n "$previous" ]; then
    export HOSPAUDIT_IMAGE="$previous"
    compose up -d api worker
  fi
  exit 1
fi

echo "$IMAGE_REF" > .current_image
docker image prune -f >/dev/null
echo "Deploy concluído."
REMOTE
