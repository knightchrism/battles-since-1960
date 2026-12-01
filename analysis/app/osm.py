"""
OpenStreetMap features from the public Overpass API, with an on-disk cache and polite retry/backoff.

We fetch, for the analysis box only:
  roads (motorway ... unclassified, track, path), railways, rivers/streams/canals/wadis, water bodies,
  bridges (ways tagged bridge=*), and airfields/helipads (aeroway=*).
If every Overpass server is busy we return no OSM data plus a warning; the rest of the analysis still runs.
OSM data (c) OpenStreetMap contributors, ODbL.
"""
import concurrent.futures as cf
import hashlib
import threading
import json
import os
import time

import requests

CACHE = os.environ.get("CACHE_DIR", "/cache")
SERVERS = [s.strip() for s in os.environ.get(
    "OVERPASS_URLS", "https://overpass-api.de/api/interpreter,https://overpass.private.coffee/api/interpreter,"
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
).split(",") if s.strip()]
USER_AGENT = "battles-geoserver-oakoc/1.0 (personal GIS analysis; https://github.com/)"
CACHE_DAYS = 30

ROAD_CLASSES = ("motorway|motorway_link|trunk|trunk_link|primary|primary_link|secondary|secondary_link|"
                "tertiary|tertiary_link|unclassified|track|path")
MAJOR_ROADS = {"motorway", "trunk", "primary", "secondary", "tertiary",
               "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}


def _query(bbox):
    w, s, e, n = bbox
    b = f"{s:.5f},{w:.5f},{n:.5f},{e:.5f}"
    return f"""[out:json][timeout:80];
(
  way["highway"~"^({ROAD_CLASSES})$"]({b});
  way["railway"~"^(rail|light_rail|narrow_gauge|subway)$"]({b});
  way["waterway"~"^(river|stream|canal|wadi|drain)$"]({b});
  way["natural"="water"]({b});
  nwr["aeroway"~"^(aerodrome|airstrip|helipad|heliport)$"]({b});
);
out body geom qt;"""


# In-flight downloads, keyed by query hash, so repeated clicks do not hammer Overpass.
_inflight = {}
_lock = threading.Lock()
STAGGER_S = 8      # start the next server only if the previous one has not answered within this many seconds


def query_key(bbox):
    return hashlib.sha1(_query(bbox).encode()).hexdigest()[:16]


def _cache_path(key):
    return os.path.join(CACHE, "osm", f"{key}.json")


def is_cached(key):
    p = _cache_path(key)
    return os.path.exists(p) and time.time() - os.path.getmtime(p) < CACHE_DAYS * 86400


def _download(q, key):
    """
    Hedged download: ask the first server; if it has not answered after STAGGER_S seconds (or failed),
    also ask the next one. First good answer wins and is cached. At most one request per server is in
    flight, each retried up to 3 times with exponential backoff on 429/5xx/timeouts (polite use of a
    free public service).
    Returns (elements, source, last_error).
    """
    done = threading.Event()
    result = {}
    errors = []

    def worker(url):
        delay = 2.0
        for attempt in range(3):
            if done.is_set():
                return
            try:
                r = requests.post(url, data={"data": q}, timeout=90, headers={"User-Agent": USER_AGENT})
                if r.status_code == 200:
                    data = r.json()
                    if data.get("remark", "").lower().startswith("runtime error"):
                        errors.append(data["remark"]); return
                    with _lock:
                        if not done.is_set():
                            os.makedirs(os.path.dirname(_cache_path(key)), exist_ok=True)
                            tmp = _cache_path(key) + ".tmp"
                            json.dump(data, open(tmp, "w"))
                            os.replace(tmp, _cache_path(key))
                            result.update(elements=data["elements"], source=url)
                            done.set()
                    return
                errors.append(f"HTTP {r.status_code} from {url}")
                if r.status_code not in (429, 502, 503, 504):
                    return
            except requests.RequestException as ex:
                errors.append(f"{type(ex).__name__} from {url}")
            time.sleep(delay); delay *= 2

    threads = []
    for url in SERVERS:
        th = threading.Thread(target=worker, args=(url,), daemon=True)
        th.start(); threads.append(th)
        # wait for an answer before involving the next server
        t_end = time.time() + STAGGER_S
        while time.time() < t_end and th.is_alive() and not done.is_set():
            time.sleep(0.2)
        if done.is_set():
            break
    for th in threads:
        while th.is_alive() and not done.is_set():
            th.join(0.5)
    return result.get("elements"), result.get("source"), (errors[-1] if errors else None)


def fetch(bbox, wait_s=None):
    """
    Returns (elements, info). info = dict(source='cache'|server|None, seconds, warning, pending, key).
    If wait_s is given and Overpass has not answered in time, returns no OSM data with pending=True; the
    download carries on in the background and lands in the cache, so the next run in this area has it.
    """
    q = _query(bbox)
    key = query_key(bbox)
    if is_cached(key):
        return json.load(open(_cache_path(key)))["elements"], \
            {"source": "cache", "seconds": 0.0, "warning": None, "pending": False, "key": key}
    t0 = time.time()
    with _lock:
        fut = _inflight.get(key)
        if fut is None or fut.done():
            fut = _executor.submit(_download, q, key)
            _inflight[key] = fut
    try:
        elements, source, last = fut.result(timeout=wait_s)
    except cf.TimeoutError:
        return [], {"source": None, "seconds": round(time.time() - t0, 1), "pending": True, "key": key,
                    "warning": f"OpenStreetMap (Overpass) is slow right now (no answer in {wait_s:g} s). This result "
                               f"has terrain + land cover only; roads, rivers, bridges and airfields are still "
                               f"downloading in the background and will be added automatically when they arrive."}
    if elements is None:
        return [], {"source": None, "seconds": round(time.time() - t0, 1), "pending": False, "key": key,
                    "warning": f"Overpass (OpenStreetMap) is unavailable ({last}). Roads, rivers, bridges and "
                               f"airfields are missing from this run; try again in a few minutes."}
    return elements, {"source": source, "seconds": round(time.time() - t0, 1), "warning": None,
                      "pending": False, "key": key}


_executor = cf.ThreadPoolExecutor(max_workers=4)


def split(elements):
    """Sort Overpass elements into simple lists of dicts with lon/lat coordinate lists."""
    out = {"roads": [], "rail": [], "waterways": [], "water": [], "airfields": [], "bridges": []}
    for el in elements:
        t = el.get("tags", {})
        if el["type"] == "way" and "geometry" in el:
            coords = [(p["lon"], p["lat"]) for p in el["geometry"] if p]
            if len(coords) < 2:
                continue
            item = {"id": el["id"], "coords": coords, "nodes": el.get("nodes", []), "tags": t}
            if "highway" in t:
                out["roads"].append(item)
            elif "railway" in t:
                out["rail"].append(item)
            elif "waterway" in t:
                out["waterways"].append(item)
            elif t.get("natural") == "water":
                out["water"].append(item)
            if t.get("bridge") and t.get("bridge") != "no" and ("highway" in t or "railway" in t):
                out["bridges"].append(item)
        if "aeroway" in t:
            if el["type"] == "node":
                lon, lat = el["lon"], el["lat"]
            elif "center" in el:
                lon, lat = el["center"]["lon"], el["center"]["lat"]
            elif "geometry" in el and el["geometry"]:
                pts = [p for p in el["geometry"] if p]
                lon = sum(p["lon"] for p in pts) / len(pts); lat = sum(p["lat"] for p in pts) / len(pts)
            elif "bounds" in el:
                b = el["bounds"]; lon = (b["minlon"] + b["maxlon"]) / 2; lat = (b["minlat"] + b["maxlat"]) / 2
            else:
                continue
            out["airfields"].append({"id": el["id"], "lon": lon, "lat": lat, "tags": t})
    return out
