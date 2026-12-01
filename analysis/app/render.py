"""
Turn class rasters into transparent PNG overlays in EPSG:4326 that Cesium drapes on the globe
(SingleTileImageryProvider + rectangle), and vectors into GeoJSON.

MCOO symbology follows ATP 2-01.3 Table 4-4 / para 4-46: restricted = green diagonal lines,
severely restricted = green crosshatch, hydrology = blue, key terrain = purple, built-up = black.
"""
import json

import numpy as np
from osgeo import gdal

OUT_PX = 900  # output width/height in pixels (approx)


def _to_wgs84(grid, arr, nodata=255):
    """Warp a uint8 class raster from the UTM grid to EPSG:4326 (nearest neighbour)."""
    src = grid.mem(arr.astype("uint8"), dtype=gdal.GDT_Byte, nodata=nodata)
    w, s, e, n = grid.bounds_lonlat()
    dst = gdal.Warp("", src, format="MEM", dstSRS="EPSG:4326", outputBounds=(w, s, e, n),
                    width=OUT_PX, height=OUT_PX, resampleAlg="near", srcNodata=nodata, dstNodata=nodata)
    return dst.GetRasterBand(1).ReadAsArray(), [w, s, e, n]


def _write_png(rgba, path):
    h, w, _ = rgba.shape
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 4, gdal.GDT_Byte)
    for i in range(4):
        mem.GetRasterBand(i + 1).WriteArray(rgba[:, :, i])
    gdal.GetDriverByName("PNG").CreateCopy(path, mem)


def class_png(grid, arr, colors, path, outside=None):
    """
    arr: uint8 classes on the grid; colors: {class: (r,g,b,a)}; cells outside the analysis circle are
    transparent. Returns lon/lat bounds [w,s,e,n].
    """
    a = arr.astype("uint8").copy()
    a[~grid.disc] = 255
    cls, bounds = _to_wgs84(grid, a)
    rgba = np.zeros(cls.shape + (4,), "uint8")
    for k, col in colors.items():
        rgba[cls == k] = col
    _write_png(rgba, path)
    return bounds


def mcoo_png(grid, mob, water, built, path):
    """MCOO with doctrinal hatching (green diagonal = restricted, green crosshatch = severely restricted)."""
    code = mob.astype("uint8").copy()           # 0,1,2
    code[built & (mob < 2)] = 3                  # built-up shown separately (black tint)
    code[water] = 4                              # hydrology (blue)
    code[~grid.disc] = 255
    cls, bounds = _to_wgs84(grid, code)
    h, w = cls.shape
    yy, xx = np.mgrid[0:h, 0:w]
    diag = ((xx + yy) % 10) < 2                  # "/" lines every 10 px
    anti = ((xx - yy) % 10) < 2                  # "\" lines
    green = (0, 150, 0, 235)
    rgba = np.zeros((h, w, 4), "uint8")
    rgba[cls == 2] = (0, 110, 0, 60)            # light fill so severely restricted reads as an area
    rgba[(cls == 2) & (diag | anti)] = green
    rgba[(cls == 1) & diag] = green
    rgba[cls == 3] = (20, 20, 20, 110)
    rgba[cls == 4] = (30, 110, 255, 170)
    _write_png(rgba, path)
    return bounds


def geojson(features, path):
    fc = {"type": "FeatureCollection", "features": features}
    with open(path, "w") as f:
        json.dump(fc, f)
    return fc


def line_feature(coords, props):
    """coords: (lon, lat) or (lon, lat, z) tuples. z (DEM metres) lets the globe draw lines on exaggerated terrain."""
    return {"type": "Feature", "properties": props,
            "geometry": {"type": "LineString",
                         "coordinates": [[round(p[0], 6), round(p[1], 6)] + ([round(p[2], 1)] if len(p) > 2 else [])
                                         for p in coords]}}


def point_feature(lon, lat, props):
    return {"type": "Feature", "properties": props,
            "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]}}
