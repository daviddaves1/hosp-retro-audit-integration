#!/bin/sh
# Banco e usuário próprios do Keycloak, separados do banco da aplicação (o Keycloak não enxerga as
# tabelas de contas, e a aplicação não enxerga as do Keycloak). Roda só na primeira inicialização.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v kc_pw="$KEYCLOAK_DB_PASSWORD" <<'SQL'
CREATE ROLE keycloak LOGIN PASSWORD :'kc_pw';
CREATE DATABASE keycloak OWNER keycloak;
REVOKE ALL ON DATABASE keycloak FROM PUBLIC;
SQL
