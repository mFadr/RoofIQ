/* RoofIQ – dashboard: search, map, building selection, manual drawing, analysis start */
(function () {
  const $ = id => document.getElementById(id);
  const ortoUrl = JSON.parse($('ortoTiles').textContent);
  const kmUrl = JSON.parse($('kmWms').textContent);

  document.querySelectorAll('.riq-mini-score').forEach(el => {
    el.style.background = RIQ.scoreColor(+el.dataset.score);
  });

  // --- Map -----------------------------------------------------------------
  const map = L.map('map', { zoomControl: true, minZoom: 6 }).setView([49.8, 15.5], 7);
  const bases = RIQ.baseLayers(ortoUrl);
  bases['Ortofoto ČR (ČÚZK)'].addTo(map);
  const km = RIQ.cadastreLayer(kmUrl);
  const selLayer = L.featureGroup().addTo(map);
  const drawLayer = L.featureGroup().addTo(map);
  L.control.layers(bases, { 'Katastrální mapa': km, 'Vybraná budova': selLayer }, { collapsed: true }).addTo(map);
  L.control.scale({ imperial: false }).addTo(map);
  map.setMaxBounds([[47.5, 10.5], [52.2, 20.0]]);

  let selected = null;    // {lat, lon, feature}
  let drawing = null;     // array of latlngs
  let busy = false;

  function updateHint() {
    const hint = $('mapHint');
    if (drawing) { hint.textContent = 'Klikáním zakreslete obrys střechy, pak „Dokončit oblast“'; hint.classList.remove('d-none'); return; }
    if (map.getZoom() < 16) { hint.textContent = 'Přibližte mapu a klikněte na budovu'; hint.classList.remove('d-none'); }
    else if (!selected) { hint.textContent = 'Klikněte na budovu'; hint.classList.remove('d-none'); }
    else hint.classList.add('d-none');
  }
  map.on('zoomend', updateHint);

  function showMsg(text, kind = 'warning') {
    const m = $('msg');
    m.className = `alert alert-${kind} riq-alert small`;
    m.innerHTML = text;
    m.classList.remove('d-none');
  }
  function hideMsg() { $('msg').classList.add('d-none'); }

  // --- Building selection ----------------------------------------------------
  function clearSelection() {
    selected = null;
    selLayer.clearLayers();
    $('buildingCard').classList.add('d-none');
    $('analyzeBtn').disabled = !drawingPolygon();
    updateHint();
  }
  $('bClear').addEventListener('click', clearSelection);

  async function selectAt(lat, lon, fly = false) {
    if (busy) return;
    hideMsg();
    selLayer.clearLayers();
    const marker = L.circleMarker([lat, lon], { radius: 6, color: '#14532d', fillColor: '#facc15', fillOpacity: 1 }).addTo(selLayer);
    try {
      const f = await RIQ.api(`/api/building/?lat=${lat}&lon=${lon}`);
      selLayer.clearLayers();
      const gj = L.geoJSON(f, { style: { color: '#facc15', weight: 3, fillColor: '#16a34a', fillOpacity: 0.25 } }).addTo(selLayer);
      if (fly) map.fitBounds(gj.getBounds(), { maxZoom: 19, padding: [40, 40] });
      selected = { lat, lon, feature: f };
      renderBuilding(f.properties);
      $('analyzeBtn').disabled = false;
    } catch (e) {
      selected = null;
      $('buildingCard').classList.add('d-none');
      $('analyzeBtn').disabled = true;
      if (e.allow_manual) {
        showMsg(`${RIQ.esc(e.error)} Můžete <a href="#" id="msgDraw">zakreslit oblast ručně</a>.`);
        const a = document.getElementById('msgDraw');
        if (a) a.addEventListener('click', ev => { ev.preventDefault(); startDraw(); });
      } else {
        showMsg(RIQ.esc(e.error), 'danger');
      }
      marker.setStyle({ fillColor: '#dc2626' });
    }
    updateHint();
  }

  function renderBuilding(p) {
    $('bAddress').textContent = p.address || `Stavební objekt ${p.ruian_code}`;
    const rows = [
      ['Kód RÚIAN', p.ruian_code],
      ['Č. domovní', p.house_numbers],
      ['Půdorys', p.footprint_area_m2 ? `${RIQ.fmt(p.footprint_area_m2)} m²` : null],
      ['Podlaží', p.floors],
      ['Dokončení', p.completed ? new Date(p.completed).getFullYear() : null],
      ['Parcela', p.parcel && p.parcel.parcel_number ? `${p.parcel.parcel_number}${p.parcel.cadastral_area_name ? ', k. ú. ' + p.parcel.cadastral_area_name : ''}` : null],
    ].filter(r => r[1] !== null && r[1] !== undefined && r[1] !== '');
    $('bAttrs').innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${RIQ.esc(v)}</dd>`).join('');
    $('buildingCard').classList.remove('d-none');
  }

  map.on('click', e => {
    if (drawing) { addVertex(e.latlng); return; }
    if (map.getZoom() < 16) { map.setView(e.latlng, 18); return; }
    selectAt(e.latlng.lat, e.latlng.lng);
  });

  // --- Search ------------------------------------------------------------------
  const q = $('q'), sug = $('suggest');
  let timer = null, results = [], activeIdx = -1, lastQ = '';

  function renderSuggest() {
    if (!results.length) { sug.classList.add('d-none'); return; }
    sug.innerHTML = results.map((r, i) => `
      <button type="button" role="option" data-i="${i}" class="${i === activeIdx ? 'active' : ''}">
        <i class="bi ${r.is_building ? 'bi-house-door' : 'bi-geo'}"></i><span>${RIQ.esc(r.label)}</span></button>`).join('');
    sug.classList.remove('d-none');
  }
  async function doSearch(text) {
    if (text.length < 2 || text === lastQ) return;
    lastQ = text;
    try {
      const data = await RIQ.api(`/api/geocode/?q=${encodeURIComponent(text)}`);
      results = data.results;
      activeIdx = -1;
      if (!results.length) {
        sug.innerHTML = '<div class="p-3 small riq-muted">Nic nenalezeno. Zkuste upřesnit adresu.</div>';
        sug.classList.remove('d-none');
      } else renderSuggest();
    } catch (e) {
      sug.innerHTML = `<div class="p-3 small text-danger">${RIQ.esc(e.error)}</div>`;
      sug.classList.remove('d-none');
    }
  }
  function choose(r) {
    sug.classList.add('d-none');
    q.value = r.label;
    if (r.is_building) {
      map.setView([r.lat, r.lon], 19);
      selectAt(r.lat, r.lon, true);
    } else if (r.bbox) {
      clearSelection();
      map.fitBounds([[r.bbox[0], r.bbox[2]], [r.bbox[1], r.bbox[3]]], { maxZoom: 18 });
    } else {
      clearSelection();
      map.setView([r.lat, r.lon], 17);
    }
  }
  q.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => doSearch(q.value.trim()), 450);
  });
  q.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' && results.length) { activeIdx = (activeIdx + 1) % results.length; renderSuggest(); e.preventDefault(); }
    if (e.key === 'ArrowUp' && results.length) { activeIdx = (activeIdx - 1 + results.length) % results.length; renderSuggest(); e.preventDefault(); }
    if (e.key === 'Escape') sug.classList.add('d-none');
  });
  $('searchForm').addEventListener('submit', async e => {
    e.preventDefault();
    if (activeIdx >= 0 && results[activeIdx]) { choose(results[activeIdx]); return; }
    lastQ = '';
    await doSearch(q.value.trim());
    if (results.length) choose(results[0]);
  });
  sug.addEventListener('click', e => {
    const b = e.target.closest('button[data-i]');
    if (b) choose(results[+b.dataset.i]);
  });
  document.addEventListener('click', e => { if (!e.target.closest('.riq-search')) sug.classList.add('d-none'); });
  document.querySelectorAll('.riq-chip[data-q]').forEach(c => c.addEventListener('click', async () => {
    q.value = c.dataset.q; lastQ = '';
    await doSearch(q.value);
    if (results.length) choose(results[0]);
  }));

  // --- Manual drawing ---------------------------------------------------------
  let drawPoly = null, closedPolygon = null;
  function drawingPolygon() { return closedPolygon; }
  function startDraw() {
    clearSelection();
    hideMsg();
    drawLayer.clearLayers();
    closedPolygon = null;
    drawing = [];
    if (map.getZoom() < 17) showMsg('Nejdříve mapu přibližte na budovu (alespoň měřítko ulice).', 'info');
    $('drawToolbar').classList.remove('d-none');
    map.getContainer().style.cursor = 'crosshair';
    map.doubleClickZoom.disable();
    updateHint();
  }
  function addVertex(ll) {
    drawing.push(ll);
    drawLayer.clearLayers();
    drawing.forEach(p => L.circleMarker(p, { radius: 4, color: '#14532d', fillColor: '#facc15', fillOpacity: 1 }).addTo(drawLayer));
    drawPoly = L.polygon(drawing, { color: '#facc15', weight: 2, dashArray: '4 4', fillOpacity: .15 }).addTo(drawLayer);
  }
  function stopDraw() {
    drawing = null;
    $('drawToolbar').classList.add('d-none');
    map.getContainer().style.cursor = '';
    map.doubleClickZoom.enable();
    updateHint();
  }
  $('drawBtn').addEventListener('click', startDraw);
  $('drawUndo').addEventListener('click', () => {
    if (!drawing || !drawing.length) return;
    const pts = drawing.slice(0, -1);
    drawing = [];
    drawLayer.clearLayers();
    pts.forEach(addVertex);
  });
  $('drawCancel').addEventListener('click', () => { drawLayer.clearLayers(); closedPolygon = null; stopDraw(); $('analyzeBtn').disabled = !selected; });
  $('drawFinish').addEventListener('click', () => {
    if (!drawing || drawing.length < 3) { showMsg('Oblast musí mít alespoň 3 body.', 'info'); return; }
    const ring = drawing.map(p => [p.lng, p.lat]);
    ring.push(ring[0]);
    closedPolygon = { type: 'Polygon', coordinates: [ring] };
    drawLayer.clearLayers();
    L.polygon(drawing, { color: '#facc15', weight: 3, fillColor: '#16a34a', fillOpacity: .25 }).addTo(drawLayer);
    stopDraw();
    hideMsg();
    $('bAddress').textContent = 'Ručně zakreslená oblast';
    $('bAttrs').innerHTML = '<dt>Zdroj</dt><dd>ruční výběr (bez RÚIAN)</dd>';
    $('buildingCard').classList.remove('d-none');
    $('analyzeBtn').disabled = false;
  });

  // --- Analysis ---------------------------------------------------------------
  let stepTimer = null;
  function showLoading(on) {
    const el = $('loading');
    const steps = [...document.querySelectorAll('#loadingSteps li')];
    if (!on) { el.classList.remove('show'); clearInterval(stepTimer); return; }
    el.classList.add('show');
    let i = 0;
    steps.forEach(s => s.className = '');
    steps[0].className = 'now';
    stepTimer = setInterval(() => {
      if (i < steps.length - 1) { steps[i].className = 'done'; i++; steps[i].className = 'now'; }
    }, 2600);
  }

  $('analyzeBtn').addEventListener('click', async () => {
    if (busy) return;
    let body;
    if (closedPolygon) body = { polygon: closedPolygon };
    else if (selected) body = { lat: selected.lat, lon: selected.lon };
    else { showMsg('Nejdříve vyberte budovu na mapě.', 'info'); return; }
    busy = true;
    showLoading(true);
    try {
      const r = await RIQ.api('/api/analyze/', { method: 'POST', body });
      window.location.href = r.url;
    } catch (e) {
      showLoading(false);
      busy = false;
      showMsg(RIQ.esc(e.error || 'Analýza selhala.'), e.status === 404 ? 'warning' : 'danger');
    }
  });

  updateHint();
})();
