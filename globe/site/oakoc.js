/* OAKOC Analyze mode for the Battles globe.
 * Talks to the analysis service at /analysis/ (proxied by nginx). The service returns PNG overlays with
 * lon/lat bounds (draped on terrain as imagery layers) and GeoJSON vectors (clamped to ground).
 */
(function () {
  'use strict';
  const C = Cesium, G = window.globe, viewer = G.viewer, scene = viewer.scene, esc = G.esc;
  const API = 'analysis/';
  const $ = (id) => document.getElementById(id);

  // ---------------- tabs ----------------
  document.querySelectorAll('#tabs .tab').forEach((b) => b.onclick = () => {
    document.querySelectorAll('#tabs .tab').forEach((x) => x.classList.toggle('active', x === b));
    document.querySelectorAll('.tabpane').forEach((p) => p.style.display = p.id === b.dataset.tab ? '' : 'none');
  });
  const showTab = (id) => document.querySelector(`#tabs .tab[data-tab="${id}"]`).click();

  // ---------------- thresholds form (from /analysis/defaults) ----------------
  let DEFAULTS = {};
  fetch(API + 'defaults').then((r) => r.json()).then((d) => {
    DEFAULTS = d.thresholds;
    const body = $('okThrBody'); body.innerHTML = '';
    for (const [k, t] of Object.entries(DEFAULTS)) {
      if (Array.isArray(t.value)) {  // concealment bands: show read-only
        body.insertAdjacentHTML('beforeend', `<div class="thr"><span>${esc(k)} <span class="badge ${t.source === 'doctrine' ? 'doc' : 'ass'}">${t.source}</span></span><span>${t.value.join('/')}</span><div class="cite">${esc(t.cite)}</div></div>`);
        continue;
      }
      body.insertAdjacentHTML('beforeend',
        `<div class="thr"><span title="${esc(t.note)}">${esc(k.replace(/_/g, ' '))} <span class="muted">(${esc(t.unit)})</span>` +
        `<span class="badge ${t.source === 'doctrine' ? 'doc' : 'ass'}">${t.source}</span></span>` +
        `<input type="number" step="any" data-k="${esc(k)}" value="${t.value}"><div class="cite">${esc(t.cite)}</div></div>`);
    }
    body.insertAdjacentHTML('beforeend', '<button class="link" id="okThrReset">Reset to defaults</button>');
    $('okThrReset').onclick = () => body.querySelectorAll('input[data-k]').forEach((i) => i.value = DEFAULTS[i.dataset.k].value);
    $('okDefs').innerHTML = Object.entries(d.definitions).map(([k, [txt, cite]]) =>
      `<p><b>${esc(k.replace(/_/g, ' '))}</b>: ${esc(txt)} <span class="muted">(${esc(cite)})</span></p>`).join('') +
      Object.entries(d.pubs).map(([k, p]) => `<p><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(k)}</a> ${esc(p.title)}</p>`).join('');
    $('okRun').disabled = false;
  }).catch((e) => { $('okThrBody').textContent = 'Analysis service not reachable: ' + e; });

  function thresholdOverrides() {
    const o = {};
    document.querySelectorAll('#okThrBody input[data-k]').forEach((i) => {
      const k = i.dataset.k, v = Number(i.value);
      if (!isNaN(v) && v !== DEFAULTS[k].value) o[k] = v;
    });
    return o;
  }

  // ---------------- point picking ----------------
  let picking = false;
  const pickMarker = viewer.entities.add({ show: false, position: C.Cartesian3.fromDegrees(0, 0),
    point: { pixelSize: 11, color: C.Color.fromCssColorString('#ff9800'), outlineColor: C.Color.BLACK, outlineWidth: 2,
             heightReference: C.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: Number.POSITIVE_INFINITY } });
  function setPoint(lat, lon, name) {
    $('okLat').value = lat.toFixed(5); $('okLon').value = lon.toFixed(5);
    if (name !== undefined) $('okName').value = name || '';
    pickMarker.position = C.Cartesian3.fromDegrees(lon, lat); pickMarker.show = true;
  }
  $('okPick').onclick = () => { picking = !picking; $('okPick').classList.toggle('active', picking);
    $('okPick').textContent = picking ? 'Picking... click a spot or a battle point' : 'Click on the globe to set the point'; };
  const handler = new C.ScreenSpaceEventHandler(scene.canvas);
  handler.setInputAction((m) => {
    if (!picking) return;
    const picked = scene.pick(m.position);
    if (picked && picked.id && picked.id.lonlat) {           // a battle entity
      setPoint(picked.id.lonlat[1], picked.id.lonlat[0], picked.id.name);
    } else {
      const ray = viewer.camera.getPickRay(m.position);
      const pos = scene.globe.pick(ray, scene) || viewer.camera.pickEllipsoid(m.position);
      if (!pos) return;
      const c = C.Cartographic.fromCartesian(pos);
      setPoint(C.Math.toDegrees(c.latitude), C.Math.toDegrees(c.longitude), '');
    }
    picking = false; $('okPick').classList.remove('active'); $('okPick').textContent = 'Click on the globe to set the point';
  }, C.ScreenSpaceEventType.LEFT_CLICK);
  $('okRad').oninput = () => $('okRadV').textContent = Number($('okRad').value).toFixed(1) + ' km';

  // "Analyze this battle" button under the selected-battle box
  viewer.selectedEntityChanged.addEventListener((e) => {
    if (!e || !e.lonlat) return;
    const b = document.createElement('button'); b.className = 'btn'; b.style.marginLeft = '6px';
    b.textContent = 'OAKOC analyze';
    b.onclick = () => { setPoint(e.lonlat[1], e.lonlat[0], e.name); showTab('tabOakoc'); };
    $('selBox').appendChild(b);
  });

  // ---------------- run ----------------
  let current = null;            // last result
  const overlay = {};            // name -> ImageryLayer or DataSource
  let osmPoll = null;
  async function run(opts = {}) {
    if (osmPoll) { clearInterval(osmPoll); osmPoll = null; }
    const lat = Number($('okLat').value), lon = Number($('okLon').value);
    if (!$('okLat').value || isNaN(lat) || isNaN(lon)) { $('okStatus').textContent = 'Set a point first.'; return; }
    clearOverlays();
    const body = { lat, lon, radius_m: Number($('okRad').value) * 1000, observer_h: Number($('okObs').value),
      target_h: Number($('okTgt').value), observer_at: $('okObsAt').value, profile: $('okProfile').value,
      battle_name: $('okName').value || null, thresholds: thresholdOverrides() };
    $('okRun').disabled = true;
    const t0 = performance.now();
    const tick = setInterval(() => $('okStatus').textContent =
      `Running... ${((performance.now() - t0) / 1000).toFixed(0)} s (first run in a new area downloads elevation, land cover and OSM)`, 500);
    try {
      const r = await fetch(API + 'run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error((await r.text()).slice(0, 300));
      current = await r.json();
      clearInterval(tick);
      const t = current.timings;
      $('okStatus').innerHTML = `Done in ${((performance.now() - t0) / 1000).toFixed(1)} s ` +
        `(server ${t.total_s} s: data ${Math.max(t.dem_s, t.worldcover_s, t.osm_s)} s, compute ${t.compute_s} s)` +
        (current.warnings.length ? `<br><span style="color:#ffb74d">${current.warnings.map(esc).join('<br>')}</span>` : '');
      await showResult(current);
      if (current.osm_pending && !opts.quiet) waitForOsm(current.osm_key);
    } catch (e) {
      clearInterval(tick);
      $('okStatus').innerHTML = `<span style="color:#ff8a80">Analysis failed: ${esc(e.message)}</span>`;
    } finally { $('okRun').disabled = false; }
  }
  $('okRun').onclick = () => run();

  // Overpass was slow: poll until the background OSM download is cached, then re-run (cached, ~1 s).
  function waitForOsm(key) {
    let n = 0;
    osmPoll = setInterval(async () => {
      if (++n > 36) { clearInterval(osmPoll); osmPoll = null; return; }   // give up after ~3 min
      try {
        const r = await (await fetch(API + 'osm_ready/' + key)).json();
        if (r.ready) { clearInterval(osmPoll); osmPoll = null; $('okStatus').textContent = 'OSM arrived - re-running...'; run({ quiet: true }); }
      } catch (e) { /* keep polling */ }
    }, 5000);
  }

  // ---------------- display ----------------
  const LAYERS = [  // [key, label, default on, kind]
    ['mcoo', 'MCOO (mobility classes)', true, 'png'],
    ['observation', 'O - Viewshed / dead space', false, 'png'],
    ['obstacles', 'O - Obstacles', false, 'png'],
    ['cover', 'C - Cover', false, 'png'],
    ['concealment', 'C - Concealment', false, 'png'],
    ['avenues', 'A - Avenues of approach (least-cost)', true, 'vec'],
    ['roads', 'A - OSM roads & tracks', true, 'vec'],
    ['rail', 'A - OSM railways', true, 'vec'],
    ['waterways', 'O - OSM rivers & streams', true, 'vec'],
    ['key_terrain', 'K - Key terrain candidates', true, 'vec'],
    ['aoi', 'Analysis circle', true, 'vec']
  ];
  const ROAD_STYLE = { motorway: ['#e8590c', 5], trunk: ['#e8590c', 4.5], primary: ['#f08c00', 4], secondary: ['#fab005', 3.5],
    tertiary: ['#ffe066', 3], unclassified: ['#fff3bf', 2.5], track: ['#a0522d', 2], path: ['#d2b48c', 1.5] };

  function ktIcon() {
    const cv = document.createElement('canvas'); cv.width = cv.height = 22; const g = cv.getContext('2d');
    g.fillStyle = '#7b2cbf'; g.strokeStyle = '#fff'; g.lineWidth = 2;
    g.beginPath(); g.moveTo(11, 2); g.lineTo(20, 19); g.lineTo(2, 19); g.closePath(); g.fill(); g.stroke();
    g.fillStyle = '#fff'; g.font = 'bold 10px sans-serif'; g.textAlign = 'center'; g.fillText('K', 11, 16);
    return cv.toDataURL();
  }
  const KT_ICON = ktIcon();

  async function addPng(key, L) {
    const provider = await C.SingleTileImageryProvider.fromUrl(API + L.url, {
      rectangle: C.Rectangle.fromDegrees(...L.bounds), credit: 'OAKOC analysis (Copernicus GLO-30, ESA WorldCover 2021, OSM)' });
    const layer = viewer.imageryLayers.addImageryProvider(provider);
    layer.alpha = 1.0;
    overlay[key] = layer;
  }

  async function addVec(key, fc) {
    const ds = new C.CustomDataSource('oakoc-' + key);
    for (const f of fc.features) {
      const g = f.geometry, p = f.properties || {};
      if (g.type === 'LineString' || g.type === 'Polygon') {
        const coords = g.type === 'Polygon' ? g.coordinates[0] : g.coordinates;
        // With terrain on, draw at DEM height (z from the service) x exaggeration, plus a small lift; parts hidden
        // behind ridges are drawn faded (depthFailMaterial). Cesium clamp-to-ground lines vanish on high,
        // exaggerated terrain, so they are only used when terrain is off.
        const draped = G.terrainOn() && coords[0].length > 2;
        const ex = scene.verticalExaggeration, lift = 12;
        const positions = draped
          ? C.Cartesian3.fromDegreesArrayHeights(coords.flatMap((c) => [c[0], c[1], c[2] * ex + lift]))
          : C.Cartesian3.fromDegreesArray(coords.flatMap((c) => [c[0], c[1]]));
        let color = C.Color.WHITE, width = 2, dash = null;
        if (key === 'avenues') { color = C.Color.fromCssColorString('#111'); dash = C.Color.WHITE.withAlpha(0.8); width = 5; }
        else if (key === 'roads') { const st = ROAD_STYLE[p.highway] || ['#ffffff', 2]; color = C.Color.fromCssColorString(st[0]); width = st[1]; }
        else if (key === 'rail') { color = C.Color.BLACK; dash = C.Color.WHITE; width = 3; }
        else if (key === 'waterways') { color = C.Color.fromCssColorString(p.waterway === 'river' || p.waterway === 'canal' ? '#1e6eff' : '#64a0ff'); width = p.waterway === 'river' ? 4 : 2; }
        else if (key === 'aoi') { color = C.Color.fromCssColorString('#c9a0ff'); dash = C.Color.TRANSPARENT; width = 3; }
        const mat = (a) => dash ? new C.PolylineDashMaterialProperty({ color: color.withAlpha(a), gapColor: dash.withAlpha(dash.alpha * a), dashLength: 18 })
                                : new C.ColorMaterialProperty(color.withAlpha(a));
        const polyline = draped
          ? { positions, width, material: mat(1), depthFailMaterial: mat(0.3), arcType: C.ArcType.NONE }
          : { positions, width, material: mat(1), clampToGround: true };
        ds.entities.add({ polyline,
          name: key === 'avenues' ? `Avenue ${p.direction}` : (p.name || p.highway || p.waterway || p.railway || key),
          description: key === 'avenues' ? avenueHtml(p) : undefined });
      } else if (g.type === 'Point') {
        const [lon, lat] = g.coordinates;
        ds.entities.add({ position: C.Cartesian3.fromDegrees(lon, lat), name: p.name,
          billboard: { image: KT_ICON, heightReference: C.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: Number.POSITIVE_INFINITY },
          label: { text: p.kind, font: '12px sans-serif', fillColor: C.Color.WHITE, outlineColor: C.Color.BLACK, outlineWidth: 3,
                   style: C.LabelStyle.FILL_AND_OUTLINE, pixelOffset: new C.Cartesian2(0, -20), heightReference: C.HeightReference.CLAMP_TO_GROUND,
                   disableDepthTestDistance: Number.POSITIVE_INFINITY, distanceDisplayCondition: new C.DistanceDisplayCondition(0, 60000) },
          description: `<p><b>Candidate only - analyst decides.</b></p><p>${esc(p.rationale)}</p>` +
            `<p>Elevation ${p.elevation_m ?? '?'} m; ${p.distance_m ?? '?'} m at ${p.bearing_deg ?? '?'}&deg; (grid) from the analysis point.</p>` });
      }
    }
    await viewer.dataSources.add(ds);
    overlay[key] = ds;
  }

  const avenueHtml = (p) => `<p>Least-cost path from the ${esc(p.direction)} edge to the analysis point.</p>` +
    `<p>${p.length_km} km; unrestricted ${p.pct_unrestricted} %, restricted ${p.pct_restricted} %, severely restricted ${p.pct_severe} %.</p>` +
    `<p>Narrowest unrestricted stretch (10th percentile) ${p.min_width_m} m -> ${esc(p.corridor_class)} corridor (ATP 2-01.3 Table 4-2).</p>`;

  async function showResult(res) {
    const box = $('okLayers'); box.innerHTML = '';
    for (const [key, label, on, kind] of LAYERS) {
      const L = kind === 'png' ? res.layers[key] : null;
      const id = 'okL_' + key;
      box.insertAdjacentHTML('beforeend', `<label class="row"><input type="checkbox" id="${id}" ${on ? 'checked' : ''}> ${esc(L ? L.title : label)}</label>`);
      if (L) box.insertAdjacentHTML('beforeend', '<div class="legend">' + L.legend.map(([col, txt]) =>
        `<span class="lg ${col === 'hatch-1' ? 'h1' : col === 'hatch-2' ? 'h2' : ''}" style="${col.startsWith('#') ? 'background:' + col : ''}"></span>${esc(txt)}`).join('<br>') + '</div>');
      const toggle = async (show) => {
        if (show && !overlay[key]) { kind === 'png' ? await addPng(key, L) : await addVec(key, res.vectors[key]); }
        if (overlay[key]) overlay[key].show = show;
      };
      $(id).onchange = (e) => toggle(e.target.checked);
      if (on) await toggle(true);
    }
    numbers(res); candidates(res); avenuesTable(res);
    $('okGpkg').href = API + `export/${res.id}.gpkg`; $('okGeojson').href = API + `export/${res.id}.geojson`;
    $('okTitle').value = res.request.battle_name ? `${res.request.battle_name} - OAKOC` : '';
    $('okSaveStatus').textContent = '';
    $('okSources').innerHTML = 'Data: ' + Object.values(res.data_sources).map(esc).join('; ') + '.<br>' + esc(res.caveat);
    $('okResults').style.display = '';
    // oblique view of the analysis area
    const ctr = C.Cartesian3.fromDegrees(res.request.lon, res.request.lat, G.terrainOn() ? (res.summary.observation.click_elevation_m || 0) * scene.verticalExaggeration : 0);
    viewer.camera.flyToBoundingSphere(new C.BoundingSphere(ctr, res.request.radius_m), {
      offset: new C.HeadingPitchRange(C.Math.toRadians(0), C.Math.toRadians(-38), res.request.radius_m * 2.6), duration: 2 });
  }

  function numbers(res) {
    const s = res.summary, o = s.observation, m = s.mobility, osm = s.osm;
    const row = (k, v) => `<tr><td>${k}</td><td>${v}</td></tr>`;
    $('okNumbers').innerHTML = '<table class="nums">' +
      row('O: visible within radius', `${o.pct_visible} % (from click ${o.pct_visible_from_click} %, from high point ${o.pct_visible_from_high_point} %)`) +
      row('O: dominant high point', `${o.high_point.elevation_m} m, ${(o.high_point.distance_m / 1000).toFixed(1)} km at ${o.high_point.bearing_deg}&deg;; click point ${o.click_elevation_m} m`) +
      row('O: relief / ruggedness', `${o.relief_m} m relief; TRI ${o.tri_mean_m} m`) +
      row(`Mobility (${esc(m.profile)})`, `unrestricted ${m.pct_unrestricted} %, restricted ${m.pct_restricted} %, severely restricted ${m.pct_severe} %`) +
      row('Slope only', `&lt;${m.slope_only.thresholds_pct[0]} %: ${m.slope_only.pct_lt} %, ${m.slope_only.thresholds_pct[0]}-${m.slope_only.thresholds_pct[1]} %: ${m.slope_only.pct_mid} %, &gt;${m.slope_only.thresholds_pct[1]} %: ${m.slope_only.pct_gt} %`) +
      row('Land cover', `forest ${m.pct_forest} %, built-up ${m.pct_builtup} %, water ${m.pct_water} %, wetland ${m.pct_wetland} %`) +
      row('A: OSM', `${osm.roads} roads/tracks, ${osm.rail} rail, ${osm.waterways} waterways, ${osm.bridges} bridges, ${osm.airfields} airfields; road density ${osm.road_density_km_per_km2} km/km&sup2;`) +
      row('C: cover (Table B-3)', `good ${s.cover.pct_good} %, fair ${s.cover.pct_fair} %, poor ${s.cover.pct_poor} %`) +
      row('C: concealment (Table B-4)', `none ${s.concealment.pct_none} %, poor ${s.concealment.pct_poor} %, fair ${s.concealment.pct_fair} %, good ${s.concealment.pct_good} %, excellent ${s.concealment.pct_excellent} %`) +
      '</table>';
  }

  function candidates(res) {
    const feats = res.vectors.key_terrain.features;
    $('okKT').innerHTML = feats.length ? '' : '<span class="muted">none found</span>';
    feats.forEach((f) => {
      const p = f.properties, d = document.createElement('div'); d.className = 'kt';
      d.innerHTML = `<b>${esc(p.name)}</b> <span class="muted">${p.distance_m != null ? (p.distance_m / 1000).toFixed(1) + ' km @ ' + p.bearing_deg + '&deg;' : ''}</span><br>${esc(p.rationale)}`;
      d.onclick = () => {
        const [lon, lat] = f.geometry.coordinates;
        const h = G.terrainOn() && p.elevation_m ? p.elevation_m * scene.verticalExaggeration : 0;
        viewer.camera.flyToBoundingSphere(new C.BoundingSphere(C.Cartesian3.fromDegrees(lon, lat, h), 1),
          { offset: new C.HeadingPitchRange(C.Math.toRadians(30), C.Math.toRadians(-20), 4000), duration: 1.5 });
      };
      $('okKT').appendChild(d);
    });
  }

  function avenuesTable(res) {
    const a = res.summary.avenues;
    $('okAA').innerHTML = '<table class="nums"><tr><td>dir</td><td>km</td><td>unres / res / sev %</td><td>narrowest</td></tr>' +
      a.map((x) => `<tr><td>${x.direction}</td><td>${x.length_km}</td><td>${x.pct_unrestricted} / ${x.pct_restricted} / ${x.pct_severe}</td><td>${x.min_width_m} m (${esc(x.corridor_class)})</td></tr>`).join('') +
      '</table><div class="muted">Corridor size classes: ATP 2-01.3 Table 4-2 typical widths (company 500 m, battalion 1.5 km, brigade 3 km, division 6 km). Costs are assumptions (thresholds panel).</div>';
  }

  function clearOverlays() {
    for (const [k, o] of Object.entries(overlay)) {
      if (o instanceof C.ImageryLayer) viewer.imageryLayers.remove(o, true); else viewer.dataSources.remove(o, true);
      delete overlay[k];
    }
  }
  $('okClear').onclick = () => { clearOverlays(); current = null; $('okResults').style.display = 'none'; $('okStatus').textContent = ''; pickMarker.show = false; };

  // ---------------- save / export ----------------
  $('okSave').onclick = async () => {
    if (!current) return;
    $('okSaveStatus').textContent = 'Saving...';
    try {
      const r = await fetch(API + 'save', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: current.id, notes: $('okNotes').value, title: $('okTitle').value }) });
      if (!r.ok) throw new Error(await r.text());
      $('okSaveStatus').innerHTML = 'Saved to PostGIS. GeoServer layers: <b>milhist:oakoc_analyses</b>, oakoc_key_terrain, oakoc_avenues ' +
        '(toggle them in "Battles &amp; layers" &rarr; GeoServer layers).';
      G.reloadCapabilities();
    } catch (e) { $('okSaveStatus').textContent = 'Save failed: ' + e.message; }
  };

  // Rebuild the vector layers when terrain or exaggeration changes (heights are baked into the positions).
  async function redrawVectors() {
    if (!current) return;
    for (const [key, , , kind] of LAYERS) {
      if (kind !== 'vec' || !overlay[key]) continue;
      const show = overlay[key].show;
      viewer.dataSources.remove(overlay[key], true); delete overlay[key];
      if (show) await addVec(key, current.vectors[key]);
    }
  }
  ['exag', 'terrainOn'].forEach((id) => $(id) && $(id).addEventListener('change', () => setTimeout(redrawVectors, 300)));

  window.oakoc = { setPoint, run, current: () => current, showTab };
})();
