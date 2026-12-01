# Battles Since 1960

**An open-source GIS stack and 3D globe for 2,500+ battles, operations and offensives since 1960, with terrain, weather and an on-demand OAKOC terrain-analysis tool built on U.S. Army doctrine.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CesiumJS 1.147](https://img.shields.io/badge/CesiumJS-1.147-6CADDF?logo=cesium&logoColor=white)](https://cesium.com/platform/cesiumjs/)
[![GeoServer 2.28](https://img.shields.io/badge/GeoServer-2.28.6-2E8B57)](https://geoserver.org/)
[![PostGIS 3.5](https://img.shields.io/badge/PostGIS-3.5%20%2F%20PG17-336791?logo=postgresql&logoColor=white)](https://postgis.net/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![No API keys](https://img.shields.io/badge/API%20keys-none-brightgreen)](#data-sources-and-licences)

![CesiumJS globe with 2,506 battles served by GeoServer over a Sentinel-2 cloudless base map](docs/images/globe-world.jpg)

| Operation Anaconda on 3D terrain | OAKOC: MCOO and avenues at Ia Drang (LZ X-Ray) |
|---|---|
| ![Operation Anaconda event card on 3D terrain](docs/images/globe-anaconda-terrain.jpg) | ![OAKOC MCOO overlay, avenues of approach and key-terrain candidates at Ia Drang](docs/images/oakoc-ia-drang.jpg) |
| **OAKOC: MCOO at Takur Ghar** | **OAKOC: viewshed from the dominant high point** |
| ![OAKOC MCOO at Takur Ghar](docs/images/oakoc-takur-ghar-mcoo.jpg) | ![Viewshed and dead space at Takur Ghar](docs/images/oakoc-takur-ghar-viewshed.jpg) |

## Features

- **2,506 mapped events since 1960** (battles, sieges, offensives, operations, campaigns) from Wikidata, cleaned and enriched with
  terrain class, elevation, relief, slope, land cover, ERA5 weather for the battle dates and UCDP GED corroboration (1989+).
- **PostGIS + GeoServer in Docker**: one command loads the GeoPackage and configures GeoServer over REST:
  **WMS, WFS, OGC API - Features and Mapbox vector tiles (MVT)**, SLD symbology, read-only database role.
- **CesiumJS 3D globe** (no Cesium ion, no API keys): Sentinel-2 cloudless / OSM / OpenTopoMap / Natural Earth base maps,
  keyless AWS terrain with exaggeration, clustered event symbols, filters by type, decade and conflict, event cards and fly-to presets.
  GeoServer layers appear automatically from WMS GetCapabilities.
- **OAKOC Analyze**: click anywhere on the globe and get the arithmetic for terrain analysis around that point:
  viewshed and dead space, slope-based obstacles, an MCOO-style overlay (unrestricted / restricted / severely restricted),
  least-cost avenues of approach with mobility-corridor size classes, cover and concealment, and key-terrain **candidates** with written rationale.
  Thresholds come from current doctrine with citations; everything else is a labeled, adjustable assumption.
  Save your own assessment to PostGIS (published back through GeoServer) or export to GeoPackage/GeoJSON.
- **Portable**: relative paths, named volumes, PowerShell and bash loaders. Runs on Windows (Docker Desktop) and Ubuntu.

## Architecture

```mermaid
flowchart LR
  subgraph BR["Browser"]
    G["CesiumJS 3D globe<br/>+ OAKOC Analyze panel"]
    Q["QGIS / MapLibre / OpenLayers"]
  end
  subgraph Docker["Docker Compose (127.0.0.1 only by default)"]
    N["nginx :8086<br/>static site + proxies"]
    GS["GeoServer 2.28 :8085<br/>WMS / WFS / OGC API / MVT"]
    PG[("PostGIS 17-3.5 :5434<br/>battles schema")]
    A["OAKOC analysis service<br/>FastAPI + GDAL + scikit-image"]
    L["loader + REST configurator<br/>(one-shot)"]
  end
  subgraph OD["Open data"]
    T["AWS Terrain Tiles"]
    DEM["Copernicus GLO-30 COGs"]
    WC["ESA WorldCover 2021 COGs"]
    OSM["OpenStreetMap (Overpass)"]
    S2["EOX Sentinel-2 cloudless"]
  end
  G -->|"/geoserver/"| N
  G -->|"/analysis/"| N
  G -->|"/terrain/"| N
  G --> S2
  N --> GS
  N --> A
  N -->|cached| T
  Q --> GS
  GS --> PG
  A -->|saved analyses| PG
  A --> DEM
  A --> WC
  A --> OSM
  L --> PG
  L --> GS
```

## Quick start

Prerequisites: Docker Desktop (Windows/macOS) or Docker Engine + Compose plugin (Linux), about 3 GB of disk.

```powershell
git clone https://github.com/knightchrism/battles-since-1960.git
cd battles-since-1960
powershell -ExecutionPolicy Bypass -File .\load.ps1     # Windows
# ./load.sh                                             # Linux / macOS
```

The loader creates `.env` with random passwords (never committed), starts the stack, loads the data and configures GeoServer. Then open:

| What | URL |
|---|---|
| 3D globe + OAKOC Analyze | http://localhost:8086 |
| GeoServer web admin | http://localhost:8085/geoserver (credentials in `.env`) |
| WMS capabilities | http://localhost:8085/geoserver/milhist/wms?service=WMS&request=GetCapabilities |
| WFS (GeoJSON) | http://localhost:8085/geoserver/milhist/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=milhist:battles_since_1960&outputFormat=application/json |
| OGC API - Features | http://localhost:8085/geoserver/ogc/features/v1 |
| Vector tiles (TMS) | `http://localhost:8085/geoserver/gwc/service/tms/1.0.0/milhist:battles_since_1960@EPSG:900913@pbf/{z}/{x}/{-y}.pbf` |
| OAKOC API | http://localhost:8086/analysis/defaults, `POST /analysis/run` |
| PostGIS | `localhost:5434`, database `gis` (read-only role `gs_reader`) |

Ports were chosen to avoid 5432/5433/8080 on the development PC; change them in `.env`.

## OAKOC tool

OAKOC = **O**bservation and fields of fire, **A**venues of approach, **K**ey terrain, **O**bstacles, **C**over and concealment.
The tool is a calculator for the analyst, not an answer: *you do the analysis; the tool does the math where you click.*

| Factor | What the tool computes |
|---|---|
| Observation | GDAL viewshed (earth curvature + refraction) from the click point and from the dominant high point; % visible, dead space |
| Avenues of approach | Least-cost paths (scikit-image MCP) from 8 edge points to the clicked point; length, % per mobility class, narrowest width vs. Table 4-2 corridor sizes |
| Key terrain | Candidates only: prominent high ground (with what it sees), bridges, road junctions, airfields, choke points, each with a cited rationale |
| Obstacles | Percent slope classes, water, wetlands, forest and built-up per mounted/dismounted profile |
| Cover & concealment | Table B-3 cover classes and Table B-4 concealment bands from slope, canopy and built-up share |
| MCOO | Unrestricted / restricted (green diagonal) / severely restricted (green crosshatch), hydrology blue, built-up dark (Table 4-4) |

**Doctrine references** (current editions, verified):
- **ATP 2-01.3**, *Intelligence Preparation of the Operational Environment* (Mar 2019, incl. Change 3, May 2025): paras 4-12 to 4-46, Table 4-2 (mobility corridors), Table 4-4 (MCOO symbology), Tables B-2 to B-4 (slope, cover, concealment). [PDF](https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN43736-ATP_2-01.3-003-WEB-7.pdf)
- **FM 3-90**, *Tactics* (May 2023): key terrain, choke points and avenues of approach in offensive and defensive tasks. [PDF](https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN38160-FM_3-90-000-WEB-1.pdf)
- **ATP 3-34.80**, *Geospatial Engineering* (Mar 2024): percent-slope definition (para B-18). [PDF](https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN40514-ATP_3-34.80-000-WEB-1.pdf)

Every threshold is shown in the UI with a **doctrine** or **assumption** badge and its citation, and can be changed per run.
The full table, endpoints and timings are in [OAKOC Analyze](#oakoc-analyze-on-demand-terrain-analysis-in-the-globe) below.
Typical timings: about 12-21 s for the first run in a new area, under 1 s when cached.

## Data sources and licences

| Data / software | Use | Licence and credit |
|---|---|---|
| [Wikidata](https://www.wikidata.org/) | Event names, dates, coordinates, conflicts | CC0 1.0 |
| [UCDP GED](https://ucdp.uu.se/downloads/) 26.1 + Candidate Events 2026 | Corroboration of events 1989+ | CC BY 4.0. Credit: Uppsala Conflict Data Program (UCDP), Department of Peace and Conflict Research, Uppsala University. Sundberg, Ralph and Erik Melander (2013) "Introducing the UCDP Georeferenced Event Dataset", *Journal of Peace Research* 50(4) |
| [Copernicus DEM](https://registry.opendata.aws/copernicus-dem/) GLO-30 / GLO-90 | Terrain attributes, OAKOC elevation | © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved (free licence) |
| [ESA WorldCover](https://esa-worldcover.org/) 2021 v200 | Land cover | CC BY 4.0, © ESA WorldCover project 2021 / contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium |
| ERA5 via [Open-Meteo](https://open-meteo.com/) | Weather on battle dates | CC BY 4.0; Hersbach et al. (2020), Copernicus Climate Change Service |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | Roads, rivers, bridges, airfields (OAKOC); optional base map | ODbL, © OpenStreetMap contributors |
| [EOX Sentinel-2 cloudless](https://s2maps.eu) 2024 | Default base map | **CC BY-NC-SA 4.0 (non-commercial)**: Sentinel-2 cloudless - https://s2maps.eu by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2024) |
| [AWS Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) | Globe terrain | Open data; see [Tilezen attribution](https://github.com/tilezen/joerd/blob/master/docs/attribution.md) |
| [CesiumJS](https://github.com/CesiumGS/cesium) 1.147 (vendored) | 3D globe | Apache License 2.0 |
| PostgreSQL, PostGIS, GeoServer, GDAL, nginx, FastAPI, scikit-image | Stack | Their respective open-source licences |

The project's own code is under the [MIT License](LICENSE). Data keep their original licences above;
note the non-commercial term of the default Sentinel-2 base map.

## Caveats

- **Modern terrain, not period terrain.** Elevation (2010s), land cover (2021) and OpenStreetMap (today) describe the landscape now:
  jungle cleared, towns grown, roads built, rivers moved. OAKOC output is a starting point for the analyst.
- **About half the points are approximate.** 1,201 events use the battle's own Wikidata coordinates; 1,305 use the coordinates of a
  linked location (often a town, province or country centroid; 127 are flagged as country centroids). Filter `coord_source = 'battle P625'` for precise points.
- **Some Wikidata dates are wrong or coarse** (e.g. Easter Offensive shows 1972-10-22; several Ukraine battles show 2020-01-01 at year precision).
  Check `date_precision`; known fixes are listed in `data/README.md`.
- UCDP matches are corroboration, not casualty totals; a non-match does not mean an event did not happen.
- Key-terrain items are **candidates; the analyst decides.**

## Roadmap

- [ ] Fix remaining Wikidata date errors and coarse dates (cross-check with UCDP and Wikipedia)
- [ ] Local OpenStreetMap extracts (Geofabrik + osm2pgsql) so OAKOC does not depend on the public Overpass API
- [ ] Move the stack to the Ubuntu server (Docker Engine), then optional LAN/HTTPS access
- [ ] Period-accurate layers where available (historic maps, declassified imagery)

## Author

**Christopher Knight** ([@GeoKnightGIS](https://x.com/GeoKnightGIS)): U.S. Army veteran, 23 years in GIS.

---

# Detailed documentation

### Stack

| Component | Image | Host port (default) |
|---|---|---|
| PostGIS 17 / PostGIS 3.5 | `postgis/postgis:17-3.5` | `127.0.0.1:5434` |
| GeoServer 2.28.6 (+ vectortiles, ogcapi-features extensions) | `docker.osgeo.org/geoserver:2.28.6` | `127.0.0.1:8085` |
| Loader (one-shot) | `ghcr.io/osgeo/gdal:alpine-small-latest` | - |
| REST configurator (one-shot) | `curlimages/curl` | - |
| 3D globe (nginx: static site + `/geoserver` and `/terrain` proxy) | `nginx:1.30-alpine` | `127.0.0.1:8086` |

Ports 5434 and 8085 are used because 5432, 5433 and 8080 are already taken on the Windows PC.
On another machine you can change them in `.env` (`PG_HOST_PORT`, `GEOSERVER_PORT`).

## Folder layout

```
docker-compose.yml        stack definition (named volumes: pgdata, geoserver_data, geoserver_ext, globe_cache, analysis_cache)
.env                      generated secrets + ports  (NOT in git; see .gitignore)
.env.example              template for .env
load.ps1 / load.sh        one-command start + (re)load + GeoServer config
scripts/load_db.sh        ogr2ogr GeoPackage -> PostGIS (runs in the GDAL container)
scripts/configure_geoserver.sh  REST API setup (workspace, store, layer, style, MVT)
styles/battles_event_type.sld   SLD: colour/shape by event_type
data/                     battles_since_1960.gpkg / .csv / .geojson, README, load_postgis.sql, no_coords csv
index.html                Leaflet demo that loads the WFS GeoJSON (+ WMS toggle)
globe/site/               CesiumJS 3D globe (index.html, app.js, app.css, vendor/cesium-1.147.0)
globe/nginx/default.conf  nginx config: static files, /geoserver, /analysis and cached /terrain proxies
globe/site/oakoc.js       OAKOC Analyze panel (talks to /analysis/)
analysis/                 OAKOC analysis service: Dockerfile + app/ (main.py API, doctrine.py thresholds+citations,
                          data.py DEM/WorldCover, osm.py Overpass, analyze.py math, render.py, export.py, db.py)
styles/oakoc_*.sld        SLDs for the saved-analysis layers
docs/images/               screenshots used in this README
LICENSE                   MIT licence (code)
scripts/oakoc_screens.ps1 headless screenshots of the OAKOC tool
```

## Credentials

`.env` holds randomly generated passwords (created by `load.ps1` / `load.sh` on first run):

* `POSTGRES_USER` / `POSTGRES_PASSWORD` - PostGIS superuser (database `gis`)
* `GS_DB_USER` / `GS_DB_PASSWORD` - read-only role `gs_reader` that GeoServer uses (SELECT on schema `battles`)
* `GEOSERVER_ADMIN_USER` / `GEOSERVER_ADMIN_PASSWORD` - GeoServer web admin + REST

Keep `.env` out of git and out of chat. Changing a password: edit `.env`, then re-run the load script.
(Note: the GeoServer admin password is only applied on the *first* start of an empty `geoserver_data`
volume; after that change it in the web UI or delete the volume and re-run the load script.)

## Start / stop / reload

Windows PowerShell (Docker Desktop running):
```powershell
cd C:\dev\battles-geoserver
powershell -ExecutionPolicy Bypass -File .\load.ps1   # first run / full reload (idempotent)
docker compose up -d                                   # start
docker compose stop                                    # stop (keeps data)
docker compose ps                                      # status
docker compose logs -f geoserver                       # logs
docker compose down                                    # remove containers (volumes kept)
docker compose down -v                                 # remove containers AND all data volumes
```
Ubuntu / macOS: the same, but `./load.sh` instead of `load.ps1`.

The load script: creates `.env` if missing -> `docker compose up -d --wait` -> loads
`data/battles_since_1960.gpkg` into `battles.battles_since_1960` (geometry `geom`, EPSG:4326,
primary key `id`, GIST index, indexes on `event_type` and `conflict`) and prints the row count ->
configures GeoServer over REST. To publish an updated dataset, replace the files in `data/` and
re-run the script.

Both services have `restart: unless-stopped`, so they come back when Docker Desktop / the Docker daemon starts.

## Endpoints (base `http://localhost:8085/geoserver`)

| Service | URL |
|---|---|
| Web admin | http://localhost:8085/geoserver/web |
| WMS 1.3.0 | http://localhost:8085/geoserver/milhist/wms?service=WMS&request=GetCapabilities |
| WFS 2.0 | http://localhost:8085/geoserver/milhist/wfs?service=WFS&request=GetCapabilities |
| WFS GeoJSON (all features) | http://localhost:8085/geoserver/milhist/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=milhist:battles_since_1960&outputFormat=application/json |
| WFS GeoJSON, filtered (CQL) | ...same...&CQL_FILTER=event_type='siege' AND conflict LIKE '%25Ukraine%25' |
| OGC API - Features | http://localhost:8085/geoserver/ogc/features/v1/collections/milhist:battles_since_1960/items?f=application/geo%2Bjson&limit=100 |
| WMTS (raster + MVT) | http://localhost:8085/geoserver/gwc/service/wmts?REQUEST=GetCapabilities |
| Vector tiles (TMS, XYZ-style) | http://localhost:8085/geoserver/gwc/service/tms/1.0.0/milhist:battles_since_1960@EPSG:900913@pbf/{z}/{x}/{-y}.pbf |
| WMS GetMap example | http://localhost:8085/geoserver/milhist/wms?service=WMS&version=1.1.1&request=GetMap&layers=milhist:battles_since_1960&styles=&bbox=-180,-90,180,90&width=1024&height=512&srs=EPSG:4326&format=image/png |

Layer: `milhist:battles_since_1960`, default style `milhist:battles_event_type`
(battle = red circle, siege = purple star, offensive = orange triangle, operation = blue square,
campaign = green cross). CORS is enabled (`Access-Control-Allow-Origin: *` by default;
restrict with `CORS_ALLOWED_ORIGINS` in `.env`). The MVT source layer name is `battles_since_1960`
and carries all attributes, so low-zoom tiles are large (~0.6 MB); for production web maps prefer
the WFS/OGC API with a filter, or WMS.

## QGIS

* **WMS/WMTS**: Browser -> WMS/WMTS -> New connection -> URL `http://localhost:8085/geoserver/milhist/wms`
  (or `http://localhost:8085/geoserver/gwc/service/wmts` for cached tiles).
* **WFS / OGC API - Features**: Browser -> WFS / OGC API - Features -> New connection -> URL
  `http://localhost:8085/geoserver/milhist/wfs` (version 2.0.0 or Maximum), or choose
  *OGC API - Features* and use `http://localhost:8085/geoserver/ogc/features/v1`.
* **Vector tiles**: Browser -> Vector Tiles -> New Generic Connection -> URL
  `http://localhost:8085/geoserver/gwc/service/tms/1.0.0/milhist:battles_since_1960@EPSG:900913@pbf/{z}/{x}/{-y}.pbf`, max zoom 14.
* **PostGIS directly**: Browser -> PostgreSQL -> New connection -> host `localhost`, port `5434`,
  database `gis`, user `gs_reader` (read-only) or `gisadmin`; passwords are in `.env`.
  Table: `battles.battles_since_1960`.
* GDAL/ogr2ogr from another machine:
  `ogrinfo PG:"host=localhost port=5434 dbname=gis user=gs_reader password=..." battles.battles_since_1960 -so`

## Web apps

`index.html` in this folder is a minimal Leaflet map that fetches the WFS GeoJSON and offers the
WMS layer as a toggle. Double-click it (works from `file://` thanks to CORS) or serve the folder
with any static server. Change the `GEOSERVER` constant if you expose the server on the LAN.

MapLibre GL JS with the vector tiles:
```js
map.addSource('battles', { type: 'vector',
  tiles: ['http://localhost:8085/geoserver/gwc/service/tms/1.0.0/milhist:battles_since_1960@EPSG:900913@pbf/{z}/{x}/{y}.pbf'],
  scheme: 'tms', maxzoom: 14 });
map.addLayer({ id: 'battles', type: 'circle', source: 'battles', 'source-layer': 'battles_since_1960',
  paint: { 'circle-radius': 4, 'circle-color': ['match', ['get','event_type'],
    'battle','#d62728','siege','#9467bd','offensive','#ff7f0e','operation','#1f77b4','campaign','#2ca02c','#7f7f7f'] } });
```
OpenLayers: `new VectorTileSource({ format: new MVT(), url: '.../tms/1.0.0/milhist:battles_since_1960@EPSG:900913@pbf/{z}/{x}/{-y}.pbf' })`.

## 3D globe (CesiumJS)

Open **http://localhost:8086** (started by `docker compose up -d` / the load scripts).

* **CesiumJS 1.147.0** is vendored in `globe/site/vendor/cesium-1.147.0/` (npm `cesium-1.147.0.tgz`,
  `Build/Cesium`, sha1 `819adce91de78110e30621d4d9c1d6b8f3d43007`). Licence: **Apache License 2.0**
  (`LICENSE.md` there; third-party notices in `ThirdParty.json`). No CDN at runtime.
* **No Cesium ion and no API keys**: `Cesium.Ion.defaultAccessToken = ''`, no ion imagery/terrain/geocoder,
  and the ion logo credit is replaced by a plain "CesiumJS (Apache-2.0)" credit.
* The nginx container serves the site and proxies **`/geoserver/` -> GeoServer** (same origin, so no CORS
  problems and it works unchanged from other LAN machines) and **`/terrain/{z}/{x}/{y}.png` -> AWS Terrain Tiles**
  with a local disk cache (volume `globe_cache`, up to 2 GB).

Features: base-map picker; 3D terrain on/off + vertical exaggeration (1-10x); battles from WFS as clustered,
ground-clamped symbols coloured like the SLD (battle red circle, siege purple star, offensive orange triangle,
operation blue square, campaign green cross); WMS layer toggles built from the `milhist` WMS GetCapabilities
(anything you publish there later shows up automatically); filters by event type, decade range, conflict group
and name/conflict search with a live count; click a point for name, dates + precision, type, conflict, terrain
class/elevation/relief/slope/land cover, ERA5 weather, UCDP match and Wikipedia/Wikidata links; click a cluster to
zoom into it; fly-to presets (Korea, Vietnam/Indochina, Afghanistan, Iraq/Syria, Ukraine, Sahel, World) and
"Fly to" for the selected event with an oblique, terrain-friendly camera.

URL options: `?basemap=s2|osm|otm|ne`, `?fly=ukraine` (any preset name prefix),
`?geoserver=http://host:8085/geoserver` (bypass the proxy).

### Globe data sources and licences

| Layer | Source | Licence / terms |
|---|---|---|
| Sentinel-2 cloudless 2024 (default) | EOX Maps WMTS `tiles.maps.eox.at` (layer `s2cloudless-2024_3857`) | **CC BY-NC-SA 4.0 - non-commercial use only.** Attribution: "Sentinel-2 cloudless - https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2024)". Shown on screen. (`s2maps-tiles.eu` returned HTTP 403 when tested, so the equivalent EOX endpoint is used.) |
| OpenStreetMap standard | `tile.openstreetmap.org` | Data ODbL, "&copy; OpenStreetMap contributors". Subject to the [OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/): fine for light personal use, no bulk/offline downloading, not for heavy or commercial apps. |
| OpenTopoMap | `{a,b,c}.tile.opentopomap.org` | CC-BY-SA; "Map data: &copy; OpenStreetMap contributors, SRTM / Map style: &copy; OpenTopoMap". Light use only. |
| Natural Earth II | bundled with CesiumJS (works offline) | Public domain |
| Terrain | [AWS Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (Mapzen/Tilezen Terrarium PNG), keyless | Open data; attribution per [Tilezen sources](https://github.com/tilezen/joerd/blob/master/docs/attribution.md) (SRTM, GMTED2010, ETOPO1, EU-DEM, NED and others). Decoded in the browser by a `CustomHeightmapTerrainProvider`; source zoom capped at 14 (deeper levels are resampled), bathymetry clamped to sea level. |
| Battles | this GeoServer (`milhist:battles_since_1960`, WFS GeoJSON + WMS) | see `data/README.md` |

If the terrain tiles cannot be reached at start-up the globe falls back to the smooth ellipsoid and says so in the
panel. Terrain is a heightmap without vertex normals, so there is no terrain shading; very steep exaggeration
shows stair-stepping at high zoom.

## OAKOC Analyze (on-demand terrain analysis in the globe)

**What it is:** a math helper for the analyst. Click a spot on the globe (or a battle point) and the
`analysis` service works out viewshed, slopes, a mobility (MCOO-style) overlay, least-cost avenues,
cover/concealment and key-terrain *candidates* for a circle around it. **You do the analysis; the tool does the
arithmetic where you click.** Every key-terrain item is labeled a candidate - the analyst decides.

> **Caveat (also shown on screen):** elevation (Copernicus GLO-30, 2011-2015 acquisitions), land cover
> (ESA WorldCover 2021) and OpenStreetMap (today) describe the **modern** landscape, not the terrain at the
> time of the battle (jungle cleared, towns grown, roads built, rivers moved). Use them as a starting point.

### Using it
1. Open http://localhost:8086 -> **OAKOC Analyze** tab (or select a battle and press **OAKOC analyze**).
2. **Click on the globe to set the point**, then click the map (clicking a battle point prefills its name).
3. Set radius (0.5-15 km, default 5), observer height (default 2 m), target height, observer at the click point
   or at the dominant high point, and the mobility profile (mounted = doctrine slope numbers; dismounted = assumptions).
4. Optionally open **Thresholds** - each value shows a green *doctrine* or orange *assumption* badge and its citation; change any of them.
5. **Run**. Toggle the layers (each has a legend): MCOO, viewshed/dead space, obstacles, cover, concealment,
   avenues, OSM roads/rail/rivers, key-terrain candidates. Click a candidate in the list to fly to it.
6. Type your assessment in **Notes** and **Save to PostGIS** -> it appears as GeoServer layers
   `milhist:oakoc_analyses` (circle + notes + numbers), `milhist:oakoc_key_terrain`, `milhist:oakoc_avenues`
   (purple circle / purple triangles / black dashed lines, per ATP 2-01.3 Table 4-4) in the globe's GeoServer layer list and in QGIS.
7. **GeoPackage** / **GeoJSON** buttons download everything (incl. polygonised MCOO and viewshed) for QGIS.

Scripted use from the browser console: `oakoc.setPoint(33.34278, 69.21361, 'Takur Ghar'); await oakoc.run()`.

### How the math works (`analysis/app/`, readable and commented)
| Factor | Method | Source |
|---|---|---|
| **O**bservation | GDAL viewshed (`gdal.ViewshedGenerate`, earth curvature + refraction 0.857) on the 30 m DEM from the click point and from the dominant high point; % of the circle visible; dead space = not visible | ATP 2-01.3 paras 4-12, 4-14, 4-16 |
| **A**venues of approach | Cost surface from the mobility classes (OSM roads cheap), least-cost path (scikit-image `MCP_Geometric`) from 8 points on the circle edge to the clicked point (treated as the objective). For each: length, % per class, narrowest unrestricted width -> corridor size class | ATP 2-01.3 paras 4-21 to 4-27, Table 4-2 |
| **K**ey terrain (candidates) | High points ranked by local prominence (+ what each sees), bridges, major-road junctions, airfields/helipads, narrowest point of each avenue (choke point) - each with a written rationale | ATP 2-01.3 paras 4-28, 4-29, 4-30 |
| **O**bstacles | Slope classes (percent slope, ATP 3-34.80 para B-18), water (WorldCover + OSM + rivers), wetlands, forest/built-up per profile | ATP 2-01.3 para 4-37, Table B-2 |
| **C**over / concealment | Cover = best of slope / canopy / roof classes; concealment = Table B-4 bands on built-up and canopy share + low vegetation | ATP 2-01.3 paras 4-40, 4-41, Tables B-3, B-4 |
| MCOO | Unrestricted / restricted (green diagonal) / severely restricted (green crosshatch), hydrology blue, built-up dark | ATP 2-01.3 paras 4-44 to 4-46, Table 4-4 |

"Go / slow-go / no-go" does not appear in current ATP 2-01.3, ATP 3-34.80, FM 3-90 or FM 6-0; the tool uses the
doctrinal unrestricted / restricted / severely restricted terms.

### Thresholds: doctrine vs assumption
Publications (verified, downloaded Nov 2026):
- ATP 2-01.3 *Intelligence Preparation of the Operational Environment* (Mar 2019 incl. Change 3, May 2025) - https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN43736-ATP_2-01.3-003-WEB-7.pdf
- ATP 3-34.80 *Geospatial Engineering* (Mar 2024) - https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN40514-ATP_3-34.80-000-WEB-1.pdf

| Key | Default | Source | Citation / note |
|---|---|---|---|
| `slope_restricted_pct` | 30.0 % slope | **doctrine** | ATP 2-01.3 Table B-2 (Terrain types for mechanized or armored forces): restricted 30-45 % |
| `slope_severe_pct` | 45.0 % slope | **doctrine** | ATP 2-01.3 Table B-2: severely restricted > 45 % |
| `dismounted_slope_restricted_pct` | 45.0 % slope | **assumption** | No dismounted slope numbers in ATP 2-01.3 / ATP 3-34.80 (para 4-37 only says steep slopes affect dismounted mobility). |
| `dismounted_slope_severe_pct` | 100.0 % slope | **assumption** | No doctrinal number; 100 % = 45 degrees. |
| `roads_unrestricted` | 1 0/1 | **assumption** | Para 4-46 links unrestricted terrain to 'well-developed road networks'; burning OSM roads into the MCOO as unrestricted cells is our technique. |
| `lc_tree_mounted` | 1 class | **assumption** | Para 4-37: dense forested areas affect mounted mobility; Table B-2 vegetation criteria (trunk diameter/spacing) cannot be measured from ESA WorldCover. |
| `lc_tree_dismounted` | 0 class | **assumption** | Para 4-25: dismounted forces are less impacted in wooded areas. |
| `lc_wetland_mounted` | 2 class | **assumption** | Para 4-37 lists swamps as obstacles to mounted mobility. |
| `lc_wetland_dismounted` | 1 class | **assumption** | Para 4-46: swamps are examples of restricted terrain for dismounted infantry. |
| `lc_builtup_mounted` | 1 class | **assumption** | Para 4-37: densely populated urban areas affect mounted mobility. |
| `lc_builtup_dismounted` | 0 class | **assumption** | Analyst choice. |
| `lc_snow` | 1 class | **assumption** | Analyst choice. |
| `lc_water` | 2 class | **assumption** | Para 4-37: rivers and lakes are obstacles (Table B-2 stream depth/width cannot be measured here). |
| `cost_unrestricted` | 1.0 relative cost | **assumption** | Relative travel cost per cell; Table B-2 'typical speeds' 24 vs 16 vs 1 km/h would give 1 / 1.5 / 24. |
| `cost_restricted` | 3.0 relative cost | **assumption** | Analyst choice (Table B-2 speed ratio would be 1.5). |
| `cost_severe` | 30.0 relative cost | **assumption** | Analyst choice (Table B-2 speed ratio would be 24). |
| `corridor_width_company_m` | 500 m | **doctrine** | ATP 2-01.3 Table 4-2 typical mobility-corridor widths (mechanized): company 500 m |
| `corridor_width_battalion_m` | 1500 m | **doctrine** | ATP 2-01.3 Table 4-2: battalion 1.5 km |
| `corridor_width_brigade_m` | 3000 m | **doctrine** | ATP 2-01.3 Table 4-2: brigade 3 km |
| `corridor_width_division_m` | 6000 m | **doctrine** | ATP 2-01.3 Table 4-2: division 6 km |
| `cover_good_slope_pct` | 30.0 % slope | **doctrine** | ATP 2-01.3 Table B-3 (Cover from flat trajectory weapons): Good = slope > 30 % |
| `cover_fair_slope_pct` | 10.0 % slope | **doctrine** | ATP 2-01.3 Table B-3: Fair = slope 10-30 %, Poor = < 10 % |
| `cover_good_canopy_pct` | 50.0 % canopy | **doctrine** | ATP 2-01.3 Table B-3: Good = canopy closure > 50 %. Canopy is estimated as the share of WorldCover tree pixels in a 90 m window (assumption). |
| `cover_good_roof_pct` | 40.0 % roof | **doctrine** | ATP 2-01.3 Table B-3: Good = roof coverage > 40 %, Fair 20-40 %, Poor < 20 %. Roof coverage is estimated as WorldCover built-up share in a 90 m window (assumption). |
| `cover_fair_roof_pct` | 20.0 % roof | **doctrine** | ATP 2-01.3 Table B-3 |
| `conceal_bands_pct` | 5/25/50/75 % roof coverage | **doctrine** | ATP 2-01.3 Table B-4 (Concealment from aerial detection): 0-5 none, 5-25 poor, 25-50 fair, 50-75 good, 75-100 excellent. |
| `conceal_bands_apply_to_canopy` | 1 0/1 | **assumption** | Para 4-41 says trees and vegetation conceal; applying the Table B-4 bands to tree-canopy share is our technique. |
| `conceal_lowveg_class` | 1 0-4 | **assumption** | Para 4-41 lists underbrush, tall grass and cultivated vegetation; WorldCover cannot tell height, so shrub/grass/crop get 'poor' (1) by default. |
| `peak_min_prominence_m` | 40.0 m | **assumption** | Approximate local prominence (peak minus lowest ground within 1 km). Analyst choice. |
| `peak_min_separation_m` | 1000.0 m | **assumption** | Analyst choice. |
| `max_peak_candidates` | 6 count | **assumption** | Analyst choice. |

### Service endpoints (through the globe proxy, `http://localhost:8086/analysis/`)
| | |
|---|---|
| `GET /health` | liveness |
| `GET /defaults` | thresholds (with doctrine/assumption + citation), definitions, publications |
| `POST /run` | JSON `{lat, lon, radius_m, observer_h, target_h, observer_at: click\|high, profile: mounted\|dismounted, battle_name, thresholds: {...overrides}, osm_wait_s}` -> overlays (PNG + lon/lat bounds), GeoJSON vectors, numbers, timings, warnings |
| `GET /osm_ready/{key}` | true once a slow OSM download has finished (the globe then re-runs automatically) |
| `POST /save` | `{id, title, notes}` -> PostGIS `battles.oakoc_analyses` / `oakoc_key_terrain` / `oakoc_avenues` |
| `GET /saved` | list of saved analyses |
| `GET /export/{id}.gpkg` / `.geojson` | download |

Example: `curl -X POST localhost:8086/analysis/run -H "Content-Type: application/json" -d '{"lat":35.0525,"lon":70.9075}'`

### Data, caching and timings
- Elevation: Copernicus DEM GLO-30 COGs on AWS (`copernicus-dem-30m`, public HTTPS, only the needed window is read).
- Land cover: ESA WorldCover 2021 v200 COGs on AWS (10 m, summarised to 30 m).
- OSM: Overpass API (overpass-api.de, then overpass.private.coffee, then maps.mail.ru; one request at a time per server,
  retries with backoff). If Overpass does not answer within 20 s the run returns terrain + land cover with a clear
  message, keeps downloading in the background, and the globe re-runs automatically when the roads arrive.
- Everything is cached in the `analysis_cache` Docker volume (DEM/land-cover windows, OSM for 30 days, results).
- Measured on this PC (5 km radius): **first run in a new area 12-21 s** (DEM + land cover ~2 s, compute <1 s,
  the rest is Overpass, capped at 20 s; the OSM roads follow 20-100 s later depending on Overpass load);
  **repeat runs ~0.5-1 s**. 15 km radius: ~22 s first run, ~1-2 s cached.
- No API keys; no Cesium ion.

Licences: Copernicus DEM (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018 provided under
COPERNICUS by the EU and ESA; ESA WorldCover 2021 CC BY 4.0; OpenStreetMap (c) contributors, ODbL.

Screenshots of the tool can be regenerated with `scripts/oakoc_screens.ps1` (headless Edge, temporary profile).

## Exposing on the LAN (optional, off by default)

Ports are bound to `127.0.0.1`, so only this computer can connect. To let other devices use GeoServer and the globe:
1. In `.env` set `BIND_ADDR=0.0.0.0` (leave `PG_BIND_ADDR=127.0.0.1` unless you really need remote PostGIS).
2. `docker compose up -d` (recreates the container with the new binding).
3. Allow inbound TCP 8085 (and 8086 for the globe) in the host firewall (Windows Defender Firewall / `ufw allow 8085/tcp`) - not done automatically.
4. Use `http://<host-ip>:8085/geoserver` in clients and `http://<host-ip>:8086` for the globe (it reaches GeoServer through its own proxy, so no extra settings); set `CORS_ALLOWED_ORIGINS` to your app's origin;
   consider a reverse proxy with HTTPS (Caddy/nginx) and set GeoServer's Proxy Base URL.

## Moving to Ubuntu

1. Install Docker Engine + the Compose plugin (`docker compose version`).
2. Copy this whole folder (including `.env`, via a private channel such as `scp`/USB) to e.g. `~/battles-geoserver`.
   If you skip `.env`, `load.sh` generates new passwords.
3. Optionally set `GEOSERVER_PORT=8080` / `PG_HOST_PORT=5432` in `.env` if those ports are free there.
4. `cd ~/battles-geoserver && chmod +x load.sh scripts/*.sh && ./load.sh`
   This rebuilds the database from `data/battles_since_1960.gpkg` and re-applies all GeoServer
   configuration - nothing else needs migrating.
5. If you later hand-edit things in PostGIS or GeoServer and want to carry them over instead:
   ```sh
   # on the old machine (works in PowerShell too)
   mkdir backup
   docker compose exec postgis pg_dump -U gisadmin -d gis -n battles -Fc -f /tmp/battles.dump
   docker compose cp postgis:/tmp/battles.dump ./backup/battles.dump
   docker run --rm -v battles-geoserver_geoserver_data:/v -v "${PWD}/backup:/b" alpine tar czf /b/geoserver_data.tgz -C /v .
   # on Ubuntu, after ./load.sh has run once
   docker compose cp ./backup/battles.dump postgis:/tmp/battles.dump
   docker compose exec postgis pg_restore -U gisadmin -d gis --clean --if-exists /tmp/battles.dump
   docker compose stop geoserver
   docker run --rm -v battles-geoserver_geoserver_data:/v -v "$PWD/backup:/b" alpine sh -c "rm -rf /v/* && tar xzf /b/geoserver_data.tgz -C /v"
   docker compose start geoserver
   ```
   (Use `docker compose cp`, not `>` redirection, for dumps on Windows PowerShell - it corrupts binary output.)
