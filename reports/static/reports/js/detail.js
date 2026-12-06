/* RoofIQ – analysis detail: gauge, stats, map, charts, table, assistant, recompute */
(function () {
  const $ = id => document.getElementById(id);
  const R = JSON.parse($('resultData').textContent);
  const chatHistory = JSON.parse($('chatData').textContent) || [];
  const analysisId = $('analysisMeta').dataset.id;
  const S = R.summary;
  const segs = R.segments;
  const fmt = RIQ.fmt;

  // --- Gauge + animated stats -------------------------------------------------
  const score = S.roof_score;
  const color = RIQ.scoreColor(score);
  const bar = $('gaugeBar');
  bar.style.stroke = color;
  $('scorePill').style.background = color;
  requestAnimationFrame(() => {
    setTimeout(() => { bar.style.strokeDashoffset = 540.35 * (1 - score / 100); }, 120);
  });
  animateNumber($('gaugeValue'), score, 0, 1300);
  document.querySelectorAll('[data-num]').forEach(el => {
    const unit = el.querySelector('small');
    const v = parseFloat(String(el.dataset.num).replace(',', '.'));
    const dec = +(el.dataset.dec || 0);
    const span = document.createElement('span');
    el.textContent = '';
    el.appendChild(span);
    if (unit) el.appendChild(unit);
    animateNumber(span, isNaN(v) ? 0 : v, dec, 1100);
  });
  function animateNumber(el, target, dec, ms) {
    const t0 = performance.now();
    function step(t) {
      const k = Math.min(1, (t - t0) / ms);
      const e = 1 - Math.pow(1 - k, 3);
      el.textContent = fmt(target * e, dec);
      if (k < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  // --- Map --------------------------------------------------------------------
  const map = L.map('map', { zoomControl: true, maxZoom: 21 });
  const bases = RIQ.baseLayers(JSON.parse($('ortoTiles').textContent));
  bases['Ortofoto ČR (ČÚZK)'].addTo(map);
  const footprint = L.geoJSON(R.building.footprint, { style: { color: '#ffffff', weight: 2, dashArray: '5 4', fill: false } }).addTo(map);
  const segLayers = {};
  const segGroup = L.featureGroup();
  const labelGroup = L.featureGroup();
  segs.forEach(sg => {
    const c = RIQ.scoreColor(sg.score);
    const lyr = L.geoJSON(sg.geometry, {
      style: { color: c, weight: 2, fillColor: c, fillOpacity: sg.selected ? 0.42 : 0.22 }
    });
    lyr.on('click', () => selectSeg(sg.id));
    lyr.bindTooltip(`${sg.name}: ${sg.orientation_name}, ${fmt(sg.slope_deg)}°, skóre ${sg.score}`, { sticky: true });
    lyr.addTo(segGroup);
    segLayers[sg.id] = lyr;
    L.marker([sg.centroid[1], sg.centroid[0]], {
      icon: L.divIcon({ className: 'riq-seg-label', html: String(sg.id), iconSize: [22, 22] }), interactive: false
    }).addTo(labelGroup);
  });
  segGroup.addTo(map);
  labelGroup.addTo(map);
  const panelGroup = L.featureGroup();
  segs.forEach(sg => (sg.panels_geojson || []).forEach(p => {
    L.geoJSON(p, { style: { color: '#0f172a', weight: 0.6, fillColor: '#1e3a8a', fillOpacity: 0.75 }, interactive: false }).addTo(panelGroup);
  }));
  panelGroup.addTo(map);
  const km = RIQ.cadastreLayer(JSON.parse($('kmWms').textContent));
  L.control.layers(bases, {
    'Střešní segmenty (skóre)': segGroup, 'Čísla segmentů': labelGroup, 'Rozmístění panelů': panelGroup,
    'Půdorys RÚIAN': footprint, 'Katastrální mapa': km
  }, { collapsed: window.innerWidth < 1200 }).addTo(map);
  L.control.scale({ imperial: false }).addTo(map);
  const legend = L.control({ position: 'bottomright' });
  legend.onAdd = () => {
    const d = L.DomUtil.create('div', 'riq-legend');
    d.innerHTML = '<b>Skóre segmentu</b><br>' +
      [['≥ 75 velmi vhodné', 75], ['60–74 vhodné', 60], ['45–59 podmíněně', 45], ['< 45 málo vhodné', 0]]
        .map(([t, v]) => `<i style="background:${RIQ.scoreColor(v)}"></i>${t}`).join('<br>') +
      '<br><i style="background:#1e3a8a"></i>panely (návrh)';
    return d;
  };
  legend.addTo(map);
  map.fitBounds(footprint.getBounds(), { padding: [30, 30], maxZoom: 20 });

  // --- Segment detail -------------------------------------------------------------
  let activeId = null;
  function selectSeg(id) {
    activeId = id;
    const sg = segs.find(x => x.id === id);
    Object.entries(segLayers).forEach(([k, l]) => l.setStyle({ weight: +k === id ? 4 : 2 }));
    document.querySelectorAll('#segTable tbody tr').forEach(tr => tr.classList.toggle('active', +tr.dataset.id === id));
    const sh = sg.shading || {};
    const f = sg.score_factors || {};
    const prod = sg.production || {};
    const row = (k, v) => `<dt>${k}</dt><dd>${v}</dd>`;
    $('segDetail').innerHTML = `
      <div class="d-flex align-items-center gap-3 mb-3">
        <div class="riq-mini-score" style="background:${RIQ.scoreColor(sg.score)}">${sg.score}</div>
        <div><div class="fw-bold">${RIQ.esc(sg.name)}</div><div class="small riq-muted">${RIQ.esc(sg.score_label)}${sg.selected ? ' · zahrnut do návrhu' : ''}</div></div>
      </div>
      <dl class="riq-kv mb-3">
        ${row('Orientace', sg.is_flat ? 'plochá střecha' : `${RIQ.esc(sg.orientation_name)} (${fmt(sg.aspect_deg)}°)`)}
        ${row('Sklon', `${fmt(sg.slope_deg, 1)}°${sg.is_flat ? ' – plochá' : ''}`)}
        ${row('Plocha (skutečná)', `${fmt(sg.true_area_m2, 1)} m²`)}
        ${row('Plocha (půdorys)', `${fmt(sg.plan_area_m2, 1)} m²`)}
        ${row('Výška nad terénem', sg.height_above_terrain_m != null ? `${fmt(sg.height_above_terrain_m, 1)} m` : '–')}
        ${row('Relativní ozáření', `${fmt(sg.relative_irradiation * 100)} % optima`)}
        ${row('Zastínění', sh.total_loss_pct != null ? `~${fmt(sh.total_loss_pct, 1)} % (přímé ${fmt(sh.beam_loss_pct, 1)} %)` : 'nevyhodnoceno')}
        ${row('Panely', `${sg.panel_count} ks${sg.max_panel_count && !sg.selected ? ` (vejde se ${sg.max_panel_count}, nezahrnuto)` : ''}`)}
        ${row('Výkon / výroba', `${fmt(sg.kwp, 2)} kWp${prod.annual_kwh ? ` · ${fmt(prod.annual_kwh)} kWh/rok` : ''}`)}
        ${row('Montáž', `${fmt(sg.mount_tilt_deg)}° / azimut ${fmt(sg.mount_azimuth_deg)}°`)}
        ${row('Spolehlivost', `${RIQ.esc(sg.reliability)}${sg.plane_rmse_m != null ? ` (RMSE ${fmt(sg.plane_rmse_m, 2)} m)` : ''}`)}
      </dl>
      <div class="riq-eyebrow mb-1">Složky skóre</div>
      ${[['irradiation', 'Ozáření'], ['shading', 'Zastínění'], ['area', 'Plocha'], ['mounting', 'Sklon/montáž']].map(([k, t]) => `
        <div class="d-flex align-items-center gap-2 small mb-1"><span style="width:96px">${t}</span>
          <div class="progress flex-grow-1" style="height:7px"><div class="progress-bar" style="width:${(f[k] || 0) * 100}%;background:${RIQ.scoreColor((f[k] || 0) * 100)}"></div></div>
          <span style="width:36px" class="text-end">${fmt((f[k] || 0) * 100)}</span></div>`).join('')}
      ${sh.horizon_deg ? '<div class="riq-eyebrow mt-3 mb-1">Horizont (překážky kolem segmentu)</div><canvas id="chHorizon" height="170"></canvas>' : ''}`;
    if (sh.horizon_deg) drawHorizon(sh.horizon_deg);
  }

  let horizonChart = null;
  function drawHorizon(h) {
    if (horizonChart) horizonChart.destroy();
    const labels = h.map((_, i) => i * 10);
    horizonChart = new Chart($('chHorizon'), {
      type: 'radar',
      data: {
        labels: labels.map(a => ({ 0: 'S', 90: 'V', 180: 'J', 270: 'Z' }[a] || '')),
        datasets: [{ data: h, borderColor: '#14532d', backgroundColor: 'rgba(22,163,74,.2)', pointRadius: 0, borderWidth: 1.5 }]
      },
      options: {
        plugins: { legend: { display: false }, tooltip: { callbacks: { title: c => `azimut ${labels[c[0].dataIndex]}°`, label: c => `výška horizontu ${fmt(c.raw, 1)}°` } } },
        scales: { r: { suggestedMin: 0, suggestedMax: Math.max(20, Math.ceil(Math.max(...h) / 10) * 10), ticks: { display: false } } }
      }
    });
  }

  // --- Table -------------------------------------------------------------------------
  $('segTable').querySelector('tbody').innerHTML = segs.map(sg => {
    const sh = sg.shading || {};
    return `<tr data-id="${sg.id}">
      <td><span class="riq-dot" style="background:${RIQ.scoreColor(sg.score)}"></span>${sg.id}</td>
      <td>${RIQ.esc(sg.orientation_name)}</td>
      <td class="text-end">${sg.is_flat ? '–' : fmt(sg.aspect_deg) + '°'}</td>
      <td class="text-end">${fmt(sg.slope_deg)}°</td>
      <td class="text-end">${fmt(sg.true_area_m2)} m²</td>
      <td class="text-end">${sh.total_loss_pct != null ? fmt(sh.total_loss_pct) + ' %' : '–'}</td>
      <td class="text-end">${fmt(sg.relative_irradiation * 100)} %</td>
      <td class="text-end fw-bold" style="color:${RIQ.scoreColor(sg.score)}">${sg.score}</td>
      <td class="text-end">${sg.panel_count}</td>
      <td class="text-end">${fmt(sg.kwp, 1)}</td>
      <td class="text-end">${sg.production ? fmt(sg.production.annual_kwh) : '–'}</td>
      <td><span class="small riq-muted">${RIQ.esc(sg.reliability)}</span></td></tr>`;
  }).join('');
  $('segTable').addEventListener('click', e => {
    const tr = e.target.closest('tr[data-id]');
    if (!tr) return;
    selectSeg(+tr.dataset.id);
    map.fitBounds(segLayers[+tr.dataset.id].getBounds(), { maxZoom: 21, padding: [60, 60] });
    $('map').scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
  const best = (R.explanation.best_segment_ids || [])[0] || (segs[0] && segs[0].id);
  if (best) selectSeg(best);

  // --- Charts ---------------------------------------------------------------------------
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = '#64748b';
  Chart.defaults.plugins.legend.labels.boxWidth = 12;
  const grid = { color: '#eef2f0' };

  new Chart($('chScores'), {
    type: 'bar',
    data: {
      labels: segs.map(s => `${s.id} · ${s.orientation_name}`),
      datasets: [{ label: 'Skóre', data: segs.map(s => s.score), backgroundColor: segs.map(s => RIQ.scoreColor(s.score)), borderRadius: 6 }]
    },
    options: {
      plugins: { legend: { display: false } },
      scales: { y: { min: 0, max: 100, grid }, x: { grid: { display: false } } },
      onClick: (_, el) => { if (el.length) selectSeg(segs[el[0].index].id); }
    }
  });

  const months = ['led', 'úno', 'bře', 'dub', 'kvě', 'čvn', 'čvc', 'srp', 'zář', 'říj', 'lis', 'pro'];
  new Chart($('chMonthly'), {
    type: 'bar',
    data: {
      labels: months,
      datasets: [{
        label: S.production_is_demo ? 'kWh (DEMO)' : 'kWh (PVGIS)', data: S.monthly_kwh,
        backgroundColor: S.production_is_demo ? '#fbbf24' : months.map((_, i) => `hsl(${140 - Math.abs(i - 5.5) * 6}, 62%, ${30 + Math.abs(i - 5.5) * 3}%)`),
        borderRadius: 6
      }]
    },
    options: { plugins: { legend: { display: true, position: 'bottom' } }, scales: { y: { beginAtZero: true, grid }, x: { grid: { display: false } } } }
  });

  const sectors = ['J', 'JZ', 'Z', 'SZ', 'S', 'SV', 'V', 'JV', 'FLAT'];
  const sectorNames = { J: 'jih', JZ: 'jihozápad', Z: 'západ', SZ: 'severozápad', S: 'sever', SV: 'severovýchod', V: 'východ', JV: 'jihovýchod', FLAT: 'plochá' };
  const sectorColors = { J: '#15803d', JZ: '#4d7c0f', Z: '#a16207', SZ: '#b45309', S: '#b91c1c', SV: '#c2410c', V: '#ca8a04', JV: '#65a30d', FLAT: '#0e7490' };
  const areaBy = sectors.map(k => segs.filter(s => s.sector === k).reduce((a, s) => a + s.true_area_m2, 0));
  const used = sectors.map((k, i) => [k, areaBy[i]]).filter(x => x[1] > 0);
  new Chart($('chOrient'), {
    type: 'doughnut',
    data: {
      labels: used.map(x => sectorNames[x[0]]),
      datasets: [{ data: used.map(x => Math.round(x[1])), backgroundColor: used.map(x => sectorColors[x[0]]), borderWidth: 2 }]
    },
    options: {
      cutout: '58%',
      plugins: { legend: { position: 'right' }, tooltip: { callbacks: { label: c => ` ${c.label}: ${fmt(c.raw)} m²` } } }
    }
  });

  new Chart($('chSlope'), {
    type: 'bar',
    data: {
      labels: segs.map(s => `Segment ${s.id}`),
      datasets: [{
        label: 'Sklon [°]', data: segs.map(s => s.slope_deg), borderRadius: 6,
        backgroundColor: segs.map(s => s.slope_deg < 10 ? '#0e7490' : (s.slope_deg <= 50 ? '#16a34a' : (s.slope_deg <= 60 ? '#ca8a04' : '#dc2626')))
      }]
    },
    options: {
      indexAxis: 'y',
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: c => ` ${fmt(c.raw, 1)}°` } } },
      scales: { x: { min: 0, max: 90, grid, title: { display: true, text: 'zelená 10–50° = vhodný sklon pro montáž' } }, y: { grid: { display: false } } }
    }
  });

  // --- Recompute ---------------------------------------------------------------------------
  $('paramsForm').addEventListener('submit', async e => {
    e.preventDefault();
    const params = {};
    new FormData(e.target).forEach((v, k) => { params[k] = parseFloat(v); });
    const msg = $('paramsMsg');
    msg.className = 'small riq-muted';
    msg.textContent = 'Přepočítávám…';
    try {
      await RIQ.api(`/api/analysis/${analysisId}/recompute/`, { method: 'POST', body: { params } });
      window.location.reload();
    } catch (err) {
      msg.className = 'small text-danger';
      msg.textContent = err.error + (err.fields ? ' ' + Object.entries(err.fields).map(([k, v]) => `${k}: ${v}`).join(', ') : '');
    }
  });

  // --- Assistant ----------------------------------------------------------------------------
  const chat = $('chat');
  function addMsg(role, text, mode) {
    const d = document.createElement('div');
    d.className = `riq-msg ${role}`;
    d.textContent = text;
    if (role === 'assistant' && mode) {
      const m = document.createElement('span');
      m.className = 'riq-msg-mode';
      m.textContent = mode === 'rules' ? 'odpověď z pravidel nad vypočtenými daty' : `odpověď LLM (${mode}) nad vypočtenými daty`;
      d.appendChild(m);
    }
    chat.appendChild(d);
    chat.scrollTop = chat.scrollHeight;
    return d;
  }
  if (!chatHistory.length) {
    addMsg('assistant', R.explanation.headline + '\n\nZeptejte se mě na cokoli k výsledkům této analýzy.');
  } else {
    chatHistory.forEach(m => addMsg(m.role, m.content, m.mode));
  }
  let asking = false;
  async function ask(q) {
    q = (q || '').trim();
    if (!q || asking) return;
    asking = true;
    addMsg('user', q);
    const typing = addMsg('assistant', '');
    typing.innerHTML = '<span class="riq-typing"><span></span><span></span><span></span></span>';
    try {
      const r = await RIQ.api(`/api/analysis/${analysisId}/ask/`, { method: 'POST', body: { question: q } });
      typing.remove();
      addMsg('assistant', r.answer, r.mode);
    } catch (e) {
      typing.remove();
      addMsg('assistant', 'Odpověď se nepodařilo získat: ' + e.error);
    }
    asking = false;
  }
  $('chatForm').addEventListener('submit', e => { e.preventDefault(); const i = $('chatInput'); ask(i.value); i.value = ''; });
  document.querySelectorAll('[data-ask]').forEach(b => b.addEventListener('click', () => ask(b.dataset.ask)));
})();
