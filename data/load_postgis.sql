-- Load battles_since_1960 into PostGIS.
-- Option A (recommended, GDAL):
--   ogr2ogr -f PostgreSQL PG:"dbname=gis user=postgres" battles_since_1960.gpkg \
--     -nln battles_since_1960 -lco GEOMETRY_NAME=geom -lco FID=id -overwrite
-- Option B (pure SQL from the CSV; run in psql from this folder):
CREATE EXTENSION IF NOT EXISTS postgis;
DROP TABLE IF EXISTS battles_since_1960;
CREATE TABLE battles_since_1960 (
  id serial PRIMARY KEY,
  name text, event_type text, start_date text, end_date text, date_precision text, end_precision text,
  conflict text, country text, lat double precision, lon double precision, coord_source text,
  wikipedia_url text, wikidata_qid text, fix_note text, qa_flag text,
  elevation_m double precision, relief_m double precision, slope_deg double precision, slope_class text,
  landcover_dominant text, wc_tree real, wc_shrub real, wc_grass real, wc_crop real, wc_built real,
  wc_bare real, wc_snow real, wc_water real, wc_wetland real, terrain_class text,
  ucdp_matched boolean, ucdp_event_count integer, ucdp_best_deaths_sum integer, ucdp_conflict_name text, ucdp_note text,
  wx_window text, wx_temp_mean_c real, wx_temp_min_c real, wx_temp_max_c real, wx_precip_mm real,
  wx_wind_max_kmh real, wx_summary text, weather_note text,
  geom geometry(Point, 4326)
);
\copy battles_since_1960 (name,event_type,start_date,end_date,date_precision,end_precision,conflict,country,lat,lon,coord_source,wikipedia_url,wikidata_qid,fix_note,qa_flag,elevation_m,relief_m,slope_deg,slope_class,landcover_dominant,wc_tree,wc_shrub,wc_grass,wc_crop,wc_built,wc_bare,wc_snow,wc_water,wc_wetland,terrain_class,ucdp_matched,ucdp_event_count,ucdp_best_deaths_sum,ucdp_conflict_name,ucdp_note,wx_window,wx_temp_mean_c,wx_temp_min_c,wx_temp_max_c,wx_precip_mm,wx_wind_max_kmh,wx_summary,weather_note) FROM 'battles_since_1960.csv' WITH (FORMAT csv, HEADER true, NULL '')
UPDATE battles_since_1960 SET geom = ST_SetSRID(ST_MakePoint(lon, lat), 4326);
CREATE INDEX battles_since_1960_geom_idx ON battles_since_1960 USING gist (geom);
CREATE INDEX battles_since_1960_type_idx ON battles_since_1960 (event_type, terrain_class);
-- Dates stay ISO text because Wikidata precision varies; see date_precision. Cast with start_date::date when date_precision = 'day'.
