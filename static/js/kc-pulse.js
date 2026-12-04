/* KC Threat Pulse (MORE-CONTENT-2026-11-09, item B6): the map and
   the self-refresh. The map is the estate's existing approach —
   vendored Leaflet + the same Esri basemap set as threat-map.js,
   home view Kansas City (the same center /api/live-flights calls
   home). The ring's colour follows the server-rendered Cyber
   DEFCON in the map element's data attribute; no data is fetched
   to draw it.
   The refresh polls ONLY the two public, sanitized read APIs the
   estate already serves — /api/pulse (the pulse band's own
   endpoint) and /api/cyber-defcon — on the threat map's 60s
   cadence, and updates the headline line and the Cyber DEFCON
   readout in place. A failed poll changes nothing on the page:
   the server-rendered timestamps keep telling the truth about
   how fresh the levels are, and the DEFCON staleness wording in
   the chrome does the same. No storage, no cookies. */
(function () {
  var KC = [39.0997, -94.5786];
  var el = document.getElementById('kcmap');
  if (el && window.L) {
    var map = L.map('kcmap', { worldCopyJump: true }).setView(KC, 10);
    (function basemaps(m) {
      var ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services';
      var OPTS = { maxZoom: 19, maxNativeZoom: 18 };
      var streets = L.tileLayer(ESRI + '/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
        Object.assign({ attribution: 'Esri, HERE, Garmin, OpenStreetMap contributors, and the GIS User Community' }, OPTS));
      var satellite = L.layerGroup([
        L.tileLayer(ESRI + '/World_Imagery/MapServer/tile/{z}/{y}/{x}',
          Object.assign({ attribution: 'Esri, Maxar, Earthstar Geographics' }, OPTS)),
        L.tileLayer(ESRI + '/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}', OPTS),
        L.tileLayer(ESRI + '/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
          Object.assign({ attribution: 'Esri' }, OPTS))
      ]);
      var dark = L.layerGroup([
        L.tileLayer(ESRI + '/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
          Object.assign({ attribution: 'Esri, HERE, Garmin, OpenStreetMap contributors, and the GIS User Community' }, OPTS)),
        L.tileLayer(ESRI + '/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}', OPTS)
      ]);
      dark.addTo(m);
      L.control.layers({ 'Streets': streets, 'Satellite': satellite, 'Dark': dark }, null, { collapsed: true }).addTo(m);
      L.control.scale({ imperial: true }).addTo(m);
    })(map);
    var lvl = parseInt(el.getAttribute('data-defcon') || '0', 10);
    var color = lvl === 1 ? '#ff4444' : lvl === 2 ? '#ff7b33' :
      lvl === 3 ? '#ffb300' : '#00e676';
    L.circle(KC, { radius: 16000, color: color, weight: 2,
      fillColor: color, fillOpacity: 0.12 }).addTo(map);
    L.marker(KC).addTo(map)
      .bindPopup('Kansas City, Missouri — Sentinel Safeguard');
  }

  var es = (document.documentElement.lang || 'en').toLowerCase().indexOf('es') === 0;
  var STR = es
    ? { updated: 'Actualizado hace un momento desde los datos públicos en vivo.' }
    : { updated: 'Refreshed just now from the live public data.' };

  function refresh() {
    fetch('/api/pulse').then(function (r) { return r.json(); }).then(function (d) {
      var note = document.getElementById('pulse-ticker-note');
      if (note && d && d.headline && d.headline.title) {
        note.textContent = (es ? 'Titular publicado más reciente: ' : 'Newest published headline: ') + d.headline.title;
      }
      var upd = document.getElementById('pulse-updated');
      if (upd) upd.textContent = STR.updated;
    }).catch(function () { /* keep the server-rendered truth */ });
    fetch('/api/cyber-defcon').then(function (r) { return r.json(); }).then(function (d) {
      var out = document.getElementById('pulse-cyber');
      if (out && d && d.defcon) {
        out.textContent = d.defcon + ' — ' + (d.name || '');
        out.className = 'tl-lvl tl-lvl-' + (6 - d.defcon);
      }
    }).catch(function () { /* keep the server-rendered truth */ });
  }
  setInterval(refresh, 60000);
})();
