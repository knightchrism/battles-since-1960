"""
PostGIS storage for saved analyses (tables in schema `battles`, published by GeoServer as
milhist:oakoc_analyses / oakoc_key_terrain / oakoc_avenues). The service connects with the database
owner account from .env; GeoServer reads with the read-only role (GS_DB_USER).
"""
import json
import os

import psycopg

SCHEMA_SQL = """
CREATE SCHEMA IF NOT EXISTS battles;
CREATE TABLE IF NOT EXISTS battles.oakoc_analyses (
  id uuid PRIMARY KEY,
  created_at timestamptz NOT NULL DEFAULT now(),
  title text, notes text, battle_name text,
  center_lat double precision, center_lon double precision,
  radius_m integer, observer_h_m real, target_h_m real, observer_at text, profile text,
  pct_visible real, pct_unrestricted real, pct_restricted real, pct_severe real,
  params_json text, summary_json text,
  geom geometry(Polygon, 4326)
);
CREATE TABLE IF NOT EXISTS battles.oakoc_key_terrain (
  id serial PRIMARY KEY,
  analysis_id uuid REFERENCES battles.oakoc_analyses(id) ON DELETE CASCADE,
  kind text, name text, rationale text, elevation_m real, distance_m real, bearing_deg real,
  geom geometry(Point, 4326)
);
CREATE TABLE IF NOT EXISTS battles.oakoc_avenues (
  id serial PRIMARY KEY,
  analysis_id uuid REFERENCES battles.oakoc_analyses(id) ON DELETE CASCADE,
  direction text, length_km real, pct_unrestricted real, pct_restricted real, pct_severe real,
  min_width_m real, corridor_class text,
  geom geometry(LineString, 4326)
);
CREATE INDEX IF NOT EXISTS oakoc_analyses_geom_idx ON battles.oakoc_analyses USING gist (geom);
CREATE INDEX IF NOT EXISTS oakoc_key_terrain_geom_idx ON battles.oakoc_key_terrain USING gist (geom);
CREATE INDEX IF NOT EXISTS oakoc_avenues_geom_idx ON battles.oakoc_avenues USING gist (geom);
"""


def _conn():
    return psycopg.connect(host=os.environ.get("PGHOST", "postgis"), port=5432,
                           dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
                           password=os.environ["POSTGRES_PASSWORD"], connect_timeout=10)


def init():
    reader = os.environ.get("GS_DB_USER", "gs_reader")
    with _conn() as c:
        c.execute(SCHEMA_SQL)
        # the read-only GeoServer role may not exist yet on a brand-new database (load script creates it)
        if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (reader,)).fetchone():
            c.execute(f'GRANT USAGE ON SCHEMA battles TO "{reader}"')
            c.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA battles TO "{reader}"')


def save(result, notes, title):
    """Insert one analysis (+ its key-terrain candidates and avenues). Returns the analysis id."""
    s = result["summary"]
    with _conn() as c:
        c.execute("""INSERT INTO battles.oakoc_analyses
            (id, title, notes, battle_name, center_lat, center_lon, radius_m, observer_h_m, target_h_m, observer_at,
             profile, pct_visible, pct_unrestricted, pct_restricted, pct_severe, params_json, summary_json, geom)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, ST_Force2D(ST_GeomFromGeoJSON(%s)))
            ON CONFLICT (id) DO UPDATE SET notes = EXCLUDED.notes, title = EXCLUDED.title""",
            (result["id"], title, notes, result["request"].get("battle_name"), result["request"]["lat"],
             result["request"]["lon"], result["request"]["radius_m"], result["request"]["observer_h"],
             result["request"]["target_h"], result["request"]["observer_at"], result["request"]["profile"],
             s["observation"]["pct_visible"], s["mobility"]["pct_unrestricted"], s["mobility"]["pct_restricted"],
             s["mobility"]["pct_severe"], json.dumps(result["params"]), json.dumps(s),
             json.dumps(result["aoi"]["geometry"])))
        c.execute("DELETE FROM battles.oakoc_key_terrain WHERE analysis_id = %s", (result["id"],))
        c.execute("DELETE FROM battles.oakoc_avenues WHERE analysis_id = %s", (result["id"],))
        for f in result["vectors"]["key_terrain"]["features"]:
            p = f["properties"]
            c.execute("""INSERT INTO battles.oakoc_key_terrain (analysis_id, kind, name, rationale, elevation_m,
                         distance_m, bearing_deg, geom) VALUES (%s,%s,%s,%s,%s,%s,%s, ST_Force2D(ST_GeomFromGeoJSON(%s)))""",
                      (result["id"], p["kind"], p["name"], p["rationale"], p.get("elevation_m"), p.get("distance_m"),
                       p.get("bearing_deg"), json.dumps(f["geometry"])))
        for f in result["vectors"]["avenues"]["features"]:
            p = f["properties"]
            c.execute("""INSERT INTO battles.oakoc_avenues (analysis_id, direction, length_km, pct_unrestricted,
                         pct_restricted, pct_severe, min_width_m, corridor_class, geom)
                         VALUES (%s,%s,%s,%s,%s,%s,%s,%s, ST_Force2D(ST_GeomFromGeoJSON(%s)))""",
                      (result["id"], p["direction"], p["length_km"], p["pct_unrestricted"], p["pct_restricted"],
                       p["pct_severe"], p["min_width_m"], p["corridor_class"], json.dumps(f["geometry"])))
    return result["id"]


def list_saved(limit=50):
    with _conn() as c:
        rows = c.execute("""SELECT id::text, created_at, title, battle_name, center_lat, center_lon, radius_m, notes
                            FROM battles.oakoc_analyses ORDER BY created_at DESC LIMIT %s""", (limit,)).fetchall()
    return [dict(id=r[0], created_at=r[1].isoformat(), title=r[2], battle_name=r[3], lat=r[4], lon=r[5],
                 radius_m=r[6], notes=r[7]) for r in rows]
