"""
Raster data access: Copernicus DEM GLO-30 and ESA WorldCover 2021, both public Cloud-Optimized GeoTIFFs
on AWS Open Data, read by window over HTTPS with GDAL (/vsicurl/). Nothing needs an account or key.

For each analysis we build a small metric grid (UTM, 30 m cells) around the clicked point and warp the
needed pieces of the global tiles onto it. Those AOI rasters are cached on disk (named volume /cache) so
re-running the same place is fast.
"""
import math
import os
import threading
import urllib.request

import numpy as np
from osgeo import gdal, osr

gdal.UseExceptions()

CACHE = os.environ.get("CACHE_DIR", "/cache")
RES = 30.0  # metres per cell (GLO-30 native resolution)

GLO30_BASE = "https://copernicus-dem-30m.s3.amazonaws.com"
WC_BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map"

_tile_list = None
_tile_lock = threading.Lock()


def utm_epsg(lat, lon):
    """EPSG code of the UTM zone containing lat/lon (326xx north, 327xx south)."""
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


class Grid:
    """A square analysis grid in UTM centred on the clicked point."""

    def __init__(self, lat, lon, radius_m):
        self.lat, self.lon, self.radius = lat, lon, radius_m
        self.epsg = utm_epsg(lat, lon)
        srs = osr.SpatialReference(); srs.ImportFromEPSG(self.epsg)
        geo = osr.SpatialReference(); geo.ImportFromEPSG(4326)
        for s in (srs, geo):
            s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)  # x=lon, y=lat
        self.srs, self.geo = srs, geo
        self.to_utm = osr.CoordinateTransformation(geo, srs)
        self.to_geo = osr.CoordinateTransformation(srs, geo)
        cx, cy, _ = self.to_utm.TransformPoint(lon, lat)
        half = math.ceil((radius_m + 2 * RES) / RES) * RES  # small pad beyond the radius
        # snap the centre to the 30 m lattice so cached rasters line up
        cx, cy = round(cx / RES) * RES, round(cy / RES) * RES
        self.cx, self.cy = cx, cy
        self.xmin, self.xmax, self.ymin, self.ymax = cx - half, cx + half, cy - half, cy + half
        self.n = int(round(2 * half / RES))  # rows = cols
        self.gt = (self.xmin, RES, 0.0, self.ymax, 0.0, -RES)
        # distance of every cell centre from the centre (metres) -> analysis disc mask
        idx = (np.arange(self.n) + 0.5) * RES
        xs = self.xmin + idx
        ys = self.ymax - idx
        X, Y = np.meshgrid(xs, ys)
        self.dist = np.hypot(X - cx, Y - cy)
        self.disc = self.dist <= radius_m

    # pixel <-> map helpers ---------------------------------------------------------------
    def rc_to_xy(self, r, c):
        return self.xmin + (c + 0.5) * RES, self.ymax - (r + 0.5) * RES

    def xy_to_rc(self, x, y):
        return int((self.ymax - y) // RES), int((x - self.xmin) // RES)

    def rc_to_lonlat(self, r, c):
        x, y = self.rc_to_xy(r, c)
        lon, lat, _ = self.to_geo.TransformPoint(x, y)
        return lon, lat

    def lonlat_to_rc(self, lon, lat):
        x, y, _ = self.to_utm.TransformPoint(lon, lat)
        return self.xy_to_rc(x, y)

    def bounds_lonlat(self):
        """Lon/lat bounding box of the grid (for Overpass)."""
        pts = [self.to_geo.TransformPoint(x, y) for x in (self.xmin, self.xmax) for y in (self.ymin, self.ymax)]
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)

    def key(self):
        return f"{self.epsg}_{int(self.cx)}_{int(self.cy)}_{self.n}"

    def mem(self, array, dtype=gdal.GDT_Float32, nodata=None):
        """Wrap a numpy array as an in-memory GDAL dataset on this grid."""
        ds = gdal.GetDriverByName("MEM").Create("", self.n, self.n, 1, dtype)
        ds.SetGeoTransform(self.gt); ds.SetProjection(self.srs.ExportToWkt())
        b = ds.GetRasterBand(1); b.WriteArray(array)
        if nodata is not None:
            b.SetNoDataValue(nodata)
        return ds


# ---------------------------------------------------------------------------------------------
# Copernicus DEM GLO-30
# ---------------------------------------------------------------------------------------------
def _glo30_tiles():
    """Set of tile names that exist in the bucket (ocean tiles do not). Cached on disk."""
    global _tile_list
    with _tile_lock:
        if _tile_list is None:
            path = os.path.join(CACHE, "glo30_tileList.txt")
            if not os.path.exists(path):
                os.makedirs(CACHE, exist_ok=True)
                with urllib.request.urlopen(f"{GLO30_BASE}/tileList.txt", timeout=30) as r:
                    open(path, "wb").write(r.read())
            _tile_list = set(open(path).read().split())
    return _tile_list


def _glo30_name(lat_floor, lon_floor):
    ns = "N" if lat_floor >= 0 else "S"
    ew = "E" if lon_floor >= 0 else "W"
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat_floor):02d}_00_{ew}{abs(lon_floor):03d}_00_DEM"


def _tiles_for(bounds, step):
    w, s, e, n = bounds
    for la in range(int(math.floor(s / step) * step), int(math.floor(n / step) * step) + step, step):
        for lo in range(int(math.floor(w / step) * step), int(math.floor(e / step) * step) + step, step):
            yield la, lo


def _warp(sources, dst, grid, resample, nodata, dtype, res=RES):
    gdal.Warp(dst, sources, format="GTiff", dstSRS=grid.srs.ExportToWkt(),
              outputBounds=(grid.xmin, grid.ymin, grid.xmax, grid.ymax), xRes=res, yRes=res,
              resampleAlg=resample, dstNodata=nodata, outputType=dtype, multithread=True,
              creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])


def dem(grid):
    """Elevation (m) on the grid, float32, NaN where no data. Returns (array, source_note)."""
    path = os.path.join(CACHE, "aoi", f"dem_{grid.key()}.tif")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tiles = _glo30_tiles()
        srcs = []
        for la, lo in _tiles_for(grid.bounds_lonlat(), 1):
            name = _glo30_name(la, lo)
            if name in tiles:
                srcs.append(f"/vsicurl/{GLO30_BASE}/{name}/{name}.tif")
        if not srcs:
            raise RuntimeError("No Copernicus GLO-30 tile covers this point (open ocean?)")
        tmp = path + ".part.tif"
        _warp(srcs, tmp, grid, "bilinear", -32767.0, gdal.GDT_Float32)
        os.replace(tmp, path)
    a = gdal.Open(path).ReadAsArray().astype("float32")
    a[a <= -32767] = np.nan
    return a


# ---------------------------------------------------------------------------------------------
# ESA WorldCover 2021 (10 m). Classes: 10 tree, 20 shrub, 30 grass, 40 crop, 50 built-up,
# 60 bare/sparse, 70 snow/ice, 80 permanent water, 90 herbaceous wetland, 95 mangroves, 100 moss/lichen
# ---------------------------------------------------------------------------------------------
WC_CLASSES = [10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100]


def worldcover(grid):
    """
    Returns (dominant_class[n,n] uint8, fractions{class: float32[n,n]}).
    WorldCover (10 m) is warped onto a 10 m grid with the same extent, then each 30 m cell gets the
    share of each class among its 3x3 sub-pixels, plus the dominant class.
    """
    path = os.path.join(CACHE, "aoi", f"wc_{grid.key()}.tif")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        srcs = []
        for la, lo in _tiles_for(grid.bounds_lonlat(), 3):
            ns = "N" if la >= 0 else "S"; ew = "E" if lo >= 0 else "W"
            url = f"/vsicurl/{WC_BASE}/ESA_WorldCover_10m_2021_v200_{ns}{abs(la):02d}{ew}{abs(lo):03d}_Map.tif"
            try:
                gdal.Open(url)  # missing tiles (open ocean) raise
                srcs.append(url)
            except RuntimeError:
                pass
        tmp = path + ".part.tif"
        if srcs:
            _warp(srcs, tmp, grid, "near", 0, gdal.GDT_Byte, res=RES / 3)
        else:  # all ocean: write water
            drv = gdal.GetDriverByName("GTiff")
            ds = drv.Create(tmp, grid.n * 3, grid.n * 3, 1, gdal.GDT_Byte)
            ds.SetGeoTransform((grid.xmin, RES / 3, 0, grid.ymax, 0, -RES / 3))
            ds.SetProjection(grid.srs.ExportToWkt()); ds.GetRasterBand(1).Fill(80); ds = None
        os.replace(tmp, path)
    wc10 = gdal.Open(path).ReadAsArray()
    n = grid.n
    blocks = wc10[: n * 3, : n * 3].reshape(n, 3, n, 3)
    fr = {c: (blocks == c).mean(axis=(1, 3)).astype("float32") for c in WC_CLASSES}
    stack = np.stack([fr[c] for c in WC_CLASSES])
    dom = np.array(WC_CLASSES, dtype="uint8")[stack.argmax(axis=0)]
    dom[stack.max(axis=0) == 0] = 0
    return dom, fr
