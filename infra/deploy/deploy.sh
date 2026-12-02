#!/usr/bin/env bash
# Deploy remoto via SSH, chamado pelo CD (job "Deploy em produção", depois da aprovação manual):
#   1. envia a configuração do repositório (pacote.sh) para /opt/hospaudit, sem tocar nos segredos;
#   2. autentica o servidor no GHCR só durante o deploy (token temporário do próprio workflow);
#   3. roda scripts/sobe-versao.sh no servidor: migração, subida, health check, rollback e conferência.
# O servidor precisa ter sido preparado uma vez com infra/deploy/preparar-servidor.sh.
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

remoto() {
  ssh -i "$workdir/key" \
      -o IdentitiesOnly=yes \
      -o StrictHostKeyChecking=yes \
      -o UserKnownHostsFile="$workdir/known_hosts" \
      -- "$DEPLOY_SSH_USER@$DEPLOY_SSH_HOST" "$@"
}

echo "Enviando a configuração para /opt/hospaudit..."
bash "$(dirname "$0")/pacote.sh" | remoto "test -f /opt/hospaudit/.env && tar xzpf - --no-same-owner -C /opt/hospaudit"

logado=false
if [[ -n "${GHCR_TOKEN:-}" ]]; then
  if [[ ! "${GHCR_USER:-}" =~ ^[A-Za-z0-9-]+$ ]]; then
    echo "GHCR_USER inválido" >&2
    exit 1
  fi
  # O token vai pela entrada padrão (não aparece em linha de comando nem em log) e expira com o job.
  printf '%s' "$GHCR_TOKEN" | remoto "docker login ghcr.io -u '$GHCR_USER' --password-stdin > /dev/null"
  logado=true
fi

status=0
remoto "IMAGE_REF='$IMAGE_REF' bash /opt/hospaudit/scripts/sobe-versao.sh" || status=$?
if [[ "$logado" == true ]]; then
  remoto "docker logout ghcr.io > /dev/null" || true
fi
exit "$status"
