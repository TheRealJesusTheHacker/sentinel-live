// SHADOWBROKER-ADOPT-2026-12-01 (item 1): the GPS-interference
// overlay for the Flight Tracker. The server bakes a 1-degree grid
// from the NAC-P accuracy reports inside the ADS-B data it already
// fetches for the live traffic layer (see feeds.py); this module
// only renders that baked grid from /api/gps-interference and
// refreshes it once a minute. The layer is OFF until a visitor
// turns it on in the layer control — an indicator derived from
// voluntary ADS-B reports, never a measurement of jamming, and it
// can only show areas this tracker has actually observed traffic
// over in the last hour.
(function gpsLayer() {
  if (!window.__fmapLayers || typeof fmap === 'undefined') return;
  const group = L.layerGroup();
  const noteEl = document.getElementById('gps-note');
  window.__fmapLayers.addOverlay(group, 'GPS interference (ADS-B)');
  const COLORS = {possible: '#ffb300', likely: '#ff4444'};

  function fmtInt(n) { return Math.round(n).toLocaleString('en-US'); }

  async function loadGps() {
    let d = null;
    try {
      const r = await fetch('/api/gps-interference', {headers: {'Accept': 'application/json'}});
      if (r.ok) d = await r.json();
    } catch (err) { /* keep the last frame; the caption says when it is from */ }
    if (!d || !Array.isArray(d.cells)) return;
    group.clearLayers();
    d.cells.forEach(c => {
      const col = COLORS[c.level] || COLORS.possible;
      const rect = L.rectangle([[c.lat, c.lon], [c.lat + 1, c.lon + 1]], {
        color: col, weight: 1, opacity: 0.7, fillColor: col, fillOpacity: 0.25});
      rect.bindPopup('<b>GPS interference &mdash; ' + esc(c.level) + '</b><br>' +
        esc(c.share_pct) + '% of aircraft sampled here reported degraded GPS ' +
        'position accuracy (NAC-P &le; ' + esc(d.method ? d.method.degraded_nacp_max : 7) + ') ' +
        'in the last ' + esc(d.window_minutes || 60) + ' minutes<br>' +
        '<span class="popmeta">' + fmtInt(c.samples) + ' aircraft reports &middot; ' +
        'derived from adsb.lol ADS-B data &mdash; an indicator, not a measurement</span>');
      rect.addTo(group);
    });
    if (noteEl) {
      noteEl.textContent = d.cells.length
        ? 'GPS interference layer: ' + d.cells.length + ' flagged area' +
          (d.cells.length === 1 ? '' : 's') + ' from ' + fmtInt(d.aircraft_sampled) +
          ' aircraft reports across ' + fmtInt(d.cells_observed) + ' observed areas' +
          (d.generated_at ? ' · updated ' + fmtCT(d.generated_at) : '') +
          '. Areas appear only where this tracker has observed traffic in the last hour.'
        : 'GPS interference layer: no area currently meets the reporting threshold ' +
          '(' + fmtInt(d.aircraft_sampled) + ' aircraft reports sampled in the last hour). ' +
          'Areas appear only where this tracker has observed traffic.';
    }
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])); }
  function fmtCT(iso) {
    const t = Date.parse(iso);
    if (isNaN(t)) return String(iso);
    try {
      return new Intl.DateTimeFormat('en-US', {timeZone: 'America/Chicago', month: 'long', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true}).format(new Date(t)) + ' CT';
    } catch (e) { return String(iso); }
  }
  loadGps();
  setInterval(loadGps, 60000);
})();
