#!/usr/bin/env bash
# Cria (ou atualiza) no Keycloak de produção que JÁ ESTÁ NO AR o client da interface web e o usuário
# faturista1. Servidores novos já recebem os dois do realm-hospaudit.prod.json; num servidor antigo o
# --import-realm ignora o realm que já existe, por isso este script, rodado uma vez com kcadm.sh
# dentro do contêiner do Keycloak.
#
# Uso, no servidor (o deploy coloca este arquivo em /opt/hospaudit/scripts/):
#   cd /opt/hospaudit && sudo bash scripts/keycloak-web-client.sh
#
# - client hospaudit-web: público, Authorization Code + PKCE S256, redirect https://${PUBLIC_HOST}/*,
#   audiência hospaudit-api e claim hospital_code; só os papéis AUDITOR, GESTOR e HOSPITAL no token;
# - perfil de usuário: atributo hospital_code (só o admin vê e edita);
# - usuário faturista1: papel HOSPITAL, hospital_code HOSP-A, senha aleatória guardada em
#   /opt/hospaudit/.env.keycloak (FATURISTA1_PASSWORD, permissão 600).
#
# Pode rodar de novo: reaproveita a senha já guardada e só atualiza o que existe. Não imprime segredos:
# a senha do admin é lida dentro do contêiner e a do faturista1 vai pela entrada padrão.
set -euo pipefail

DEST="${DEST:-/opt/hospaudit}"
cd "$DEST"
test -f .env && test -f .env.keycloak || { echo "Rode no servidor, em $DEST (faltam .env/.env.keycloak)." >&2; exit 1; }
command -v python3 > /dev/null || { echo "python3 é necessário para editar o perfil de usuário." >&2; exit 1; }

PUBLIC_HOST="$(grep -E '^PUBLIC_HOST=' .env | tail -1 | cut -d= -f2-)"
if [[ ! "$PUBLIC_HOST" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*(:[0-9]+)?$ ]]; then
  echo "PUBLIC_HOST ausente ou inválido no .env" >&2
  exit 1
fi

# O compose exige HOSPAUDIT_IMAGE (o deploy a define na hora e a grava em .current_image). Aqui só se
# usa o "exec" no Keycloak, que não depende dela, mas o compose interpola o arquivo inteiro.
HOSPAUDIT_IMAGE="${HOSPAUDIT_IMAGE:-$(cat .current_image 2> /dev/null || true)}"
export HOSPAUDIT_IMAGE="${HOSPAUDIT_IMAGE:-nao-usada-pelo-keycloak}"
compose() { docker compose -f docker-compose.prod.yml --env-file .env "$@"; }
CFG=/tmp/kcadm-hospaudit.config
kc() { compose exec -T keycloak /opt/keycloak/bin/kcadm.sh "$@" --config "$CFG"; }
trap 'compose exec -T keycloak rm -f "$CFG" > /dev/null 2>&1 || true' EXIT

# 1. Senha do faturista1: reaproveita a guardada; senão gera e guarda (mesmo formato do bootstrap).
if ! grep -qE '^FATURISTA1_PASSWORD=.+' .env.keycloak; then
  (umask 077; printf 'FATURISTA1_PASSWORD=%s\n' "$(openssl rand -hex 24)" >> .env.keycloak)
  chmod 600 .env.keycloak
  echo "Senha nova do faturista1 guardada em $DEST/.env.keycloak (FATURISTA1_PASSWORD)."
fi
SENHA="$(grep -E '^FATURISTA1_PASSWORD=' .env.keycloak | tail -1 | cut -d= -f2-)"

# 2. Login do admin no realm master (a senha não sai do contêiner).
compose exec -T keycloak bash -c \
  '/opt/keycloak/bin/kcadm.sh config credentials --config '"$CFG"' --server http://localhost:8080 \
     --realm master --user "${KC_BOOTSTRAP_ADMIN_USERNAME:-admin}" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD"' \
  > /dev/null
echo "Admin autenticado no Keycloak."

# 3. Perfil de usuário com o atributo hospital_code (sem ele o Keycloak 26 descarta o atributo).
kc get users/profile -r hospaudit | python3 -c '
import json, sys
perfil = json.load(sys.stdin)
if not any(a.get("name") == "hospital_code" for a in perfil.get("attributes", [])):
    perfil["attributes"].append({
        "name": "hospital_code",
        "displayName": "Código do prestador",
        "validations": {"pattern": {"pattern": "^[0-9A-Za-z._-]{1,64}$",
                                    "error-message": "código do prestador inválido"}},
        "permissions": {"view": ["admin"], "edit": ["admin"]},
        "multivalued": False,
    })
json.dump(perfil, sys.stdout)
' | kc update users/profile -r hospaudit -f - > /dev/null
echo "Perfil de usuário com hospital_code."

# 4. Client hospaudit-web.
H="https://$PUBLIC_HOST"
CLIENT=$(cat <<JSON
{
  "clientId": "hospaudit-web",
  "name": "Interface web (auditor, gestor e faturista)",
  "description": "SPA: Authorization Code + PKCE S256, client público, token só em memória",
  "enabled": true,
  "protocol": "openid-connect",
  "publicClient": true,
  "standardFlowEnabled": true,
  "implicitFlowEnabled": false,
  "directAccessGrantsEnabled": false,
  "serviceAccountsEnabled": false,
  "consentRequired": false,
  "frontchannelLogout": true,
  "fullScopeAllowed": false,
  "rootUrl": "$H",
  "redirectUris": ["$H/*"],
  "webOrigins": ["$H"],
  "attributes": {
    "pkce.code.challenge.method": "S256",
    "post.logout.redirect.uris": "$H/*",
    "oauth2.device.authorization.grant.enabled": "false",
    "oidc.ciba.grant.enabled": "false"
  },
  "protocolMappers": [
    {
      "name": "audience-hospaudit-api",
      "protocol": "openid-connect",
      "protocolMapper": "oidc-audience-mapper",
      "config": {
        "included.custom.audience": "hospaudit-api",
        "access.token.claim": "true",
        "id.token.claim": "false",
        "introspection.token.claim": "true"
      }
    },
    {
      "name": "hospital-code",
      "protocol": "openid-connect",
      "protocolMapper": "oidc-usermodel-attribute-mapper",
      "config": {
        "user.attribute": "hospital_code",
        "claim.name": "hospital_code",
        "jsonType.label": "String",
        "multivalued": "false",
        "access.token.claim": "true",
        "id.token.claim": "false",
        "userinfo.token.claim": "false",
        "introspection.token.claim": "true"
      }
    }
  ]
}
JSON
)
id_de() { kc get "$1" -r hospaudit -q "$2" -q exact=true --fields id --format csv --noquotes | tr -d '\r' | head -1; }
CID="$(id_de clients clientId=hospaudit-web)"
if [[ -z "$CID" ]]; then
  printf '%s' "$CLIENT" | kc create clients -r hospaudit -f - > /dev/null
  CID="$(id_de clients clientId=hospaudit-web)"
  echo "Client hospaudit-web criado."
else
  printf '%s' "$CLIENT" | kc update "clients/$CID" -r hospaudit -f - > /dev/null
  echo "Client hospaudit-web já existia: redirect e opções atualizados."
fi
[[ -n "$CID" ]] || { echo "Não foi possível obter o id do client hospaudit-web." >&2; exit 1; }

# Só os papéis de pessoas no token (fullScopeAllowed=false, como no realm de desenvolvimento).
papeis=()
for papel in AUDITOR GESTOR HOSPITAL; do
  rid="$(kc get "roles/$papel" -r hospaudit --fields id --format csv --noquotes | tr -d '\r' | head -1)"
  papeis+=("{\"id\":\"$rid\",\"name\":\"$papel\"}")
done
printf '[%s]' "$(IFS=,; echo "${papeis[*]}")" \
  | kc create "clients/$CID/scope-mappings/realm" -r hospaudit -f - > /dev/null
echo "Escopo do client: AUDITOR, GESTOR e HOSPITAL."

# 5. Usuário faturista1 (hospital HOSP-A).
USUARIO='{"username":"faturista1","enabled":true,"emailVerified":true,"firstName":"Faturista","lastName":"Um","email":"faturista1@hospaudit.local","attributes":{"hospital_code":["HOSP-A"]}}'
UID_F="$(id_de users username=faturista1)"
if [[ -z "$UID_F" ]]; then
  printf '%s' "$USUARIO" | kc create users -r hospaudit -f - > /dev/null
  UID_F="$(id_de users username=faturista1)"
  echo "Usuário faturista1 criado."
else
  printf '%s' "$USUARIO" | kc update "users/$UID_F" -r hospaudit -f - > /dev/null
  echo "Usuário faturista1 já existia: dados atualizados."
fi
[[ -n "$UID_F" ]] || { echo "Não foi possível obter o id do faturista1." >&2; exit 1; }
kc add-roles -r hospaudit --uusername faturista1 --rolename HOSPITAL > /dev/null
printf '{"type":"password","value":"%s","temporary":false}' "$SENHA" \
  | kc update "users/$UID_F/reset-password" -r hospaudit -f - > /dev/null
echo "faturista1: papel HOSPITAL, hospital_code HOSP-A, senha do .env.keycloak (FATURISTA1_PASSWORD)."
echo "Pronto. Interface: $H/"
