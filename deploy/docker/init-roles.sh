#!/bin/sh
set -eu
runtime_password="$(cat /run/secrets/runtime_password)"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v runtime_password="$runtime_password" <<'SQL'
CREATE ROLE lantern_runtime LOGIN PASSWORD :'runtime_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
unset runtime_password
