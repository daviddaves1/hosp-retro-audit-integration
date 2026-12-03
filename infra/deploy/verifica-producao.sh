#!/usr/bin/env bash
# Confere o caminho público da produção, de dentro do servidor:
#   gateway TLS (certificado da CA da operadora) → /health/ready
#   Keycloak pelo gateway → token do auditor1
#   API com esse token → fila do auditor (emissor, audiência e assinatura conferidos de verdade)
#   rota de sistema sem certificado de cliente → 403 no gateway
# Não imprime segredos nem tokens.
set -euo pipefail

cd "${DEST:-/opt/hospaudit}"
host="$(grep -E '^PUBLIC_HOST=' .env | cut -d= -f2-)"
porta="$(grep -E '^HTTPS_PORT=' .env | cut -d= -f2- || true)"
porta="${porta:-443}"
senha="$(grep -E '^AUDITOR1_PASSWORD=' .env.keycloak | cut -d= -f2-)"
base="https://$host"
# Conecta no próprio servidor, mas valida o certificado pelo nome público.
cliente=(curl -sS --cacert certs/ca.crt --connect-to "::127.0.0.1:$porta" --max-time 10)
status_http() { # imprime só o código HTTP (000 se não conectou)
  local codigo
  codigo="$("${cliente[@]}" -o /dev/null -w '%{http_code}' "$@" 2>/dev/null)" || true
  printf '%s' "${codigo:-000}"
}

falhas=0
confere() { # nome, esperado, obtido
  if [[ "$2" == "$3" ]]; then echo "OK    $1"; else echo "FALHA $1 (esperado $2, obtido $3)"; falhas=$((falhas + 1)); fi
}

codigo="$(status_http "$base/health/ready")"
confere "API no ar pelo gateway TLS" 200 "$codigo"

token=""
for _ in $(seq 1 60); do # o Keycloak leva até ~1 min para subir na primeira vez
  resposta="$("${cliente[@]}" -d grant_type=password -d client_id=hospaudit-cli -d username=auditor1 \
    --data-urlencode "password=$senha" "$base/realms/hospaudit/protocol/openid-connect/token" 2>/dev/null || true)"
  token="$(printf '%s' "$resposta" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("access_token",""))' 2>/dev/null || true)"
  [[ -n "$token" ]] && break
  sleep 3
done
confere "Keycloak emite token pelo gateway" sim "$([[ -n "$token" ]] && echo sim || echo não)"

if [[ -n "$token" ]]; then
  codigo="$(status_http -H "Authorization: Bearer $token" "$base/api/v1/audit/queue")"
  confere "API aceita o token do Keycloak (fila do auditor)" 200 "$codigo"
fi

codigo="$(status_http -X POST "$base/api/v1/accounts")"
confere "Rota de sistema sem certificado de cliente → 403" 403 "$codigo"

codigo="$(status_http "$base/metrics")"
confere "/metrics fora do gateway público → 404" 404 "$codigo"

if (( falhas > 0 )); then
  echo "$falhas verificação(ões) falharam." >&2
  exit 1
fi
echo "Produção conferida: gateway, Keycloak e API respondendo pelo endereço público."
