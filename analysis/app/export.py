"""GeoPackage / GeoJSON export of one analysis (vectors + polygonised MCOO and viewshed)."""
import json
import os

from osgeo import gdal, ogr, osr

LABELS = {
    "mcoo": {0: "unrestricted", 1: "restricted", 2: "severely restricted"},
    "observation": {0: "dead space", 1: "visible"},
}


def save_raster(grid, arr, path):
    ds = gdal.GetDriverByName("GTiff").Create(path, grid.n, grid.n, 1, gdal.GDT_Byte, ["COMPRESS=DEFLATE"])
    ds.SetGeoTransform(grid.gt); ds.SetProjection(grid.srs.ExportToWkt())
    b = ds.GetRasterBand(1); b.WriteArray(arr); b.SetNoDataValue(255); ds = None


def _polygonize(tif, name, out_ds):
    """Sieve tiny specks (< 8 cells), polygonise, reproject to EPSG:4326 into out_ds layer `name`."""
    src = gdal.Open(tif)
    mem = gdal.GetDriverByName("MEM").CreateCopy("", src)
    band = mem.GetRasterBand(1)
    gdal.SieveFilter(band, band.GetMaskBand(), band, 8, 8)
    srs = osr.SpatialReference(wkt=src.GetProjection())
    vds = ogr.GetDriverByName("Memory").CreateDataSource("v") if ogr.GetDriverByName("Memory") \
        else gdal.GetDriverByName("MEM").CreateVector("")
    lyr = vds.CreateLayer(name, srs, ogr.wkbPolygon)
    lyr.CreateField(ogr.FieldDefn("class", ogr.OFTInteger))
    gdal.Polygonize(band, band.GetMaskBand(), lyr, 0)
    lyr.CreateField(ogr.FieldDefn("label", ogr.OFTString))
    for f in lyr:
        f.SetField("label", LABELS[name].get(f.GetField("class"), "")); lyr.SetFeature(f)
    gdal.VectorTranslate(out_ds, vds, layerName=name, dstSRS="EPSG:4326", accessMode="append",
                         format="GPKG" if out_ds.endswith(".gpkg") else "GeoJSON")


def build(res, folder, ext):
    path = os.path.join(folder, f"oakoc_{res['id'][:8]}.{ext}")
    if os.path.exists(path):
        os.remove(path)
    if ext == "gpkg":
        for name in ("key_terrain", "avenues", "roads", "rail", "waterways"):
            src = os.path.join(folder, f"{name}.geojson")
            if os.path.exists(src) and json.load(open(src))["features"]:
                gdal.VectorTranslate(path, src, layerName=name, accessMode="append", format="GPKG")
        aoi = os.path.join(folder, "aoi.geojson")
        aoi_fc = res["aoi"].copy(); aoi_fc["properties"] = {
            "id": res["id"], "lat": res["request"]["lat"], "lon": res["request"]["lon"],
            "radius_m": res["request"]["radius_m"], "profile": res["request"]["profile"],
            "summary_json": json.dumps(res["summary"]), "params_json": json.dumps(res["params"]),
            "caveat": res["caveat"]}
        json.dump({"type": "FeatureCollection", "features": [aoi_fc]}, open(aoi, "w"))
        gdal.VectorTranslate(path, aoi, layerName="aoi", accessMode="append", format="GPKG")
        for name in ("mcoo", "observation"):
            _polygonize(os.path.join(folder, f"{name}.tif"), name, path)
        return path
    # GeoJSON: one collection, each feature tagged with its layer
    feats = []
    for name in ("key_terrain", "avenues", "roads", "rail", "waterways"):
        for f in json.load(open(os.path.join(folder, f"{name}.geojson")))["features"]:
            f["properties"]["layer"] = name; feats.append(f)
    a = res["aoi"].copy(); a["properties"] = {"layer": "aoi", "summary": res["summary"], "caveat": res["caveat"]}
    feats.append(a)
    for name in ("mcoo", "observation"):
        tmp = os.path.join(folder, f"_{name}.geojson")
        if os.path.exists(tmp):
            os.remove(tmp)
        _polygonize(os.path.join(folder, f"{name}.tif"), name, tmp)
        for f in json.load(open(tmp))["features"]:
            f["properties"]["layer"] = name; feats.append(f)
    json.dump({"type": "FeatureCollection", "features": feats}, open(path, "w"))
    return path
