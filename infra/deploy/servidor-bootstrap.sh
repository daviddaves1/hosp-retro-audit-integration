#!/usr/bin/env bash
# Prepara o servidor de produção UMA vez (Ubuntu 24.04): Docker, swap, segredos e certificados.
# Roda no servidor, dentro da pasta enviada por preparar-servidor.sh. Pode rodar de novo: o que já
# existe é mantido (senhas e chaves NUNCA são regeneradas por cima — perder a chave de criptografia
# é perder os anexos).
#
#   bash /opt/hospaudit/scripts/servidor-bootstrap.sh <ip-ou-dns-público>
#
# Variáveis opcionais: DEST (pasta, padrão /opt/hospaudit), HTTPS_PORT (padrão 443),
# SO_CONFIGURA=1 (não instala nada no sistema; usado pelo ensaio local).
set -euo pipefail

PUBLIC_HOST="${1:?uso: servidor-bootstrap.sh <ip-ou-dns-público>}"
if [[ ! "$PUBLIC_HOST" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]; then
  echo "endereço público inválido: $PUBLIC_HOST" >&2
  exit 1
fi
DEST="${DEST:-/opt/hospaudit}"
cd "$DEST"

instala_docker() {
  # Repositório oficial do Docker para Ubuntu (docs.docker.com/engine/install/ubuntu).
  sudo apt-get update -q
  sudo apt-get install -y -q ca-certificates curl openssl
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  # shellcheck disable=SC1091
  codename="$(. /etc/os-release && echo "$VERSION_CODENAME")"
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codename stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
  sudo apt-get update -q
  sudo apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  sudo usermod -aG docker "$USER" # vale a partir do próximo login (o deploy entra de novo por SSH)
  sudo systemctl enable --now docker # volta sozinho quando a máquina é religada
}

if [[ "${SO_CONFIGURA:-0}" != 1 ]]; then
  command -v docker > /dev/null || instala_docker
  # 2 GB de swap: folga para o Keycloak subir numa máquina de 4 GB.
  if ! swapon --show | grep -q .; then
    sudo fallocate -l 2G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile > /dev/null
    sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab > /dev/null
  fi
fi

umask 077
senha() { openssl rand -hex 24; }  # só [0-9a-f]: segura dentro de URL de banco
chave() { openssl rand -base64 32; } # 32 bytes em base64, como a aplicação exige

if [[ -f .env.postgres ]]; then
  echo "Segredos já existem em $DEST; mantidos."
else
  pg_admin="$(senha)" owner="$(senha)" app="$(senha)" kc_db="$(senha)"
  perfis="banco,idp,observabilidade"
  [[ "${SO_CONFIGURA:-0}" == 1 ]] && perfis="banco,idp" # ensaio: sem portas 9090/3000 na máquina local

  cat > .env.postgres <<ENV
POSTGRES_PASSWORD=$pg_admin
OWNER_DB_PASSWORD=$owner
APP_DB_PASSWORD=$app
KEYCLOAK_DB_PASSWORD=$kc_db
ENV
  cat > .env <<ENV
# Perfis do compose: tire "banco" ou "idp" ao trocar por serviço gerenciado (e troque as URLs abaixo).
COMPOSE_PROFILES=$perfis
PUBLIC_HOST=$PUBLIC_HOST
HTTPS_PORT=${HTTPS_PORT:-443}
HOSPAUDIT_ENVIRONMENT=production
HOSPAUDIT_DATABASE_URL=postgresql+psycopg://hospaudit_app:$app@postgres:5432/hospaudit
HOSPAUDIT_OIDC_ISSUER=https://$PUBLIC_HOST/realms/hospaudit
HOSPAUDIT_OIDC_JWKS_URL=http://keycloak:8080/realms/hospaudit/protocol/openid-connect/certs
HOSPAUDIT_OIDC_AUDIENCE=hospaudit-api
HOSPAUDIT_PSEUDONYMIZATION_KEY=$(chave)
HOSPAUDIT_ENCRYPTION_KEY=$(chave)
HOSPAUDIT_ENCRYPTION_KEY_ID=k1
HOSPAUDIT_AUDIT_CHAIN_KEY=$(chave)
ENV
  [[ "${SO_CONFIGURA:-0}" == 1 ]] && echo "COMPOSE_PROJECT_NAME=hospaudit-ensaio" >> .env
  cat > .env.migrate <<ENV
HOSPAUDIT_MIGRATION_DATABASE_URL=postgresql+psycopg://hospaudit_owner:$owner@postgres:5432/hospaudit
ENV
  cat > .env.keycloak <<ENV
KC_DB_PASSWORD=$kc_db
KC_BOOTSTRAP_ADMIN_PASSWORD=$(senha)
HOSPITAL_A_CLIENT_SECRET=$(senha)
HOSPITAL_B_CLIENT_SECRET=$(senha)
SGU_CLIENT_SECRET=$(senha)
AUDITOR1_PASSWORD=$(senha)
AUDITOR2_PASSWORD=$(senha)
GESTOR1_PASSWORD=$(senha)
FATURISTA1_PASSWORD=$(senha)
ENV
  cat > .env.grafana <<ENV
GF_SECURITY_ADMIN_PASSWORD=$(senha)
ENV
  echo "Segredos gerados em $DEST/.env* (permissão 600). Guarde uma cópia das chaves HOSPAUDIT_* num cofre."
fi

if [[ -f certs/server.crt ]]; then
  echo "Certificados já existem; mantidos."
else
  if [[ "$PUBLIC_HOST" =~ ^[0-9.]+$ ]]; then san="IP:$PUBLIC_HOST"; else san="DNS:$PUBLIC_HOST"; fi
  CERTS_OUT="$DEST/pki" CERTS_SERVER_SAN="$san,IP:127.0.0.1" CERTS_SERVER_CN="$PUBLIC_HOST" \
    CERTS_CA_CN="HospAudit CA da operadora (demonstracao)" bash scripts/gen-certs.sh > /dev/null 2>&1
  # O gateway só recebe o que usa; a chave da CA e os certificados de cliente ficam em pki/.
  mkdir -p certs
  cp pki/server.crt pki/server.key pki/ca.crt certs/
  chmod 644 certs/*.crt
  echo "Certificados gerados: servidor em $DEST/certs, CA e clientes (HOSP-A, HOSP-B, sgu) em $DEST/pki."
fi

echo "Servidor pronto. O próximo deploy do CD (tag X.Y.Z aprovada) sobe a aplicação."
