#!/bin/sh
# Runs once, on an empty data directory, as the superuser (the postgres
# image's /docker-entrypoint-initdb.d). The app's role owns its database (and
# so its public schema, which a restore empties and refills); the app never
# holds the superuser password. Used by Kubernetes (ConfigMap postgres-init)
# and Docker Compose alike.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -v app_pw="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE finances LOGIN PASSWORD :'app_pw';
CREATE DATABASE finances OWNER finances;
REVOKE ALL ON DATABASE finances FROM PUBLIC;
GRANT CONNECT ON DATABASE finances TO finances;
SQL
