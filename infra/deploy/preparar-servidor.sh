#!/usr/bin/env bash
# Prepara o servidor de produção a partir da sua máquina (WSL), uma única vez:
#
#   bash infra/deploy/preparar-servidor.sh ubuntu@3.85.10.20 ~/.ssh/hospaudit-deploy.pem
#
# Antes: o build da interface (cd frontend && npm ci && npm run build), que vai no pacote.
# Envia a configuração para /opt/hospaudit, instala o Docker, gera segredos e certificados no
# próprio servidor e, no fim, mostra os valores dos secrets que o GitHub precisa.
set -euo pipefail

destino="${1:?uso: preparar-servidor.sh usuario@ip chave.pem}"
chave="${2:?uso: preparar-servidor.sh usuario@ip chave.pem}"
host="${destino#*@}"
usuario="${destino%@*}"
if [[ ! "$host" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ || ! "$usuario" =~ ^[a-z_][a-z0-9_-]*$ ]]; then
  echo "destino inválido: $destino" >&2
  exit 1
fi

if [[ ! -f "$(dirname "$0")/../../frontend/dist/index.html" ]]; then
  echo "Falta o build da interface web: rode antes 'cd frontend && npm ci && npm run build'." >&2
  exit 1
fi

ssh_srv=(ssh -i "$chave" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -- "$destino")

echo "1/3 Enviando a configuração..."
# shellcheck disable=SC2016 # o $(id ...) é expandido no servidor, de propósito
bash "$(dirname "$0")/pacote.sh" | "${ssh_srv[@]}" \
  'sudo mkdir -p /opt/hospaudit && sudo chown "$(id -u):$(id -g)" /opt/hospaudit && chmod 700 /opt/hospaudit && tar xzpf - --no-same-owner -C /opt/hospaudit'

echo "2/3 Preparando o servidor (Docker, swap, segredos, certificados)..."
"${ssh_srv[@]}" "bash /opt/hospaudit/scripts/servidor-bootstrap.sh '$host'"

echo "3/3 Valores para o GitHub (Settings → Environments → production → Environment secrets):"
echo
echo "  DEPLOY_SSH_HOST         = $host"
echo "  DEPLOY_SSH_USER         = $usuario"
echo "  DEPLOY_SSH_KEY          = o conteúdo inteiro de $chave (de -----BEGIN até -----END)"
echo "  DEPLOY_SSH_KNOWN_HOSTS  = a linha abaixo:"
ssh-keyscan -t ed25519 "$host" 2> /dev/null | sed 's/^/    /'
echo
echo "E em Settings → Secrets and variables → Actions → Variables:"
echo "  PRODUCTION_DEPLOY_ENABLED = true"
echo "  PRODUCTION_URL            = https://$host"
