#!/usr/bin/env bash
# Gera uma CA, o certificado do gateway e os certificados de cliente.
# O CN do cliente precisa bater com a identidade do token (hospital_code ou client_id da operadora).
#
# Sem variáveis: CA de DESENVOLVIMENTO em infra/certs (no .gitignore), só para a máquina local.
# No servidor (scripts/servidor-bootstrap.sh) as variáveis definem a pasta e o nome do servidor:
#   CERTS_OUT=/opt/hospaudit/pki CERTS_SERVER_SAN="IP:3.85.10.20" CERTS_SERVER_CN=3.85.10.20 \
#   CERTS_CA_CN="HospAudit CA da operadora (demonstração)" bash gen-certs.sh
set -euo pipefail

OUT="${CERTS_OUT:-$(cd "$(dirname "$0")/.." && pwd)/certs}"
SERVER_SAN="${CERTS_SERVER_SAN:-DNS:localhost,IP:127.0.0.1}"
SERVER_CN="${CERTS_SERVER_CN:-localhost}"
CA_CN="${CERTS_CA_CN:-HospAudit Dev CA}"
mkdir -p "$OUT"
umask 077

# Extensões completas (keyUsage, identificadores de chave): clientes em modo estrito, como o
# Python 3.13+, recusam uma CA sem keyUsage.
openssl req -x509 -newkey rsa:3072 -sha256 -days 365 -nodes \
  -keyout "$OUT/ca.key" -out "$OUT/ca.crt" -subj "/CN=$CA_CN" \
  -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -addext "subjectKeyIdentifier=hash"

COMUM="basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer"

issue() {
  local name=$1 cn=$2 ext=$3
  openssl req -newkey rsa:3072 -sha256 -nodes -keyout "$OUT/$name.key" -out "$OUT/$name.csr" -subj "/CN=$cn"
  openssl x509 -req -sha256 -days 180 -in "$OUT/$name.csr" -CA "$OUT/ca.crt" -CAkey "$OUT/ca.key" \
    -CAcreateserial -out "$OUT/$name.crt" -extfile <(printf '%s' "$ext")
  rm -f "$OUT/$name.csr"
}

issue server "$SERVER_CN" "$COMUM
subjectAltName=$SERVER_SAN
extendedKeyUsage=serverAuth"
issue hosp-a HOSP-A "$COMUM
extendedKeyUsage=clientAuth"
issue hosp-b HOSP-B "$COMUM
extendedKeyUsage=clientAuth"
issue sgu sgu-integracao "$COMUM
extendedKeyUsage=clientAuth"

chmod 644 "$OUT"/*.crt
echo "Certificados gerados em $OUT (CA, servidor, HOSP-A, HOSP-B, sgu-integracao)."
