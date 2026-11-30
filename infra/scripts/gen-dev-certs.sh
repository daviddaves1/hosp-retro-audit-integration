#!/usr/bin/env bash
# Gera uma CA de DESENVOLVIMENTO, o certificado do gateway e os certificados de cliente.
# O CN do cliente precisa bater com a identidade do token (hospital_code ou client_id da operadora).
# Nunca use estes certificados fora da máquina local; a pasta certs/ está no .gitignore.
set -euo pipefail

cd "$(dirname "$0")/.."
OUT=certs
mkdir -p "$OUT"
umask 077

# Extensões completas (keyUsage, identificadores de chave): clientes em modo estrito, como o
# Python 3.13+, recusam uma CA sem keyUsage.
openssl req -x509 -newkey rsa:3072 -sha256 -days 365 -nodes \
  -keyout "$OUT/ca.key" -out "$OUT/ca.crt" -subj "/CN=HospAudit Dev CA" \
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

issue server localhost "$COMUM
subjectAltName=DNS:localhost,IP:127.0.0.1
extendedKeyUsage=serverAuth"
issue hosp-a HOSP-A "$COMUM
extendedKeyUsage=clientAuth"
issue hosp-b HOSP-B "$COMUM
extendedKeyUsage=clientAuth"
issue sgu sgu-integracao "$COMUM
extendedKeyUsage=clientAuth"

chmod 644 "$OUT"/*.crt
echo "Certificados gerados em infra/$OUT (CA, servidor, HOSP-A, HOSP-B, sgu-integracao)."
