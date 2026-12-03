#!/bin/sh
# Cria os papéis com privilégio mínimo:
#   hospaudit_owner → dono do schema, usado SÓ pelas migrações;
#   hospaudit_app   → usado pela API/worker: só DML, e sem UPDATE/DELETE na trilha (ver migração 0002).
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v owner_pw="$OWNER_DB_PASSWORD" -v app_pw="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE hospaudit_owner LOGIN PASSWORD :'owner_pw';
CREATE ROLE hospaudit_app LOGIN PASSWORD :'app_pw';
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO hospaudit_owner;
GRANT USAGE ON SCHEMA public TO hospaudit_app;
ALTER DEFAULT PRIVILEGES FOR ROLE hospaudit_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO hospaudit_app;
ALTER DEFAULT PRIVILEGES FOR ROLE hospaudit_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO hospaudit_app;
SQL
