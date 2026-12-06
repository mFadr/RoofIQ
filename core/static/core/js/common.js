/* RoofIQ – shared helpers */
window.RIQ = (function () {
  function getCookie(name) {
    const m = document.cookie.match('(^|;)\\s*' + name + '\\s*=\\s*([^;]+)');
    return m ? decodeURIComponent(m.pop()) : '';
  }

  async function api(url, opts = {}) {
    const o = Object.assign({ headers: {} }, opts);
    o.headers['Accept'] = 'application/json';
    if (o.body && typeof o.body !== 'string') {
      o.body = JSON.stringify(o.body);
      o.headers['Content-Type'] = 'application/json';
    }
    if (o.method && o.method !== 'GET') o.headers['X-CSRFToken'] = getCookie('csrftoken');
    o.credentials = 'same-origin';
    let res;
    try {
      res = await fetch(url, o);
    } catch (e) {
      throw { status: 0, error: 'Nelze se spojit se serverem.' };
    }
    let data = null;
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (!res.ok) {
      let msg = (data && (data.error || data.detail)) || ('Chyba ' + res.status);
      if (data && !data.error && !data.detail && typeof data === 'object') {
        msg = Object.entries(data).map(([k, v]) => `${k}: ${[].concat(v).join(' ')}`).join('; ') || msg;
      }
      throw Object.assign({ status: res.status, error: msg }, data || {});
    }
    return data;
  }

  const nf = new Intl.NumberFormat('cs-CZ');
  function fmt(v, dec = 0) {
    if (v === null || v === undefined || Number.isNaN(v)) return '–';
    return new Intl.NumberFormat('cs-CZ', { minimumFractionDigits: dec, maximumFractionDigits: dec }).format(v);
  }

  function scoreColor(s) {
    if (s >= 75) return '#15803d';
    if (s >= 60) return '#65a30d';
    if (s >= 45) return '#ca8a04';
    return '#dc2626';
  }

  function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function baseLayers(tilesUrl) {
    const orto = L.tileLayer(tilesUrl, {
      maxZoom: 21, maxNativeZoom: 20,
      attribution: 'Ortofoto &copy; <a href="https://geoportal.cuzk.cz" target="_blank">ČÚZK</a>'
    });
    const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 21, maxNativeZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>'
    });
    return { 'Ortofoto ČR (ČÚZK)': orto, 'OpenStreetMap': osm };
  }

  function cadastreLayer(wmsUrl) {
    return L.tileLayer.wms(wmsUrl, {
      layers: 'KN', format: 'image/png', transparent: true, version: '1.3.0', minZoom: 16, maxZoom: 21,
      attribution: 'Katastrální mapa &copy; ČÚZK'
    });
  }

  return { api, fmt, nf, scoreColor, esc, baseLayers, cadastreLayer };
})();
