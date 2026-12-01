/* Battles Since 1960 - CesiumJS globe fed by GeoServer. Open data only, no API keys, no Cesium ion. */
(function () {
  'use strict';
  const C = Cesium;
  C.Ion.defaultAccessToken = '';           // never use Cesium ion
  try { C.CreditDisplay.cesiumCredit = new C.Credit('<a href="https://cesium.com/platform/cesiumjs/" target="_blank">CesiumJS</a> (Apache-2.0)', true); } catch (e) { /* older API */ }

  // Same-origin paths (nginx proxies them). Override with ?geoserver=http://host:8085/geoserver if needed.
  const qs = new URLSearchParams(location.search);
  const GS = (qs.get('geoserver') || 'geoserver').replace(/\/$/, '');
  const WS = 'milhist';
  const LAYER = 'battles_since_1960';
  const TERRAIN_URL = qs.get('terrain') || 'terrain/{z}/{x}/{y}.png';   // Terrarium PNG via nginx cache
  const TERRAIN_MAX_LEVEL = 14;            // Terrarium source goes to 15; deeper levels are resampled from 14
  const WFS_URL = `${GS}/${WS}/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=${WS}:${LAYER}` +
                  `&outputFormat=application/json&srsName=EPSG:4326`;
  const CAPS_URL = `${GS}/${WS}/wms?service=WMS&version=1.3.0&request=GetCapabilities`;

  // Same colours/shapes as styles/battles_event_type.sld
  const TYPES = {
    battle:    { label: 'Battle',    color: '#d62728', shape: 'circle'   },
    siege:     { label: 'Siege',     color: '#9467bd', shape: 'star'     },
    offensive: { label: 'Offensive', color: '#ff7f0e', shape: 'triangle' },
    operation: { label: 'Operation', color: '#1f77b4', shape: 'square'   },
    campaign:  { label: 'Campaign',  color: '#2ca02c', shape: 'cross'    },
    other:     { label: 'Other',     color: '#7f7f7f', shape: 'circle'   }
  };

  const GROUPS = [
    ['Korea', /korea|dmz/i],
    ['Vietnam / Indochina', /vietnam|indochina|laos|laotian|cambodia|khmer/i],
    ['Afghanistan', /afghan|taliban/i],
    ['Iraq / Syria', /iraq|syria|islamic state|isil|isis|kurd|gulf war|fallujah|mosul/i],
    ['Russia / Ukraine', /ukrain|donbas|crimea|russo-|chechen|georgia/i],
    ['Arab-Israeli / Lebanon', /israel|lebanon|leban|gaza|palestin|hezbollah|six-day|yom kippur|sinai/i],
    ['Iran-Iraq', /iran/i],
    ['Balkans', /yugoslav|bosnia|croatia|kosovo|serbia|macedonia/i],
    ['South Asia', /india|pakistan|bangladesh|sri lanka|tamil|kashmir|nepal|burma|myanmar/i],
    ['Sahel / Africa', /mali|niger|burkina|chad|sahel|sudan|ethiopia|eritrea|tigray|somalia|congo|angola|mozambique|rhodesia|nigeria|biafra|libya|algeria|western sahara|uganda|rwanda|burundi|sierra leone|liberia|cameroon|kenya|south africa|namibia|central african/i],
    ['Latin America', /colombia|nicaragua|salvador|guatemala|cuba|bay of pigs|falkland|malvinas|panama|grenada|peru|mexico|haiti|bolivia|argentin|venezuela|honduras|dominican/i],
    ['Other', /.*/]
  ];

  const PRESETS = [
    ['Korea', [124.0, 33.0, 131.0, 43.0]],
    ['Vietnam / Indochina', [100.0, 8.0, 110.0, 24.0]],
    ['Afghanistan', [60.5, 29.3, 75.0, 38.5]],
    ['Iraq / Syria', [35.5, 29.0, 48.6, 37.4]],
    ['Ukraine', [22.0, 44.3, 40.3, 52.4]],
    ['Sahel', [-17.0, 10.0, 25.0, 22.0]],
    ['World', [-170, -50, 170, 70]]
  ];

  // ---------- base maps (all open, keyless) ----------
  const EOX_CREDIT = '<a href="https://s2maps.eu" target="_blank">Sentinel-2 cloudless - https://s2maps.eu</a> by ' +
    '<a href="https://eox.at" target="_blank">EOX IT Services GmbH</a> (Contains modified Copernicus Sentinel data 2024), CC BY-NC-SA 4.0';
  const OSM_CREDIT = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a> contributors';
  const BASEMAPS = [
    { id: 's2', name: 'Sentinel-2 cloudless 2024 (EOX)', make: () => new C.UrlTemplateImageryProvider({
        url: 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg',
        maximumLevel: 15, credit: new C.Credit(EOX_CREDIT, true) }) },
    { id: 'osm', name: 'OpenStreetMap standard', make: () => new C.UrlTemplateImageryProvider({
        url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', maximumLevel: 19, credit: new C.Credit(OSM_CREDIT, true) }) },
    { id: 'otm', name: 'OpenTopoMap', make: () => new C.UrlTemplateImageryProvider({
        url: 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', subdomains: ['a', 'b', 'c'], maximumLevel: 17,
        credit: new C.Credit('Map data: ' + OSM_CREDIT + ', SRTM | Map style: &copy; <a href="https://opentopomap.org" target="_blank">OpenTopoMap</a> (CC-BY-SA)', true) }) },
    { id: 'ne', name: 'Natural Earth II (offline, bundled)', make: () =>
        C.TileMapServiceImageryProvider.fromUrl(C.buildModuleUrl('Assets/Textures/NaturalEarthII'), {
          credit: new C.Credit('Natural Earth II (public domain), bundled with CesiumJS', true) }) }
  ];

  // ---------- viewer ----------
  const viewer = new C.Viewer('cesiumContainer', {
    baseLayer: false,
    baseLayerPicker: false,
    geocoder: false,             // default geocoder uses ion
    terrainProvider: new C.EllipsoidTerrainProvider(),
    animation: false, timeline: false, homeButton: true, sceneModePicker: true,
    navigationHelpButton: false, fullscreenButton: true, selectionIndicator: true, infoBox: true,
    requestRenderMode: false
  });
  const scene = viewer.scene;
  scene.globe.enableLighting = false;
  scene.globe.depthTestAgainstTerrain = false;
  scene.screenSpaceCameraController.minimumZoomDistance = 200;
  scene.verticalExaggeration = 2.0;
  scene.globe.baseColor = C.Color.fromCssColorString('#1b2a3a');
  viewer.infoBox.frame.setAttribute('sandbox', 'allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-forms');
  viewer.camera.setView({ destination: C.Cartesian3.fromDegrees(60, 25, 16000000) });

  const $ = (id) => document.getElementById(id);
  const toast = (msg) => { const t = $('toast'); t.textContent = msg; t.style.display = 'block'; setTimeout(() => t.style.display = 'none', 8000); console.warn(msg); };

  // base map picker
  let baseLayer = null;
  const bm = $('basemap');
  BASEMAPS.forEach((b) => bm.add(new Option(b.name, b.id)));
  async function setBasemap(id) {
    const def = BASEMAPS.find((b) => b.id === id) || BASEMAPS[0];
    try {
      const provider = await Promise.resolve(def.make());
      const layer = new C.ImageryLayer(provider);
      if (baseLayer) viewer.imageryLayers.remove(baseLayer, true);
      viewer.imageryLayers.add(layer, 0);
      baseLayer = layer;
      provider.errorEvent && provider.errorEvent.addEventListener((e) => { if (e.timesRetried === 0 && e.level < 3) console.warn('basemap tile error', e.message); });
    } catch (e) { toast('Base map failed: ' + e); }
  }
  bm.value = qs.get('basemap') || 's2';
  bm.onchange = () => setBasemap(bm.value);
  setBasemap(bm.value);

  // ---------- terrain: AWS Terrain Tiles (Terrarium PNG) through a CustomHeightmapTerrainProvider ----------
  const TILE = 256, HM = 65;
  const decoded = new Map();               // "z/x/y" -> Promise<Float32Array(256*256)>
  const decodeCanvas = document.createElement('canvas');
  decodeCanvas.width = decodeCanvas.height = TILE;
  const dctx = decodeCanvas.getContext('2d', { willReadFrequently: true });

  function loadTerrarium(z, x, y) {
    const key = z + '/' + x + '/' + y;
    let p = decoded.get(key);
    if (p) { decoded.delete(key); decoded.set(key, p); return p; }   // LRU touch
    const url = TERRAIN_URL.replace('{z}', z).replace('{x}', x).replace('{y}', y);
    p = fetch(url).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); })
      .then((b) => createImageBitmap(b, { premultiplyAlpha: 'none', colorSpaceConversion: 'none' }))
      .then((img) => {
        dctx.clearRect(0, 0, TILE, TILE);
        dctx.drawImage(img, 0, 0);
        const d = dctx.getImageData(0, 0, TILE, TILE).data;
        const h = new Float32Array(TILE * TILE);
        for (let i = 0, j = 0; i < h.length; i++, j += 4) {
          const v = d[j] * 256 + d[j + 1] + d[j + 2] / 256 - 32768;
          h[i] = v > 0 ? v : 0;            // clamp bathymetry to sea level (globe reads better)
        }
        return h;
      });
    p.catch(() => decoded.delete(key));
    decoded.set(key, p);
    if (decoded.size > 400) decoded.delete(decoded.keys().next().value);
    return p;
  }

  function heightmapCallback(x, y, level) {
    const z = Math.min(level, TERRAIN_MAX_LEVEL);
    const dz = level - z, n = 1 << dz;
    const px = x >> dz, py = y >> dz;
    const subX = x - px * n, subY = y - py * n;       // position inside the ancestor tile
    return loadTerrarium(z, px, py).then((src) => {
      const out = new Float32Array(HM * HM);
      const span = (TILE - 1) / n;                     // pixels covered by this tile in the ancestor
      for (let r = 0; r < HM; r++) {
        const fy = subY * span + (r / (HM - 1)) * span;
        const y0 = Math.floor(fy), y1 = Math.min(y0 + 1, TILE - 1), ty = fy - y0;
        for (let c = 0; c < HM; c++) {
          const fx = subX * span + (c / (HM - 1)) * span;
          const x0 = Math.floor(fx), x1 = Math.min(x0 + 1, TILE - 1), tx = fx - x0;
          const a = src[y0 * TILE + x0], b = src[y0 * TILE + x1], cc = src[y1 * TILE + x0], d = src[y1 * TILE + x1];
          out[r * HM + c] = (a * (1 - tx) + b * tx) * (1 - ty) + (cc * (1 - tx) + d * tx) * ty;
        }
      }
      return out;
    });
  }

  let terrainProvider = null, terrainOk = false;
  async function initTerrain() {
    const st = $('terrainStatus');
    try {
      const h = await loadTerrarium(2, 2, 1);
      if (!h || h.length !== TILE * TILE) throw new Error('bad tile');
      terrainProvider = new C.CustomHeightmapTerrainProvider({
        width: HM, height: HM, tilingScheme: new C.WebMercatorTilingScheme(), callback: heightmapCallback,
        credit: new C.Credit('Terrain: <a href="https://registry.opendata.aws/terrain-tiles/" target="_blank">AWS Terrain Tiles</a> (Mapzen/Tilezen; SRTM, GMTED, ETOPO1, EU-DEM and others)', false)
      });
      terrainOk = true;
      st.textContent = 'Terrain: AWS Terrain Tiles (Terrarium, keyless), cached by the local nginx.';
    } catch (e) {
      terrainOk = false;
      $('terrainOn').checked = false; $('terrainOn').disabled = true;
      st.textContent = 'Terrain tiles unreachable (' + e.message + ') - using the smooth ellipsoid.';
    }
    applyTerrain();
  }
  function applyTerrain() {
    const on = terrainOk && $('terrainOn').checked;
    viewer.terrainProvider = on ? terrainProvider : new C.EllipsoidTerrainProvider();
    const hr = on ? C.HeightReference.CLAMP_TO_GROUND : C.HeightReference.NONE;
    for (const e of battles.entities.values) e.billboard.heightReference = hr;
  }
  $('terrainOn').onchange = applyTerrain;
  $('exag').oninput = () => { const v = Number($('exag').value); scene.verticalExaggeration = v; $('exagVal').innerHTML = v.toFixed(1) + '&times;'; };

  // ---------- symbols ----------
  function symbol(type, size) {
    const t = TYPES[type] || TYPES.other, s = size || 16, cv = document.createElement('canvas');
    cv.width = cv.height = s; const g = cv.getContext('2d'), m = s / 2, r = s / 2 - 1.5;
    g.fillStyle = t.color; g.strokeStyle = '#111'; g.lineWidth = 1.2; g.beginPath();
    if (t.shape === 'circle') g.arc(m, m, r * 0.85, 0, Math.PI * 2);
    else if (t.shape === 'square') g.rect(m - r * 0.75, m - r * 0.75, r * 1.5, r * 1.5);
    else if (t.shape === 'triangle') { g.moveTo(m, m - r); g.lineTo(m + r, m + r * 0.8); g.lineTo(m - r, m + r * 0.8); g.closePath(); }
    else if (t.shape === 'star') { for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.45 : r; g.lineTo(m + rr * Math.cos(a), m + rr * Math.sin(a)); } g.closePath(); }
    else if (t.shape === 'cross') { const w = r * 0.38; g.rect(m - w, m - r, 2 * w, 2 * r); g.rect(m - r, m - w, 2 * r, 2 * w); }
    g.fill(); g.stroke();
    return cv.toDataURL();
  }
  const SYM = {}; Object.keys(TYPES).forEach((k) => SYM[k] = symbol(k, 18));
  const clusterIcons = {};
  function clusterIcon(n) {
    const key = n < 10 ? n : n < 50 ? '10+' : n < 100 ? '50+' : n < 500 ? '100+' : '500+';
    if (clusterIcons[key]) return clusterIcons[key];
    const label = typeof key === 'number' ? String(key) : key, s = label.length > 2 ? 40 : 32;
    const cv = document.createElement('canvas'); cv.width = cv.height = s; const g = cv.getContext('2d');
    g.fillStyle = 'rgba(250,250,250,0.92)'; g.strokeStyle = '#d62728'; g.lineWidth = 3;
    g.beginPath(); g.arc(s / 2, s / 2, s / 2 - 2, 0, Math.PI * 2); g.fill(); g.stroke();
    g.fillStyle = '#111'; g.font = 'bold ' + (label.length > 3 ? 11 : 13) + 'px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(label, s / 2, s / 2 + 1);
    return (clusterIcons[key] = cv.toDataURL());
  }

  // ---------- battles from WFS ----------
  const battles = new C.CustomDataSource('battles');
  battles.clustering.enabled = true;
  battles.clustering.pixelRange = 28;
  battles.clustering.minimumClusterSize = 4;
  battles.clustering.clusterEvent.addEventListener((members, cluster) => {
    cluster.label.show = false;
    cluster.billboard.show = true;
    cluster.billboard.id = cluster.label.id;
    cluster.billboard.image = clusterIcon(members.length);
    cluster.billboard.verticalOrigin = C.VerticalOrigin.CENTER;
    cluster.billboard.disableDepthTestDistance = Number.POSITIVE_INFINITY;
  });
  viewer.dataSources.add(battles);

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (v, d) => (v === null || v === undefined || v === '' || isNaN(v)) ? null : Number(v).toFixed(d || 0);
  const groupOf = (p) => { const s = [p.conflict, p.country, p.name].join(' | '); for (const [g, re] of GROUPS) if (re.test(s)) return g; return 'Other'; };
  const yearOf = (d) => { const m = /^(-?\d{4})/.exec(d || ''); return m ? Number(m[1]) : null; };

  function describe(p) {
    const row = (k, v) => v === null || v === undefined || v === '' ? '' : `<tr><th>${k}</th><td>${v}</td></tr>`;
    const dates = esc(p.start_date) + (p.end_date && p.end_date !== p.start_date ? ' &ndash; ' + esc(p.end_date) : '') +
      ` <span style="color:#888">(start: ${esc(p.date_precision || '?')}${p.end_precision ? ', end: ' + esc(p.end_precision) : ''})</span>`;
    const terrain = [p.terrain_class, num(p.elevation_m) !== null ? num(p.elevation_m) + ' m elevation' : null,
      num(p.relief_m) !== null ? num(p.relief_m) + ' m relief' : null, num(p.slope_deg, 1) !== null ? num(p.slope_deg, 1) + '&deg; slope' : null,
      p.landcover_dominant ? 'land cover: ' + esc(p.landcover_dominant) : null].filter(Boolean).join(', ');
    let wx = '';
    if (p.wx_summary) {
      wx = esc(p.wx_summary) + '<br><span style="color:#888">' + [
        num(p.wx_temp_mean_c, 1) !== null ? 'mean ' + num(p.wx_temp_mean_c, 1) + ' &deg;C' : null,
        num(p.wx_temp_min_c, 1) !== null ? 'min ' + num(p.wx_temp_min_c, 1) : null,
        num(p.wx_temp_max_c, 1) !== null ? 'max ' + num(p.wx_temp_max_c, 1) : null,
        num(p.wx_precip_mm, 1) !== null ? 'precip ' + num(p.wx_precip_mm, 1) + ' mm' : null,
        num(p.wx_wind_max_kmh) !== null ? 'wind max ' + num(p.wx_wind_max_kmh) + ' km/h' : null,
        p.wx_window ? 'window ' + esc(p.wx_window) : null].filter(Boolean).join(', ') + '</span>';
    } else if (p.weather_note) wx = '<span style="color:#888">' + esc(p.weather_note) + '</span>';
    let ucdp = '';
    if (p.ucdp_matched === true) ucdp = `matched: ${esc(p.ucdp_event_count)} GED events, ${esc(p.ucdp_best_deaths_sum)} best-estimate deaths` + (p.ucdp_conflict_name ? ` (${esc(p.ucdp_conflict_name)})` : '');
    else if (p.ucdp_matched === false) ucdp = 'no GED event within 25 km / date window';
    else ucdp = '<span style="color:#888">' + esc(p.ucdp_note || 'not checked') + '</span>';
    const wiki = p.wikipedia_url ? `<a href="${esc(p.wikipedia_url)}" target="_blank" rel="noopener">Wikipedia</a>` : '';
    const wd = p.wikidata_qid ? `<a href="https://www.wikidata.org/wiki/${esc(p.wikidata_qid)}" target="_blank" rel="noopener">${esc(p.wikidata_qid)}</a>` : '';
    return `<style>table{border-collapse:collapse;font-size:13px}th{text-align:left;vertical-align:top;padding:3px 8px 3px 0;color:#aaa;white-space:nowrap}td{padding:3px 0}a{color:#8ab4f8}</style>
      <table>
        ${row('Type', esc((TYPES[p.event_type] || TYPES.other).label))}
        ${row('Dates', dates)}
        ${row('Conflict', esc(p.conflict))}
        ${row('Country', esc(p.country))}
        ${row('Terrain', terrain)}
        ${row('Weather (ERA5)', wx)}
        ${row('UCDP GED', ucdp)}
        ${row('Location source', esc(p.coord_source))}
        ${row('QA', esc(p.qa_flag))}
        ${row('Links', [wiki, wd].filter(Boolean).join(' &middot; '))}
      </table>`;
  }

  let records = [];
  async function loadBattles() {
    const r = await fetch(WFS_URL);
    if (!r.ok) throw new Error('WFS HTTP ' + r.status);
    const gj = await r.json();
    battles.entities.suspendEvents();
    for (const f of gj.features) {
      if (!f.geometry || !f.geometry.coordinates) continue;
      const p = f.properties, [lon, lat] = f.geometry.coordinates;
      const type = TYPES[p.event_type] ? p.event_type : 'other';
      const e = battles.entities.add({
        id: 'b_' + (f.id || p.wikidata_qid),
        name: p.name,
        position: C.Cartesian3.fromDegrees(lon, lat),
        billboard: {
          image: SYM[type], width: 16, height: 16,
          heightReference: C.HeightReference.NONE,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
          scaleByDistance: new C.NearFarScalar(2.0e5, 1.25, 1.5e7, 0.75)
        },
        description: describe(p)
      });
      e.props = p; e.lonlat = [lon, lat];
      records.push({ e, type, year: yearOf(p.start_date), group: groupOf(p), text: (p.name + ' ' + (p.conflict || '')).toLowerCase() });
    }
    battles.entities.resumeEvents();
    return gj.features.length;
  }

  // ---------- filters ----------
  const activeTypes = new Set(Object.keys(TYPES));
  function buildFilters() {
    const tf = $('typeFilters');
    for (const k of Object.keys(TYPES)) {
      if (k === 'other' && !records.some((r) => r.type === 'other')) continue;
      const b = document.createElement('button'); b.className = 'chip'; b.dataset.type = k;
      b.innerHTML = `<img src="${SYM[k]}" alt="">${TYPES[k].label} <span class="muted">${records.filter((r) => r.type === k).length}</span>`;
      b.onclick = () => { activeTypes.has(k) ? activeTypes.delete(k) : activeTypes.add(k); b.classList.toggle('off'); applyFilters(); };
      tf.appendChild(b);
    }
    const years = records.map((r) => r.year).filter((y) => y !== null);
    const d0 = Math.floor(Math.min(...years) / 10) * 10, d1 = Math.floor(Math.max(...years) / 10) * 10;
    for (let d = d0; d <= d1; d += 10) { $('decFrom').add(new Option(d + 's', d)); $('decTo').add(new Option(d + 's', d)); }
    $('decFrom').value = d0; $('decTo').value = d1;
    const counts = {}; records.forEach((r) => counts[r.group] = (counts[r.group] || 0) + 1);
    GROUPS.map((g) => g[0]).filter((g) => counts[g]).forEach((g) => $('group').add(new Option(`${g} (${counts[g]})`, g)));
    ['decFrom', 'decTo', 'group'].forEach((id) => $(id).onchange = applyFilters);
    let t; $('search').oninput = () => { clearTimeout(t); t = setTimeout(applyFilters, 200); };
    $('reset').onclick = () => {
      activeTypes.clear(); Object.keys(TYPES).forEach((k) => activeTypes.add(k));
      document.querySelectorAll('#typeFilters .chip').forEach((c) => c.classList.remove('off'));
      $('decFrom').value = d0; $('decTo').value = d1; $('group').value = ''; $('search').value = ''; applyFilters();
    };
  }
  function applyFilters() {
    const f = Number($('decFrom').value), t = Number($('decTo').value) + 9, g = $('group').value, q = $('search').value.trim().toLowerCase();
    const show = $('pointsOn').checked;
    let n = 0;
    for (const r of records) {
      const ok = activeTypes.has(r.type) && (r.year === null || (r.year >= f && r.year <= t)) && (!g || r.group === g) && (!q || r.text.includes(q));
      r.e.show = ok; if (ok) n++;
    }
    battles.show = show;
    $('count').textContent = `Showing ${n.toLocaleString()} of ${records.length.toLocaleString()} events`;
  }
  $('pointsOn').onchange = applyFilters;
  $('clusterOn').onchange = () => { battles.clustering.enabled = $('clusterOn').checked; };

  // ---------- WMS layers from GetCapabilities (new layers in milhist appear automatically) ----------
  const wmsLayers = {};
  async function loadCapabilities() {
    const box = $('wmsLayers');
    try {
      const r = await fetch(CAPS_URL);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const xml = new DOMParser().parseFromString(await r.text(), 'text/xml');
      const named = [...xml.getElementsByTagName('Layer')].filter((l) => [...l.children].some((c) => c.localName === 'Name'));
      box.innerHTML = '';
      if (!named.length) { box.textContent = 'No WMS layers in workspace ' + WS; return; }
      for (const l of named) {
        const child = (n) => { const c = [...l.children].find((x) => x.localName === n); return c ? c.textContent : ''; };
        const name = child('Name'), title = child('Title') || name;
        const lab = document.createElement('label'); lab.className = 'row';
        const cb = document.createElement('input'); cb.type = 'checkbox';
        cb.onchange = () => toggleWms(name, title, cb.checked);
        lab.appendChild(cb); lab.appendChild(document.createTextNode(' WMS: ' + title));
        lab.title = name; box.appendChild(lab);
      }
      const note = document.createElement('div'); note.className = 'small muted';
      note.textContent = named.length + ' layer(s) from ' + CAPS_URL.split('?')[0]; box.appendChild(note);
    } catch (e) { box.textContent = 'WMS capabilities failed: ' + e.message; }
  }
  function toggleWms(name, title, on) {
    if (on) {
      const provider = new C.WebMapServiceImageryProvider({
        url: `${GS}/${WS}/wms`, layers: name,
        parameters: { transparent: true, format: 'image/png', tiled: true },
        enablePickFeatures: name !== LAYER,   // the battles points are already pickable as entities
        credit: new C.Credit('GeoServer ' + WS + ':' + name)
      });
      wmsLayers[name] = viewer.imageryLayers.addImageryProvider(provider);
    } else if (wmsLayers[name]) { viewer.imageryLayers.remove(wmsLayers[name], true); delete wmsLayers[name]; }
  }

  // ---------- fly-to ----------
  function flyRect([w, s, e, n], pitchDeg) {
    const center = C.Cartesian3.fromDegrees((w + e) / 2, (s + n) / 2);
    const width = C.Cartesian3.distance(C.Cartesian3.fromDegrees(w, (s + n) / 2), C.Cartesian3.fromDegrees(e, (s + n) / 2));
    const height = C.Cartesian3.distance(C.Cartesian3.fromDegrees((w + e) / 2, s), C.Cartesian3.fromDegrees((w + e) / 2, n));
    if (pitchDeg === -90 || width > 5e6) { viewer.camera.flyTo({ destination: C.Rectangle.fromDegrees(w, s, e, n), duration: 2.5 }); return; }
    viewer.camera.flyToBoundingSphere(new C.BoundingSphere(center, 1), {
      offset: new C.HeadingPitchRange(0, C.Math.toRadians(pitchDeg || -50), Math.max(width, height) * 1.1), duration: 2.5 });
  }
  PRESETS.forEach(([name, rect]) => {
    const b = document.createElement('button'); b.className = 'chip'; b.textContent = name;
    b.onclick = () => flyRect(rect, name === 'World' ? -90 : -50); $('presets').appendChild(b);
  });
  function flyToEntity(e) {
    if (!e || !e.lonlat) return;
    const p = e.props, on = terrainOk && $('terrainOn').checked;
    const h = on && p.elevation_m ? Number(p.elevation_m) * scene.verticalExaggeration : 0;
    const target = C.Cartesian3.fromDegrees(e.lonlat[0], e.lonlat[1], h);
    viewer.camera.flyToBoundingSphere(new C.BoundingSphere(target, 1), {
      offset: new C.HeadingPitchRange(C.Math.toRadians(20), C.Math.toRadians(on ? -14 : -45), on ? 16000 : 40000), duration: 2.5 });
  }
  viewer.selectedEntityChanged.addEventListener((e) => {
    const box = $('selBox');
    if (!e || !e.props) { box.innerHTML = 'Click a point for details.'; return; }
    box.innerHTML = `<b>${esc(e.name)}</b><br>${esc(e.props.start_date)} &middot; ${esc((TYPES[e.props.event_type] || TYPES.other).label)}<br>`;
    const btn = document.createElement('button'); btn.className = 'btn'; btn.textContent = 'Fly to (oblique, terrain view)';
    btn.onclick = () => flyToEntity(e); box.appendChild(btn);
  });
  // clicking a cluster zooms into it
  const handler = new C.ScreenSpaceEventHandler(scene.canvas);
  handler.setInputAction((m) => {
    const picked = scene.pick(m.position);
    if (picked && picked.primitive instanceof C.Billboard && Array.isArray(picked.id)) {
      const ents = picked.id.filter((x) => x.lonlat);
      if (!ents.length) return;
      const lons = ents.map((x) => x.lonlat[0]), lats = ents.map((x) => x.lonlat[1]);
      const pad = 0.5;
      flyRect([Math.min(...lons) - pad, Math.min(...lats) - pad, Math.max(...lons) + pad, Math.max(...lats) + pad], -60);
    }
  }, C.ScreenSpaceEventType.LEFT_CLICK);

  $('collapse').onclick = () => { const p = $('panel'); p.classList.toggle('collapsed'); $('collapse').innerHTML = p.classList.contains('collapsed') ? '&#x203A;' : '&#x2039;'; };

  // ---------- start ----------
  loadCapabilities();
  loadBattles().then((n) => {
    buildFilters(); applyFilters(); initTerrain();
    if (qs.get('fly')) { const p = PRESETS.find((x) => x[0].toLowerCase().startsWith(qs.get('fly').toLowerCase())); if (p) flyRect(p[1], -50); }
    window.__battlesLoaded = n;
  }).catch((e) => { $('count').textContent = 'WFS failed: ' + e.message; toast('Could not load battles from GeoServer WFS: ' + e.message); initTerrain(); });

  window.globe = { viewer, battles, records, flyToEntity, flyRect, esc, TYPES,
    reloadCapabilities: loadCapabilities,
    terrainOn: () => terrainOk && $('terrainOn').checked };
})();
