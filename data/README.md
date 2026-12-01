# Battles since 1960: worldwide starter dataset with terrain, weather and UCDP corroboration

Built 2026-11-19 with open data and open-source tools only (Python, GDAL/rasterio, geopandas, shapely). Opens directly in QGIS; loads into PostGIS.

## Files
| File | What |
|---|---|
| `battles_since_1960.csv` | 2,506 events with coordinates (one row per Wikidata item) |
| `battles_since_1960.geojson` | Same, EPSG:4326 points |
| `battles_since_1960.gpkg` | Same, GeoPackage layer `battles_since_1960` (EPSG:4326) |
| `battles_since_1960_no_coords.csv` | 567 matched events with no coordinates on the item or its location |
| `excluded.csv` | 20 rows removed, with reason (misdated, non-battle, duplicate, hypothetical) |
| `load_postgis.sql` | PostGIS load (psql `\copy`), ogr2ogr one-liner in its header |
| `wikidata_query.rq` | Exact SPARQL (step A item list, step B details) |
| `raw.csv` | Raw Wikidata output |
| `ucdp/` | UCDP GED 26.1 and Candidate GED 2026 (Jan–Sep) as downloaded |
| `scripts/` | Pipeline: `fetch2.py` → `build2.py` → `terrain.py`, `ucdp.py`, `weather.py` → `finalize2.py` (run from `scripts/`); caches in `scripts/terrain_cache.json`, `scripts/weather_cache/` |

## Load it
- QGIS: drag `battles_since_1960.gpkg` onto the map. Categorize by `event_type` or `terrain_class`.
- PostGIS via GDAL: `ogr2ogr -f PostgreSQL PG:"dbname=gis user=postgres" battles_since_1960.gpkg -nln battles_since_1960 -lco GEOMETRY_NAME=geom -overwrite`
- PostGIS via SQL only: `psql -d gis -f load_postgis.sql` (run from this folder).

## Columns
- Identity: `name, event_type, start_date, end_date, date_precision, end_precision, conflict, country, lat, lon, coord_source, wikipedia_url, wikidata_qid, fix_note, qa_flag`
- Terrain: `elevation_m, relief_m, slope_deg, slope_class, landcover_dominant, wc_tree … wc_wetland` (fractions within 1 km), `terrain_class`
- UCDP: `ucdp_matched, ucdp_event_count, ucdp_best_deaths_sum, ucdp_conflict_name, ucdp_note`
- Weather: `wx_window, wx_temp_mean_c, wx_temp_min_c, wx_temp_max_c, wx_precip_mm, wx_wind_max_kmh, wx_summary, weather_note`

## 1. Events (Wikidata, CC0) — https://query.wikidata.org/
- Classes (`scripts/class_types.csv`): battle Q178561 and siege Q188055 with all 32 of their subclasses; plus a curated set for the other types, because the full subclass trees of military operation/offensive include airstrikes, police raids and bombing campaigns:
  - operation: military operation Q645883, amphibious operation, landing operation, air assault, special operations, hostage-rescue mission, military raid, counter-terrorist operation, invasion, military intervention, naval operation, NEO;
  - offensive: offensive Q2001676, counter-offensive, counterattack, naval offensive, air offensive, artillery offensive;
  - campaign: military campaign Q831663, military expedition.
- An item with several types takes the first of siege > battle > offensive > operation > campaign.
- Step A lists items with `wdt:P31` in those classes and a start time (P580) or point in time (P585) on or after 1960-01-01. Step B pulls statements with `wikibase:timePrecision` (11 = day, 10 = month, 9 = year, ≤8 = decade or coarser), end time P582, part of P361 (`conflict`), country P17, coordinates P625, location P276 and its P625, English Wikipedia article.
- `start_date` = earliest start ≥ 1960; month/year-precision dates are stored as YYYY-MM-01 / YYYY-01-01 — check `date_precision`.
- Coordinates: item P625 → `battle P625` (1,201 rows). Otherwise the first location's P625 → `location P276 P625 (<place>)` (1,305 rows; approximate, often a city, province or country centroid).
- Fixes (see `fix_note`): Second Battle of Fallujah 2004-11-07 to 2004-12-23 (https://en.wikipedia.org/wiki/Second_Battle_of_Fallujah); Operation Anaconda 2002-03-02 to 2002-03-18 (https://en.wikipedia.org/wiki/Operation_Anaconda); Battle of Darzab (2018) had lon 0 in Wikidata, now placed at Darzab District (Q3694393), dates 2018-07-12 to 2018-08-01 (https://en.wikipedia.org/wiki/Battle_of_Darzab_(2018)).
- Removed (`excluded.csv`): duplicate HMS Sheffield item (Q68972231); 1996 Sarajevo tram attack; massacre/mass-killing/ethnic-cleansing articles; Hong Kong protest "sieges"; other non-battles (prison break, protest, White House helicopter incident); three pre-1900 battles carrying wrong modern dates; one hypothetical future event.
- `qa_flag`: `offshore_>0.5deg_from_NE110m_land` (59, mostly naval), `point_is_country_centroid` (127, theatre-scale operations placed at a country centroid), `start_date_precision_month/year/decade`.

Counts by event_type (with coordinates): battle 1,301; operation 803; offensive 220; siege 126; campaign 56. By start decade: 1960s 311, 1970s 237, 1980s 180, 1990s 270, 2000s 375, 2010s 697, 2020s 436. Date precision: day 2,071; month 180; year 234; decade or coarser 21.

## 2. UCDP GED corroboration (1989+) — CC BY 4.0
- Source: UCDP Georeferenced Event Dataset Global v26.1 (1989–2025), https://ucdp.uu.se/downloads/ged/ged261-csv.zip, plus UCDP Candidate Events v26.01–26.09 for Jan–Sep 2026 (https://ucdp.uu.se/downloads/). Cite: Sundberg & Melander (2013), "Introducing the UCDP Georeferenced Event Dataset", Journal of Peace Research 50(4).
- Method (`scripts/ucdp.py`): for each event starting 1989+ with day or month precision, count GED events whose date range overlaps [start − 3 days, end + 3 days] (month precision: the whole month) and whose point is within 25 km (haversine). `ucdp_best_deaths_sum` sums GED `best`; `ucdp_conflict_name` is the most frequent GED conflict among matches. GED events are not added as rows.
- Result: 1,588 events checked, 1,076 matched (67.8%). Battle 608/847 (72%), siege 80/96 (83%), offensive 139/184 (76%), operation 222/420 (53%), campaign 27/41 (66%). 202 rows skipped as year-or-coarser dates; 3 are after GED coverage.
- A non-match is not proof an event did not happen: GED counts only events with ≥1 fatality inside UCDP-defined conflicts, and both datasets have location error. Long sieges and city centroids collect many unrelated events, so death sums for multi-year windows (e.g. Bakhmut, Aleppo) are corroboration only, not battle casualty totals.

## 3. Terrain per point
- Elevation: Copernicus DEM GLO-90 (© DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA; free licence), read as COGs from AWS Open Data: https://registry.opendata.aws/copernicus-dem/ . Same DEM that the Open-Meteo elevation API serves.
  - 21 × 21 grid at 200 m spacing (±2 km). `elevation_m` = centre cell; `relief_m` = max − min within 2 km; `slope_deg` = mean slope within 2 km from the 200 m grid gradient (understates slope versus native 90 m).
  - `slope_class`: flat <2°, gentle 2–5°, moderate 5–15°, steep 15–30°, very steep >30°.
  - 46 points have no elevation (open sea; GLO-90 publishes no ocean tiles).
- Land cover: ESA WorldCover 10 m 2021 v200 (© ESA WorldCover project 2021, Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium; CC BY 4.0), COGs from AWS Open Data: https://registry.opendata.aws/esa-worldcover-vito/ . 21 × 21 grid at 100 m (±1 km); `wc_*` are class fractions; missing tiles counted as water (ocean).
- `terrain_class` rules, first match wins:
  1. `littoral/sea`: water ≥ 50%
  2. `urban`: built-up ≥ 25%
  3. `mountain`: relief ≥ 600 m, or elevation ≥ 1,500 m and relief ≥ 200 m
  4. `hills`: relief ≥ 200 m
  5. `wetland/riverine`: wetland + mangrove + water ≥ 25%
  6. `jungle/forest`: tree cover ≥ 50%
  7. `desert`: bare/sparse ≥ 50%
  8. `plain/open`: everything else
- Result: urban 988, plain/open 441, hills 263, mountain 257, desert 239, littoral/sea 135, jungle/forest 133, wetland/riverine 50.
- Caveats: land cover is 2021, not the battle year (Vietnam-era jungle is now often cropland; cities have grown). Location-derived points are usually town centroids, which drives the large urban count; filter `coord_source = 'battle P625'` for a cleaner terrain read (urban 522 of 1,201 there). Köppen climate was not added.

## 4. Weather per event — Open-Meteo Historical Weather API (ERA5)
- Source: https://open-meteo.com/en/docs/historical-weather-api (data CC BY 4.0; ERA5 from Copernicus Climate Change Service, Hersbach et al. 2020, https://doi.org/10.1002/qj.3803).
- Daily `temperature_2m_mean/min/max`, `precipitation_sum`, `wind_speed_10m_max` (GMT days) for start date through end date, capped at 30 days (373 rows capped; `weather_note`). Only `date_precision = day` rows (2,071, all filled); month/year rows have `weather_note = 'date too imprecise'`.
- `wx_summary`: temperature word from the window mean (freezing <0, cold <10, mild <20, warm <28, hot ≥28 °C) + precipitation per day (dry <0.5, some rain <5, wet ≥5 mm/day; snow/wintry when mean <1 °C and precip ≥1 mm) + "windy" if max wind ≥50 km/h.
- ERA5 is a gridded reanalysis (~0.25°, ~28 km), not station observations. It smooths terrain, so it is too warm and too dry on peaks, poor for valleys and coastlines, and does not capture local fog, dust or convective storms. Treat it as the regional weather picture.

## Known gaps and biases
- Coverage follows Wikipedia/Wikidata editors: dense for Syria, Ukraine, Mali and recent wars; thin for many Cold War insurgencies. The 2010s spike is partly an editing artefact.
- Operations include non-combat or theatre-scale entries (training missions, evacuations, country-wide operations such as Enduring Freedom placed at a capital). Filter by `event_type` and `qa_flag`.
- Some Wikidata dates are still wrong (e.g. Easter Offensive shows 1972-10-22; several Ukraine battles show 2020-01-01 with year precision). Only the fixes listed above were applied.
- `conflict` is raw P361 and not normalised.
