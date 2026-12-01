#!/bin/sh
# Runs inside the GDAL container on the compose network. Idempotent: safe to re-run.
set -eu
PG="PG:host=postgis port=5432 dbname=${POSTGRES_DB} user=${POSTGRES_USER} password=${POSTGRES_PASSWORD}"
GPKG=/data/battles_since_1960.gpkg
sql() { ogrinfo -q "$PG" -sql "$1" >/dev/null; }

echo "== schema + read-only role"
sql "CREATE EXTENSION IF NOT EXISTS postgis"
sql "CREATE SCHEMA IF NOT EXISTS battles"
sql 'DO $do$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '"'${GS_DB_USER}'"') THEN CREATE ROLE '"${GS_DB_USER}"' LOGIN; END IF; END $do$'
sql "ALTER ROLE ${GS_DB_USER} WITH LOGIN PASSWORD '${GS_DB_PASSWORD}'"

echo "== loading $GPKG -> battles.battles_since_1960"
ogr2ogr -f PostgreSQL "$PG" "$GPKG" battles_since_1960 \
  -nln battles.battles_since_1960 -overwrite \
  -lco GEOMETRY_NAME=geom -lco FID=id -lco SPATIAL_INDEX=GIST \
  -nlt POINT -a_srs EPSG:4326 --config PG_USE_COPY YES

sql "CREATE INDEX IF NOT EXISTS battles_since_1960_type_idx ON battles.battles_since_1960 (event_type)"
sql "CREATE INDEX IF NOT EXISTS battles_since_1960_conflict_idx ON battles.battles_since_1960 (conflict)"
sql "GRANT USAGE ON SCHEMA battles TO ${GS_DB_USER}"
sql "GRANT SELECT ON ALL TABLES IN SCHEMA battles TO ${GS_DB_USER}"
sql "ALTER DEFAULT PRIVILEGES IN SCHEMA battles GRANT SELECT ON TABLES TO ${GS_DB_USER}"
sql "ANALYZE battles.battles_since_1960"

echo "== verify"
ogrinfo -q "$PG" -sql "SELECT count(*) AS row_count, ST_SRID(min(geom)) AS srid FROM battles.battles_since_1960" | grep -E 'row_count|srid'
ogrinfo -q "$PG" -sql "SELECT indexname FROM pg_indexes WHERE schemaname='battles' AND tablename='battles_since_1960'" | grep indexname
