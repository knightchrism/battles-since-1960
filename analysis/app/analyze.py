"""
OAKOC computations on the analysis grid. Each function is small and documented so the method can be
checked against the doctrine notes in doctrine.py. All rasters are numpy arrays on data.Grid (UTM, 30 m).

Mobility class codes used throughout:  0 = unrestricted, 1 = restricted, 2 = severely restricted
(ATP 2-01.3 para 4-46).
"""
import math

import numpy as np
from osgeo import gdal, ogr
from scipy import ndimage
from skimage.graph import MCP_Geometric

from data import RES

# ---------------------------------------------------------------------------------------------
# Terrain basics
# ---------------------------------------------------------------------------------------------
def slope_percent(dem):
    """Percent slope = rise / run * 100 (ATP 3-34.80 para B-18), central differences on 30 m cells."""
    d = np.where(np.isnan(dem), np.nanmean(dem), dem)
    gy, gx = np.gradient(d, RES)
    return (np.hypot(gx, gy) * 100.0).astype("float32")


def ruggedness(dem):
    """Terrain Ruggedness Index (Riley 1999): mean absolute difference to the 8 neighbours (m)."""
    d = np.where(np.isnan(dem), np.nanmean(dem), dem)
    pad = np.pad(d, 1, mode="edge")
    acc = np.zeros_like(d)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                acc += np.abs(pad[1 + dy:1 + dy + d.shape[0], 1 + dx:1 + dx + d.shape[1]] - d)
    return acc / 8.0


# ---------------------------------------------------------------------------------------------
# O - Observation and fields of fire: GDAL viewshed
# ---------------------------------------------------------------------------------------------
def viewshed(grid, dem, r, c, observer_h, target_h, max_dist):
    """
    Boolean visibility from cell (r, c) using gdal.ViewshedGenerate (standard line-of-sight algorithm with
    earth curvature and the default 0.85714 refraction coefficient). Observer height is above ground; target
    height is the height of the object we want to see (2 m ~ a standing soldier).
    """
    src = grid.mem(np.where(np.isnan(dem), -32767, dem).astype("float32"), nodata=-32767)
    x, y = grid.rc_to_xy(r, c)
    out = gdal.ViewshedGenerate(src.GetRasterBand(1), "MEM", "", [], x, y, float(observer_h), float(target_h),
                                255, 0, 0, 0, 0.85714, gdal.GVM_Edge, float(max_dist))
    # GDAL crops the output to the max-distance window, so paste it back into a full-size grid
    vis = out.GetRasterBand(1).ReadAsArray() == 255
    gt = out.GetGeoTransform()
    c0 = int(round((gt[0] - grid.gt[0]) / RES))
    r0 = int(round((grid.gt[3] - gt[3]) / RES))
    full = np.zeros((grid.n, grid.n), bool)
    rs, cs = max(r0, 0), max(c0, 0)
    re_, ce = min(r0 + vis.shape[0], grid.n), min(c0 + vis.shape[1], grid.n)
    full[rs:re_, cs:ce] = vis[rs - r0:re_ - r0, cs - c0:ce - c0]
    return full


# ---------------------------------------------------------------------------------------------
# Mobility (obstacles + MCOO)
# ---------------------------------------------------------------------------------------------
def slope_class(slope, restricted_pct, severe_pct):
    """0/1/2 from percent slope. Mounted defaults are ATP 2-01.3 Table B-2 (<30, 30-45, >45 %)."""
    cls = np.zeros(slope.shape, "uint8")
    cls[slope >= restricted_pct] = 1
    cls[slope > severe_pct] = 2
    return cls


def landcover_class(dom, fr, p, profile):
    """0/1/2 from ESA WorldCover dominant class using the adjustable landcover rules in doctrine.py."""
    m = profile == "mounted"
    cls = np.zeros(dom.shape, "uint8")
    cls[dom == 10] = int(p["lc_tree_mounted"] if m else p["lc_tree_dismounted"])
    cls[np.isin(dom, (90, 95))] = int(p["lc_wetland_mounted"] if m else p["lc_wetland_dismounted"])
    cls[dom == 50] = int(p["lc_builtup_mounted"] if m else p["lc_builtup_dismounted"])
    cls[dom == 70] = int(p["lc_snow"])
    cls[(dom == 80) | (fr[80] >= 0.5)] = int(p["lc_water"])
    return cls


def mem_vector():
    """In-memory OGR datasource (driver is called 'Memory' in older GDAL, 'MEM' in 3.11+)."""
    drv = ogr.GetDriverByName("Memory")
    if drv is not None:
        return drv.CreateDataSource("mem")
    return gdal.GetDriverByName("MEM").CreateVector("")


def burn_lines(grid, lines, width_cells=1):
    """Rasterise lon/lat polylines onto the grid (boolean). Used for roads, rivers, bridges."""
    mask = np.zeros((grid.n, grid.n), bool)
    if not lines:
        return mask
    ds = grid.mem(np.zeros((grid.n, grid.n), "uint8"), dtype=gdal.GDT_Byte)
    src = mem_vector()
    lyr = src.CreateLayer("l", grid.srs, ogr.wkbLineString)
    for coords in lines:
        g = ogr.Geometry(ogr.wkbLineString)
        for lon, lat in coords:
            x, y, _ = grid.to_utm.TransformPoint(lon, lat)
            g.AddPoint_2D(x, y)
        f = ogr.Feature(lyr.GetLayerDefn()); f.SetGeometry(g); lyr.CreateFeature(f)
    gdal.RasterizeLayer(ds, [1], lyr, burn_values=[1], options=["ALL_TOUCHED=TRUE"])
    mask = ds.GetRasterBand(1).ReadAsArray().astype(bool)
    if width_cells > 1:
        mask = ndimage.binary_dilation(mask, iterations=width_cells - 1)
    return mask


def burn_polygons(grid, polys):
    """Rasterise closed lon/lat rings (OSM water bodies)."""
    ds = grid.mem(np.zeros((grid.n, grid.n), "uint8"), dtype=gdal.GDT_Byte)
    if not polys:
        return np.zeros((grid.n, grid.n), bool)
    src = mem_vector()
    lyr = src.CreateLayer("p", grid.srs, ogr.wkbPolygon)
    for coords in polys:
        if len(coords) < 4 or coords[0] != coords[-1]:
            continue
        ring = ogr.Geometry(ogr.wkbLinearRing)
        for lon, lat in coords:
            x, y, _ = grid.to_utm.TransformPoint(lon, lat)
            ring.AddPoint_2D(x, y)
        g = ogr.Geometry(ogr.wkbPolygon); g.AddGeometry(ring)
        f = ogr.Feature(lyr.GetLayerDefn()); f.SetGeometry(g); lyr.CreateFeature(f)
    gdal.RasterizeLayer(ds, [1], lyr, burn_values=[1])
    return ds.GetRasterBand(1).ReadAsArray().astype(bool)


def mcoo(slope_cls, lc_cls, water_mask, road_mask, bridge_mask, roads_unrestricted):
    """
    Combined mobility class = worst of (slope class, landcover class); mapped water is severely restricted;
    roads and bridges (if enabled) are unrestricted because they carry movement across the restriction.
    """
    cls = np.maximum(slope_cls, lc_cls)
    cls[water_mask] = 2
    if roads_unrestricted:
        cls[road_mask] = 0
        cls[bridge_mask] = 0
    return cls


# ---------------------------------------------------------------------------------------------
# A - Avenues of approach: least-cost paths to the clicked point
# ---------------------------------------------------------------------------------------------
DIRS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def avenues(grid, mob, p):
    """
    Treat the clicked point as the objective (para 4-21: an avenue of approach leads to the objective or
    key terrain). Build a cost surface from the mobility classes, run one least-cost (Dijkstra) search from the
    objective, and trace the cheapest path back to 8 points on the edge of the analysis circle (N, NE, ...).
    For each path we report length, share of each mobility class, and the narrowest stretch of unrestricted
    ground it uses (2 x distance to the nearest restricted cell), compared with the ATP 2-01.3 Table 4-2
    typical corridor widths.
    """
    cost = np.choose(mob, [p["cost_unrestricted"], p["cost_restricted"], p["cost_severe"]]).astype("float64")
    cost[~grid.disc] = 1e6  # stay inside the circle
    centre = (grid.n // 2, grid.n // 2)
    mcp = MCP_Geometric(cost, fully_connected=True)
    cum, _ = mcp.find_costs([centre])
    free = mob == 0
    width = 2.0 * ndimage.distance_transform_edt(free) * RES  # local corridor width (m) on unrestricted cells
    out, seen = [], []
    r_edge = grid.radius / RES * 0.97
    for i, d in enumerate(DIRS):
        ang = math.radians(i * 45.0)  # 0 = north, clockwise
        er = int(round(centre[0] - r_edge * math.cos(ang)))
        ec = int(round(centre[1] + r_edge * math.sin(ang)))
        path = mcp.traceback((er, ec))
        rows = np.array([q[0] for q in path]); cols = np.array([q[1] for q in path])
        cells = set(zip(rows.tolist(), cols.tolist()))
        # skip near-duplicates (paths that share >80 % of cells with an earlier one)
        if any(len(cells & s) > 0.8 * len(cells) for s in seen):
            continue
        seen.append(cells)
        cls = mob[rows, cols]
        seg = np.hypot(np.diff(rows), np.diff(cols)) * RES
        length = float(seg.sum())
        # corridor width is judged on the approach itself: ignore the last 500 m at the objective (all paths
        # converge there) and the first 300 m at the circle edge
        dcen = grid.dist[rows, cols]
        judged = (cls == 0) & (dcen > 500) & (dcen < grid.radius - 300)
        w = width[rows, cols][judged]
        narrow = float(np.percentile(w, 10)) if w.size else 0.0
        k = None
        if w.size:
            wj = np.where(judged, width[rows, cols], np.inf)
            k = int(np.argmin(wj))
        out.append({
            "direction": d,
            "rows": rows, "cols": cols,
            "length_km": round(length / 1000, 2),
            "pct_unrestricted": round(100 * float((cls == 0).mean()), 1),
            "pct_restricted": round(100 * float((cls == 1).mean()), 1),
            "pct_severe": round(100 * float((cls == 2).mean()), 1),
            "min_width_m": round(narrow),
            "corridor_class": corridor_class(narrow, p),
            "cost": round(float(cum[er, ec]), 1),
            "narrowest_rc": (int(rows[k]), int(cols[k])) if k is not None else None,
            "narrowest_m": round(float(width[rows[k], cols[k]])) if k is not None else None,
        })
    return out


def corridor_class(width_m, p):
    """Largest echelon whose typical corridor width (ATP 2-01.3 Table 4-2) fits the narrowest stretch."""
    for name, key in (("division", "corridor_width_division_m"), ("brigade", "corridor_width_brigade_m"),
                      ("battalion", "corridor_width_battalion_m"), ("company", "corridor_width_company_m")):
        if width_m >= p[key]:
            return name
    return "below company (< %d m)" % p["corridor_width_company_m"]


# ---------------------------------------------------------------------------------------------
# K - Key terrain candidates
# ---------------------------------------------------------------------------------------------
def peak_candidates(grid, dem, p):
    """
    Local high points: cells that are the maximum within a 450 m window and inside the circle. Local prominence
    is approximated as peak elevation minus the lowest ground within 1 km (a true topographic prominence needs a
    much larger area). Ranked by prominence then elevation, keeping a minimum separation.
    """
    d = np.where(np.isnan(dem), -1e9, dem)
    peaks = (d == ndimage.maximum_filter(d, size=15)) & grid.disc
    k = int(1000 / RES) * 2 + 1
    low = ndimage.minimum_filter(np.where(np.isnan(dem), 1e9, dem), size=k)
    prom = d - low
    rr, cc = np.nonzero(peaks & (prom >= p["peak_min_prominence_m"]))
    order = sorted(zip(prom[rr, cc], d[rr, cc], rr, cc), key=lambda t: (-t[0], -t[1]))
    chosen = []
    sep = p["peak_min_separation_m"] / RES
    for pr, el, r, c in order:
        if all(math.hypot(r - r2, c - c2) >= sep for _, _, r2, c2 in chosen):
            chosen.append((pr, el, r, c))
        if len(chosen) >= int(p["max_peak_candidates"]):
            break
    # also make sure the single highest cell in the circle is present (dominant high point)
    hi = np.unravel_index(np.argmax(np.where(grid.disc, d, -1e9)), d.shape)
    if all(math.hypot(hi[0] - r2, hi[1] - c2) >= sep / 2 for _, _, r2, c2 in chosen):
        chosen.insert(0, (prom[hi], d[hi], hi[0], hi[1]))
    return chosen, hi


def bearing_deg(grid, r, c):
    """Grid bearing (deg from grid north, clockwise) from the centre to cell (r, c)."""
    dx = (c - grid.n // 2); dy = (grid.n // 2 - r)
    return (math.degrees(math.atan2(dx, dy)) + 360) % 360


def road_junctions(roads, grid):
    """OSM nodes shared by 3+ road ends/segments among major roads (motorway ... tertiary)."""
    from osm import MAJOR_ROADS
    count, where = {}, {}
    for w in roads:
        if w["tags"].get("highway") not in MAJOR_ROADS:
            continue
        nodes = w["nodes"]
        for i, nd in enumerate(nodes):
            # an interior node counts as 2 arms, an end node as 1
            arms = 1 if i in (0, len(nodes) - 1) else 2
            count[nd] = count.get(nd, 0) + arms
            where[nd] = w["coords"][i] if i < len(w["coords"]) else None
    out = []
    for nd, arms in count.items():
        if arms >= 3 and where.get(nd):
            lon, lat = where[nd]
            r, c = grid.lonlat_to_rc(lon, lat)
            if 0 <= r < grid.n and 0 <= c < grid.n and grid.disc[r, c]:
                out.append({"node": nd, "lon": lon, "lat": lat, "arms": arms, "r": r, "c": c})
    out.sort(key=lambda j: (-j["arms"], grid.dist[j["r"], j["c"]]))
    return out


# ---------------------------------------------------------------------------------------------
# C - Cover and concealment
# ---------------------------------------------------------------------------------------------
def cover(slope, tree90, built90, p):
    """
    Cover from flat-trajectory weapons, ATP 2-01.3 Table B-3. 2 = good, 1 = fair, 0 = poor.
    A cell takes the best category any factor gives (slope, canopy closure, roof coverage).
    """
    good = (slope > p["cover_good_slope_pct"]) | (tree90 * 100 > p["cover_good_canopy_pct"]) | \
           (built90 * 100 > p["cover_good_roof_pct"])
    fair = (slope >= p["cover_fair_slope_pct"]) | (tree90 > 0) | (built90 * 100 >= p["cover_fair_roof_pct"])
    out = np.zeros(slope.shape, "uint8")
    out[fair] = 1
    out[good] = 2
    return out


def concealment(dom, tree90, built90, p):
    """
    Concealment from aerial detection, ATP 2-01.3 Table B-4 bands on roof coverage (built-up share), and the
    same bands on tree canopy share (assumption). 0 none, 1 poor, 2 fair, 3 good, 4 excellent.
    """
    bands = p["conceal_bands_pct"]

    def band(x):
        return np.digitize(x * 100, bands).astype("uint8")  # 0..4

    out = band(built90)
    if p["conceal_bands_apply_to_canopy"]:
        out = np.maximum(out, band(tree90))
    low = np.isin(dom, (20, 30, 40))
    out[low] = np.maximum(out[low], int(p["conceal_lowveg_class"]))
    return out
