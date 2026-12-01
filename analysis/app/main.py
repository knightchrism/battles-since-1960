"""
OAKOC on-demand analysis service (FastAPI). Proxied by nginx at /analysis/.

  GET  /health                      liveness
  GET  /osm_ready/{key}            true once a slow Overpass download has landed in the cache
  GET  /defaults                    adjustable thresholds with doctrine/assumption labels + definitions
  POST /run                         run an analysis at a point -> overlays (PNG + bounds), vectors (GeoJSON), numbers
  GET  /results/<id>/<file>         overlay PNGs / GeoJSON written by /run
  POST /save                        store an analysis (+ notes) in PostGIS (published by GeoServer)
  GET  /saved                       list saved analyses
  GET  /export/<id>.gpkg|.geojson   download vectors (incl. polygonised MCOO) for QGIS etc.

The analyst does the analysis; this tool only does the arithmetic where he clicks.
"""
import concurrent.futures as cf
import json
import math
import os
import time
import uuid

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from scipy import ndimage

import analyze as A
import data
import db
import doctrine
import osm
import render as R

RESULTS = os.path.join(data.CACHE, "results")
os.makedirs(RESULTS, exist_ok=True)

app = FastAPI(title="OAKOC analysis", version="1.0")
app.mount("/results", StaticFiles(directory=RESULTS), name="results")


@app.on_event("startup")
def _startup():
    for _ in range(10):
        try:
            db.init(); return
        except Exception as ex:  # database may still be starting
            print("db init retry:", ex); time.sleep(3)


class RunRequest(BaseModel):
    lat: float = Field(ge=-85, le=85)
    lon: float = Field(ge=-180, le=180)
    radius_m: float = Field(5000, ge=500, le=15000)
    observer_h: float = Field(2.0, ge=0, le=500)
    target_h: float = Field(2.0, ge=0, le=100)
    observer_at: str = Field("click", pattern="^(click|high)$")
    profile: str = Field("mounted", pattern="^(mounted|dismounted)$")
    battle_name: str | None = None
    thresholds: dict = {}
    # seconds to wait for OpenStreetMap before answering with terrain/land cover only (OSM keeps downloading)
    osm_wait_s: float = Field(20, ge=0, le=170)


class SaveRequest(BaseModel):
    id: str
    notes: str = ""
    title: str = ""


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/defaults")
def defaults():
    return {"thresholds": doctrine.DEFAULTS, "definitions": doctrine.DEFINITIONS, "pubs": doctrine.PUBS}


def _pct(mask, disc):
    return round(100.0 * float(mask[disc].mean()), 1) if disc.any() else 0.0


def _circle(lat, lon, radius_m, n=72):
    """Analysis circle as a GeoJSON polygon (spherical approximation is fine at <= 15 km)."""
    pts = []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        dlat = radius_m * math.cos(a) / 111320.0
        dlon = radius_m * math.sin(a) / (111320.0 * math.cos(math.radians(lat)))
        pts.append([round(lon + dlon, 6), round(lat + dlat, 6)])
    return {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [pts]}}


@app.post("/run")
def run(req: RunRequest):
    t = {}
    t0 = time.time()
    p = doctrine.merged(req.thresholds)
    grid = data.Grid(req.lat, req.lon, req.radius_m)
    warnings = []

    # OSM in the background while the rasters download
    pool = cf.ThreadPoolExecutor(max_workers=2)
    osm_future = pool.submit(osm.fetch, grid.bounds_lonlat(), req.osm_wait_s)
    wc_future = pool.submit(data.worldcover, grid)
    try:
        dem = data.dem(grid)
    except Exception as ex:
        raise HTTPException(502, f"Elevation data unavailable: {ex}")
    t["dem_s"] = round(time.time() - t0, 1)
    try:
        dom, fr = wc_future.result()
    except Exception as ex:
        raise HTTPException(502, f"ESA WorldCover unavailable: {ex}")
    t["worldcover_s"] = round(time.time() - t0, 1)
    elements, osm_info = osm_future.result()
    t["osm_s"] = round(time.time() - t0, 1)
    if osm_info["warning"]:
        warnings.append(osm_info["warning"])
    o = osm.split(elements)
    t1 = time.time()

    disc = grid.disc
    slope = A.slope_percent(dem)
    tri = A.ruggedness(dem)

    # ---------------- Obstacles / MCOO inputs ----------------
    mounted = req.profile == "mounted"
    road_lines = [w["coords"] for w in o["roads"] if mounted is False or w["tags"].get("highway") != "path"]
    road_mask = A.burn_lines(grid, road_lines)
    bridge_mask = A.burn_lines(grid, [w["coords"] for w in o["bridges"]], width_cells=2)
    rivers = [w["coords"] for w in o["waterways"] if w["tags"].get("waterway") in ("river", "canal")]
    river_mask = A.burn_lines(grid, rivers, width_cells=2) & ~bridge_mask
    osm_water = A.burn_polygons(grid, [w["coords"] for w in o["water"]])
    water = (dom == 80) | (fr[80] >= 0.5) | osm_water | river_mask
    wetland = np.isin(dom, (90, 95))
    built = dom == 50
    s_res = p["slope_restricted_pct"] if mounted else p["dismounted_slope_restricted_pct"]
    s_sev = p["slope_severe_pct"] if mounted else p["dismounted_slope_severe_pct"]
    slope_cls = A.slope_class(slope, s_res, s_sev)
    lc_cls = A.landcover_class(dom, fr, p, req.profile)
    mob = A.mcoo(slope_cls, lc_cls, water, road_mask, bridge_mask, int(p["roads_unrestricted"]))

    # ---------------- O: observation ----------------
    centre = (grid.n // 2, grid.n // 2)
    peaks, hi = A.peak_candidates(grid, dem, p)
    vis_click = A.viewshed(grid, dem, *centre, req.observer_h, req.target_h, req.radius_m)
    vis_high = A.viewshed(grid, dem, *hi, req.observer_h, req.target_h, req.radius_m * 2) & disc
    vis = vis_high if req.observer_at == "high" else vis_click
    t["viewshed_s"] = round(time.time() - t1, 1)

    # ---------------- A: avenues of approach ----------------
    aas = A.avenues(grid, mob, p)
    t["avenues_s"] = round(time.time() - t1, 1)

    # ---------------- C: cover & concealment ----------------
    tree90 = ndimage.uniform_filter(fr[10], 3)
    built90 = ndimage.uniform_filter(fr[50], 3)
    cov = A.cover(slope, tree90, built90, p)
    con = A.concealment(dom, tree90, built90, p)

    # ---------------- K: key terrain candidates ----------------
    kt = []

    def add_kt(kind, lon, lat, name, rationale, r, c, extra=None):
        d = float(grid.dist[r, c]) if 0 <= r < grid.n and 0 <= c < grid.n else None
        el = float(dem[r, c]) if d is not None and not np.isnan(dem[r, c]) else None
        props = {"kind": kind, "name": name, "rationale": rationale,
                 "elevation_m": round(el) if el is not None else None,
                 "distance_m": round(d) if d is not None else None,
                 "bearing_deg": round(A.bearing_deg(grid, r, c)) if d else None}
        props.update(extra or {})
        kt.append(R.point_feature(lon, lat, props))

    centre_el = float(dem[centre]) if not np.isnan(dem[centre]) else 0.0
    for i, (prom, el, r, c) in enumerate(peaks):
        full = A.viewshed(grid, dem, r, c, req.observer_h, req.target_h, req.radius_m * 2)
        v = full & disc
        sees_obj = bool(full[centre])
        lon, lat = grid.rc_to_lonlat(r, c)
        is_hi = (r, c) == tuple(hi)
        add_kt("high ground", lon, lat,
               ("Dominant high point" if is_hi else ("Click point is itself a high point" if grid.dist[r, c] < 150
                                                      else f"High point {i + 1}")) + f" ({el:.0f} m)",
               f"{'Highest ground in the circle. ' if is_hi else ''}Local prominence ~{prom:.0f} m, "
               f"{el - centre_el:+.0f} m relative to the click point; sees {_pct(v, disc)} % of the circle"
               f"{' and the click point' if sees_obj else ' but NOT the click point'} "
               f"(observer {req.observer_h:g} m, target {req.target_h:g} m). High ground that dominates an area "
               f"with good observation and fields of fire can be key terrain (ATP 2-01.3 para 4-28).",
               r, c, {"pct_visible": _pct(v, disc), "sees_click_point": sees_obj, "prominence_m": round(float(prom))})
    seen_b = []
    for b in o["bridges"]:
        mid = b["coords"][len(b["coords"]) // 2]
        r, c = grid.lonlat_to_rc(*mid)
        if not (0 <= r < grid.n and 0 <= c < grid.n and disc[r, c]):
            continue
        if any(math.hypot(r - r2, c - c2) * data.RES < 300 for r2, c2 in seen_b):
            continue
        seen_b.append((r, c))
        what = b["tags"].get("highway") or b["tags"].get("railway")
        crosses = "a mapped river/stream" if river_mask[max(r - 3, 0):r + 4, max(c - 3, 0):c + 4].any() else "a gap"
        add_kt("bridge", mid[0], mid[1], f"Bridge ({what}{', ' + b['tags']['name'] if 'name' in b['tags'] else ''})",
               f"Carries a {what} across {crosses}. Control of a bridge may equate to control over an avenue of "
               f"approach (ATP 2-01.3 para 4-29).", r, c)
    for j in A.road_junctions(o["roads"], grid)[:6]:
        add_kt("road junction", j["lon"], j["lat"], f"Road junction ({j['arms']} arms)",
               "Intersection of major roads; intersections and choke points can be key terrain "
               "(ATP 2-01.3 para 4-29).", j["r"], j["c"])
    for a in o["airfields"]:
        r, c = grid.lonlat_to_rc(a["lon"], a["lat"])
        if 0 <= r < grid.n and 0 <= c < grid.n and disc[r, c]:
            add_kt("airfield", a["lon"], a["lat"], f"{a['tags'].get('aeroway')}: {a['tags'].get('name', 'unnamed')}",
                   "Airfield/landing site: aerial port of entry, resupply and medevac node; infrastructure can be "
                   "key terrain (ATP 2-01.3 para 4-29).", r, c)
    seen_ck = []
    for av in aas:  # narrowest stretch of each avenue = choke-point candidate
        if av["narrowest_rc"] and av["min_width_m"] < p["corridor_width_company_m"]:
            r, c = av["narrowest_rc"]
            if any(math.hypot(r - r2, c - c2) * data.RES < 400 for r2, c2 in seen_ck):
                continue
            seen_ck.append((r, c))
            lon, lat = grid.rc_to_lonlat(r, c)
            add_kt("choke point", lon, lat, f"Choke point on {av['direction']} approach (~{av['narrowest_m']} m wide)",
                   f"Narrowest unrestricted ground on the least-cost {av['direction']} approach is ~{av['narrowest_m']} m "
                   f"(10th-percentile width along the route {av['min_width_m']} m), below the "
                   f"{p['corridor_width_company_m']:.0f} m typical company mobility-corridor width (ATP 2-01.3 "
                   f"Table 4-2); choke points can be key terrain (para 4-29).", r, c)

    # ---------------- outputs ----------------
    rid = uuid.uuid4().hex
    out_dir = os.path.join(RESULTS, rid)
    os.makedirs(out_dir)
    layers = {}

    def layer(name, bounds, legend, title):
        layers[name] = {"url": f"results/{rid}/{name}.png", "bounds": bounds, "legend": legend, "title": title}

    o_arr = np.where(vis, 1, 0).astype("uint8")
    layer("observation", R.class_png(grid, o_arr, {1: (0, 210, 0, 110), 0: (210, 0, 0, 80)},
                                     f"{out_dir}/observation.png"),
          [["#00d200", "visible (line of sight)"], ["#d20000", "dead space"]],
          f"Viewshed from {'dominant high point' if req.observer_at == 'high' else 'click point'}")
    obs = np.zeros(mob.shape, "uint8")
    obs[slope_cls == 1] = 1
    obs[(lc_cls >= 1) & (dom == 10)] = 5
    obs[(lc_cls >= 1) & built] = 6
    obs[slope_cls == 2] = 2
    obs[wetland] = 4
    obs[water] = 3
    layer("obstacles", R.class_png(grid, obs, {1: (255, 200, 0, 120), 2: (220, 30, 30, 150), 3: (30, 110, 255, 180),
                                               4: (0, 170, 170, 160), 5: (0, 90, 0, 110), 6: (40, 40, 40, 130)},
                                   f"{out_dir}/obstacles.png"),
          [["#ffc800", f"slope {s_res:g}-{s_sev:g} % (restricted)"], ["#dc1e1e", f"slope > {s_sev:g} % (severely restricted)"],
           ["#1e6eff", "water (WorldCover/OSM, rivers)"], ["#00aaaa", "wetland"],
           ["#005a00", "forest (restricts this profile)"], ["#282828", "built-up (restricts this profile)"]],
          "Obstacles")
    layer("cover", R.class_png(grid, cov, {2: (40, 60, 200, 150), 1: (120, 160, 255, 110), 0: (255, 255, 255, 0)},
                               f"{out_dir}/cover.png"),
          [["#283cc8", "good (Table B-3)"], ["#78a0ff", "fair"], ["transparent", "poor"]], "Cover (flat-trajectory)")
    layer("concealment", R.class_png(grid, con, {1: (255, 255, 150, 80), 2: (180, 220, 120, 120),
                                                  3: (90, 170, 60, 150), 4: (20, 110, 20, 180)},
                                     f"{out_dir}/concealment.png"),
          [["#ffff96", "poor"], ["#b4dc78", "fair"], ["#5aaa3c", "good"], ["#146e14", "excellent"]],
          "Concealment (aerial, Table B-4)")
    layer("mcoo", R.mcoo_png(grid, mob, water, built, f"{out_dir}/mcoo.png"),
          [["hatch-1", "restricted (green diagonal)"], ["hatch-2", "severely restricted (green crosshatch)"],
           ["#1e6eff", "hydrology"], ["#141414", "built-up"], ["transparent", "unrestricted"]],
          f"MCOO ({req.profile})")

    def lonlat_path(rows, cols, step=3):
        idx = list(range(0, len(rows), step)) + [len(rows) - 1]
        return [grid.rc_to_lonlat(int(rows[i]), int(cols[i])) for i in idx]

    def drape(coords, spacing=45.0):
        """
        Densify a lon/lat line to ~`spacing` m and attach DEM elevation to every vertex. The globe uses the
        z values to draw lines on top of (vertically exaggerated) terrain; Cesium's clamp-to-ground lines
        disappear on high terrain when exaggeration is on.
        """
        if len(coords) < 2:
            return coords
        pts = grid.to_utm.TransformPoints([(c[0], c[1]) for c in coords])
        xs, ys = [], []
        for (x1, y1, *_), (x2, y2, *_) in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(x2 - x1, y2 - y1) // spacing))
            for k in range(n):
                xs.append(x1 + (x2 - x1) * k / n); ys.append(y1 + (y2 - y1) * k / n)
        xs.append(pts[-1][0]); ys.append(pts[-1][1])
        xs, ys = np.array(xs), np.array(ys)
        rr = np.clip(((grid.ymax - ys) // data.RES).astype(int), 0, grid.n - 1)
        cc = np.clip(((xs - grid.xmin) // data.RES).astype(int), 0, grid.n - 1)
        zz = np.nan_to_num(dem[rr, cc], nan=float(np.nanmean(dem)))
        geo = grid.to_geo.TransformPoints(list(zip(xs.tolist(), ys.tolist())))
        return [(g[0], g[1], float(z)) for g, z in zip(geo, zz)]

    def clean(a):
        return {k: v for k, v in a.items() if k not in ("rows", "cols", "narrowest_rc")}

    av_feats = [R.line_feature(drape(lonlat_path(a["rows"], a["cols"]), 30.0), clean(a)) for a in aas]
    vectors = {
        "aoi": {"type": "FeatureCollection", "features": [R.line_feature(
            drape(_circle(req.lat, req.lon, req.radius_m)["geometry"]["coordinates"][0], 60.0), {"kind": "analysis circle"})]},
        "avenues": R.geojson(av_feats, f"{out_dir}/avenues.geojson"),
        "key_terrain": R.geojson(kt, f"{out_dir}/key_terrain.geojson"),
        "roads": R.geojson([R.line_feature(drape(w["coords"]), {"highway": w["tags"].get("highway"),
                                                         "name": w["tags"].get("name"), "bridge": w["tags"].get("bridge")})
                            for w in o["roads"]], f"{out_dir}/roads.geojson"),
        "rail": R.geojson([R.line_feature(drape(w["coords"]), {"railway": w["tags"].get("railway"), "name": w["tags"].get("name")})
                           for w in o["rail"]], f"{out_dir}/rail.geojson"),
        "waterways": R.geojson([R.line_feature(drape(w["coords"]), {"waterway": w["tags"].get("waterway"),
                                                             "name": w["tags"].get("name")})
                                for w in o["waterways"]], f"{out_dir}/waterways.geojson"),
    }

    # ---------------- numbers ----------------
    area_km2 = math.pi * (req.radius_m / 1000) ** 2
    road_len = 0.0
    for w in o["roads"]:
        cs = w["coords"]
        for (x1, y1), (x2, y2) in zip(cs, cs[1:]):
            road_len += math.hypot((x2 - x1) * 111.32 * math.cos(math.radians(y1)), (y2 - y1) * 110.57)
    hi_lon, hi_lat = grid.rc_to_lonlat(*hi)
    summary = {
        "observation": {
            "pct_visible": _pct(vis, disc),
            "pct_visible_from_click": _pct(vis_click, disc),
            "pct_visible_from_high_point": _pct(vis_high, disc),
            "high_point": {"lon": round(hi_lon, 5), "lat": round(hi_lat, 5), "elevation_m": round(float(dem[hi])),
                           "distance_m": round(float(grid.dist[hi])), "bearing_deg": round(A.bearing_deg(grid, *hi))},
            "click_elevation_m": round(centre_el),
            "relief_m": round(float(np.nanmax(dem[disc]) - np.nanmin(dem[disc]))),
            "tri_mean_m": round(float(np.nanmean(tri[disc])), 1),
        },
        "mobility": {
            "profile": req.profile,
            "pct_unrestricted": _pct(mob == 0, disc), "pct_restricted": _pct(mob == 1, disc),
            "pct_severe": _pct(mob == 2, disc),
            "slope_only": {"pct_lt": _pct(slope_cls == 0, disc), "pct_mid": _pct(slope_cls == 1, disc),
                           "pct_gt": _pct(slope_cls == 2, disc), "thresholds_pct": [s_res, s_sev]},
            "pct_water": _pct(water, disc), "pct_wetland": _pct(wetland, disc),
            "pct_forest": _pct(dom == 10, disc), "pct_builtup": _pct(built, disc),
        },
        "avenues": [clean(a) for a in aas],
        "osm": {"roads": len(o["roads"]), "rail": len(o["rail"]), "waterways": len(o["waterways"]),
                "bridges": len(o["bridges"]), "airfields": len(o["airfields"]),
                "road_density_km_per_km2": round(road_len / (4 * (grid.radius / 1000 + 0.06) ** 2), 2),
                "source": osm_info["source"]},
        "cover": {"pct_good": _pct(cov == 2, disc), "pct_fair": _pct(cov == 1, disc), "pct_poor": _pct(cov == 0, disc)},
        "concealment": {f"pct_{n}": _pct(con == i, disc) for i, n in enumerate(["none", "poor", "fair", "good", "excellent"])},
        "key_terrain_count": len(kt),
    }
    t["compute_s"] = round(time.time() - t1, 1)
    t["total_s"] = round(time.time() - t0, 1)
    result = {
        "id": rid, "request": req.model_dump(), "params": p, "summary": summary, "layers": layers,
        "vectors": vectors, "warnings": warnings, "timings": t,
        "aoi": _circle(req.lat, req.lon, req.radius_m),
        "osm_pending": osm_info["pending"], "osm_key": osm_info["key"],
        "data_sources": {
            "dem": "Copernicus DEM GLO-30 (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018, "
                   "provided under COPERNICUS by the European Union and ESA",
            "landcover": "ESA WorldCover 10 m 2021 v200, CC BY 4.0",
            "osm": "(c) OpenStreetMap contributors, ODbL",
        },
        "caveat": "DEM (2011-2015 acquisitions), ESA WorldCover (2021) and OpenStreetMap (today) describe the modern "
                  "landscape, not the terrain at the time of the battle. Candidates only; the analyst decides.",
    }
    # class rasters kept for the GeoPackage export (polygonised on demand)
    import export as X
    X.save_raster(grid, np.where(disc, mob, 255).astype("uint8"), f"{out_dir}/mcoo.tif")
    X.save_raster(grid, np.where(disc, vis.astype("uint8"), 255).astype("uint8"), f"{out_dir}/observation.tif")
    json.dump(result, open(f"{out_dir}/result.json", "w"))
    pool.shutdown(wait=False)
    return result


def _load(rid):
    if not rid.isalnum():
        raise HTTPException(400, "bad id")
    path = os.path.join(RESULTS, rid, "result.json")
    if not os.path.exists(path):
        raise HTTPException(404, "analysis not found (results are kept in the cache volume)")
    return json.load(open(path))


@app.post("/save")
def save(req: SaveRequest):
    res = _load(req.id)
    db.save(res, req.notes, req.title or (res["request"].get("battle_name") or "OAKOC analysis"))
    return {"saved": True, "id": req.id, "layer": "milhist:oakoc_analyses"}


@app.get("/osm_ready/{key}")
def osm_ready(key: str):
    """The globe polls this after a run that came back without OSM (Overpass slow) and re-runs when ready."""
    if not key.isalnum():
        raise HTTPException(400, "bad key")
    return {"ready": osm.is_cached(key)}


@app.get("/saved")
def saved():
    return db.list_saved()


@app.get("/export/{name}")
def export(name: str):
    """GeoPackage or GeoJSON of the analysis vectors + polygonised MCOO / viewshed classes."""
    import export as X
    rid, _, ext = name.partition(".")
    res = _load(rid)
    if ext not in ("gpkg", "geojson"):
        raise HTTPException(400, "use .gpkg or .geojson")
    path = X.build(res, os.path.join(RESULTS, rid), ext)
    media = "application/geopackage+sqlite3" if ext == "gpkg" else "application/geo+json"
    return FileResponse(path, media_type=media, filename=f"oakoc_{rid[:8]}.{ext}")
