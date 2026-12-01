#!/usr/bin/env sh
# One-command (re)load: start the stack, load the GeoPackage into PostGIS, configure GeoServer.
# Usage: ./load.sh            (from this folder; works on Ubuntu/macOS)
set -eu
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  echo "Creating .env with random passwords"
  rnd() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32; }
  sed -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(rnd)/" \
      -e "s/^GS_DB_PASSWORD=.*/GS_DB_PASSWORD=$(rnd)/" \
      -e "s/^GEOSERVER_ADMIN_PASSWORD=.*/GEOSERVER_ADMIN_PASSWORD=$(rnd)/" .env.example > .env
  chmod 600 .env
fi
docker compose up -d --wait --wait-timeout 900 postgis geoserver analysis globe
docker compose --profile tools run --rm loader
docker compose --profile tools run --rm configure
