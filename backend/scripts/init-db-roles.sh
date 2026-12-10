#!/bin/sh
# Least-privilege PostgreSQL roles for production.
#
# Runs automatically ONCE, when the postgres container initialises an empty
# data directory (mounted into /docker-entrypoint-initdb.d by
# docker-compose.prod.yml). On a managed database, run the SQL below by hand
# as an administrator instead.
#
#   spin_migrator  owns the schema; used only by Alembic and the seed script
#   spin_app       used by the running API; can only read/write rows
#                  (no CREATE / ALTER / DROP / TRUNCATE)
#
# Passwords are passed as psql variables, so any characters are quoted safely.
set -eu

: "${MIGRATOR_DB_PASSWORD:?MIGRATOR_DB_PASSWORD is required}"
: "${APP_DB_PASSWORD:?APP_DB_PASSWORD is required}"

psql -v ON_ERROR_STOP=1 \
     -v migrator_password="$MIGRATOR_DB_PASSWORD" \
     -v app_password="$APP_DB_PASSWORD" \
     -v dbname="$POSTGRES_DB" \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'EOSQL'
CREATE ROLE spin_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE spin_app      LOGIN PASSWORD :'app_password';

REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO spin_migrator, spin_app;

-- The migrator owns the schema and everything created in it.
ALTER SCHEMA public OWNER TO spin_migrator;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO spin_app;

-- Anything the migrator creates later is automatically usable (rows only) by the app.
ALTER DEFAULT PRIVILEGES FOR ROLE spin_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO spin_app;
ALTER DEFAULT PRIVILEGES FOR ROLE spin_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO spin_app;
EOSQL

echo "Created roles spin_migrator (schema owner) and spin_app (DML only)."
