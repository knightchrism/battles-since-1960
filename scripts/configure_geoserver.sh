#!/bin/sh
# Configures GeoServer over its REST API. Runs in a curl container on the compose network. Idempotent.
set -eu
GS="${GS_URL:-http://geoserver:8080/geoserver}"
AUTH="${GEOSERVER_ADMIN_USER}:${GEOSERVER_ADMIN_PASSWORD}"
WS=milhist; DS=battles_pg; LYR=battles_since_1960; STY=battles_event_type
c() { curl -sS -u "$AUTH" -o /tmp/out -w '%{http_code}' "$@"; }
must() { case "$1" in 2??) echo "   ok ($1) $2";; *) echo "   FAILED ($1) $2"; cat /tmp/out; echo; exit 1;; esac; }

echo "== waiting for GeoServer REST"
i=0; until [ "$(c "$GS/rest/about/version.json")" = 200 ]; do
  i=$((i+1)); [ "$i" -gt 120 ] && { echo "timeout"; exit 1; }; sleep 5; done
grep -o '"GeoServer"[^}]*"Version":"[^"]*"' /tmp/out | sed 's/.*"Version":/   GeoServer version /' || true

echo "== workspace $WS"
if [ "$(c "$GS/rest/workspaces/$WS.json")" != 200 ]; then
  must "$(c -X POST -H 'Content-Type: application/json' -d "{\"workspace\":{\"name\":\"$WS\"}}" "$GS/rest/workspaces")" "create workspace"
else echo "   exists"; fi

echo "== datastore $DS (PostGIS, schema battles, read-only role)"
DSJSON=$(cat <<JSON
{"dataStore":{"name":"$DS","description":"PostGIS schema battles","enabled":true,
 "connectionParameters":{"entry":[
  {"@key":"dbtype","\$":"postgis"},{"@key":"host","\$":"postgis"},{"@key":"port","\$":"5432"},
  {"@key":"database","\$":"$POSTGRES_DB"},{"@key":"schema","\$":"battles"},
  {"@key":"user","\$":"$GS_DB_USER"},{"@key":"passwd","\$":"$GS_DB_PASSWORD"},
  {"@key":"Expose primary keys","\$":"true"},{"@key":"validate connections","\$":"true"},
  {"@key":"Loose bbox","\$":"true"},{"@key":"Estimated extends","\$":"false"},
  {"@key":"encode functions","\$":"true"},{"@key":"max connections","\$":"10"}]}}}
JSON
)
if [ "$(c "$GS/rest/workspaces/$WS/datastores/$DS.json")" = 200 ]; then
  must "$(c -X PUT -H 'Content-Type: application/json' -d "$DSJSON" "$GS/rest/workspaces/$WS/datastores/$DS")" "update datastore"
else
  must "$(c -X POST -H 'Content-Type: application/json' -d "$DSJSON" "$GS/rest/workspaces/$WS/datastores")" "create datastore"
fi

echo "== layer $WS:$LYR"
FTJSON="{\"featureType\":{\"name\":\"$LYR\",\"nativeName\":\"$LYR\",\"title\":\"Battles, operations, offensives, sieges and campaigns since 1960\",\"abstract\":\"Wikidata-derived events since 1960 with terrain (Copernicus DEM, ESA WorldCover), ERA5 weather (Open-Meteo) and UCDP GED cross-check. See README.\",\"keywords\":{\"string\":[\"military history\",\"battles\",\"conflict\"]},\"srs\":\"EPSG:4326\",\"projectionPolicy\":\"FORCE_DECLARED\",\"enabled\":true}}"
if [ "$(c "$GS/rest/workspaces/$WS/datastores/$DS/featuretypes/$LYR.json")" != 200 ]; then
  must "$(c -X POST -H 'Content-Type: application/json' -d "$FTJSON" "$GS/rest/workspaces/$WS/datastores/$DS/featuretypes")" "publish feature type"
fi
must "$(c -X PUT -H 'Content-Type: application/json' -d "$FTJSON" "$GS/rest/workspaces/$WS/datastores/$DS/featuretypes/$LYR?recalculate=nativebbox,latlonbbox")" "recalculate bounds"

echo "== style $STY"
if [ "$(c "$GS/rest/workspaces/$WS/styles/$STY.json")" = 200 ]; then
  must "$(c -X PUT -H 'Content-Type: application/vnd.ogc.sld+xml' --data-binary @/styles/$STY.sld "$GS/rest/workspaces/$WS/styles/$STY")" "update style"
else
  must "$(c -X POST -H 'Content-Type: application/vnd.ogc.sld+xml' --data-binary @/styles/$STY.sld "$GS/rest/workspaces/$WS/styles?name=$STY")" "create style"
fi
must "$(c -X PUT -H 'Content-Type: application/json' -d "{\"layer\":{\"defaultStyle\":{\"name\":\"$STY\",\"workspace\":\"$WS\"},\"queryable\":true}}" "$GS/rest/layers/$WS:$LYR")" "set default style"

echo "== services"
must "$(c -X PUT -H 'Content-Type: application/json' -d '{"wms":{"enabled":true}}' "$GS/rest/services/wms/settings")" "WMS enabled"
must "$(c -X PUT -H 'Content-Type: application/json' -d '{"wfs":{"enabled":true}}' "$GS/rest/services/wfs/settings")" "WFS enabled"
c -X PUT -H 'Content-Type: application/json' -d '{"wmts":{"enabled":true}}' "$GS/rest/services/wmts/settings" >/dev/null || true

echo "== vector tiles (MVT) in GeoWebCache"
MVT=application/vnd.mapbox-vector-tile
code=$(curl -sS -o /tmp/mvt -w '%{http_code}|%{content_type}' "$GS/$WS/wms?service=WMS&version=1.1.1&request=GetMap&layers=$WS:$LYR&styles=&bbox=-180,-90,180,90&width=256&height=256&srs=EPSG:4326&format=$MVT")
case "$code" in
  200\|$MVT*)
    if [ "$(c "$GS/gwc/rest/layers/$WS:$LYR.xml")" = 200 ]; then
      if grep -q "$MVT" /tmp/out; then echo "   MVT already enabled"; else
        sed "s#<mimeFormats>#<mimeFormats><string>$MVT</string>#" /tmp/out > /tmp/gwc.xml
        must "$(c -X PUT -H 'Content-Type: text/xml' --data-binary @/tmp/gwc.xml "$GS/gwc/rest/layers/$WS:$LYR.xml")" "add MVT to tile layer"
      fi
    else echo "   no GWC tile layer found (skipped)"; fi ;;
  *) echo "   vector tiles extension not available ($code) - skipped" ;;
esac

echo "== OAKOC saved-analysis layers (tables created by the analysis service)"
publish_oakoc() {  # $1 table  $2 title  $3 style file (without .sld)
  T=$1; TITLE=$2; S=$3
  if [ "$(c "$GS/rest/workspaces/$WS/datastores/$DS/featuretypes/$T.json")" != 200 ]; then
    FT="{\"featureType\":{\"name\":\"$T\",\"nativeName\":\"$T\",\"title\":\"$TITLE\",\"srs\":\"EPSG:4326\",\"projectionPolicy\":\"FORCE_DECLARED\",\"enabled\":true,\"nativeBoundingBox\":{\"minx\":-180,\"maxx\":180,\"miny\":-90,\"maxy\":90,\"crs\":\"EPSG:4326\"},\"latLonBoundingBox\":{\"minx\":-180,\"maxx\":180,\"miny\":-90,\"maxy\":90,\"crs\":\"EPSG:4326\"}}}"
    code=$(c -X POST -H 'Content-Type: application/json' -d "$FT" "$GS/rest/workspaces/$WS/datastores/$DS/featuretypes")
    case "$code" in 2??) echo "   ok ($code) publish $T";; *) echo "   skipped $T ($code) - start the analysis service first, then re-run"; return 0;; esac
  else echo "   $T exists"; fi
  if [ "$(c "$GS/rest/workspaces/$WS/styles/$S.json")" = 200 ]; then
    must "$(c -X PUT -H 'Content-Type: application/vnd.ogc.sld+xml' --data-binary @/styles/$S.sld "$GS/rest/workspaces/$WS/styles/$S")" "update style $S"
  else
    must "$(c -X POST -H 'Content-Type: application/vnd.ogc.sld+xml' --data-binary @/styles/$S.sld "$GS/rest/workspaces/$WS/styles?name=$S")" "create style $S"
  fi
  must "$(c -X PUT -H 'Content-Type: application/json' -d "{\"layer\":{\"defaultStyle\":{\"name\":\"$S\",\"workspace\":\"$WS\"}}}" "$GS/rest/layers/$WS:$T")" "style for $T"
}
publish_oakoc oakoc_analyses "OAKOC saved analyses (analysis circles + notes)" oakoc_analyses
publish_oakoc oakoc_key_terrain "OAKOC key terrain candidates (saved analyses)" oakoc_key_terrain
publish_oakoc oakoc_avenues "OAKOC avenues of approach (saved analyses)" oakoc_avenues

echo "== quick check"
curl -sS "$GS/$WS/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=$WS:$LYR&resultType=hits" | grep -o 'numberMatched="[0-9]*"' || true
echo "done"
