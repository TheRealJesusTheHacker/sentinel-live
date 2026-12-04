const map = L.map('map', {worldCopyJump: true}).setView([28, 8], 2);
// SHADOWBROKER-ADOPT-2026-12-01 (item 2): the internet-outage
// overlay group exists before the basemap control so it can be
// registered as a toggleable overlay. It renders the IODA outage
// data the site ALREADY fetches for the Internet Weather board
// (/api/internet-weather, refreshed server-side every ~15 min) —
// this page adds no new upstream polling of its own.
const outageLayer = L.layerGroup();
// Basemap standard shared by all three maps — Esri public ArcGIS services
// (keyless, no watermark). Basemap swap 2026-10-23: CARTO's free endpoints
// began serving "API KEY REQUIRED" watermark tiles, so every CARTO layer
// was replaced. "Streets" (default) is the detailed layer — borders,
// labels, roads; "Satellite" is world imagery with transport + place
// label overlays; "Dark" is the dark gray canvas with its reference
// overlay. Esri tiles are ordered {z}/{y}/{x} and native to zoom 18; the
// maps zoom to 19 and upscale the last level instead of erroring.
(function basemaps(m) {
  const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services';
  const OPTS = {maxZoom: 19, maxNativeZoom: 18};
  const streets = L.tileLayer(ESRI + '/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
    Object.assign({attribution: 'Esri, HERE, Garmin, OpenStreetMap contributors, and the GIS User Community'}, OPTS));
  const satellite = L.layerGroup([
    L.tileLayer(ESRI + '/World_Imagery/MapServer/tile/{z}/{y}/{x}',
      Object.assign({attribution: 'Esri, Maxar, Earthstar Geographics'}, OPTS)),
    L.tileLayer(ESRI + '/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}', OPTS),
    L.tileLayer(ESRI + '/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
      Object.assign({attribution: 'Esri'}, OPTS))
  ]);
  const dark = L.layerGroup([
    L.tileLayer(ESRI + '/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
      Object.assign({attribution: 'Esri, HERE, Garmin, OpenStreetMap contributors, and the GIS User Community'}, OPTS)),
    L.tileLayer(ESRI + '/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}', OPTS)
  ]);
  streets.addTo(m);
  m.on('load', () => m.getContainer().classList.add('tiles-in'));
  L.control.layers({'Streets': streets, 'Satellite': satellite, 'Dark': dark},
    {'Internet outages (IODA)': outageLayer}, {collapsed: true}).addTo(m);
  L.control.scale({imperial: true}).addTo(m);
})(map);

const pulseIcon = L.divIcon({className: 'pulse', iconSize: [14, 14]});
let layers = [];
let cuFirst = true;

/* ROUND3-2026-10-31 (item 2): tasteful motion on the SAME data
   path — load() still reads /api/threat-data on the same 60s
   cadence and renders the same payload. What is new: markers for
   attacker IPs that were not in the previous load get a fresh-
   activity pulse, and a slow focus cycle walks the country
   volumes. ALL of it is behind prefers-reduced-motion: with
   reduced motion no focus timer is ever started, fresh markers
   use the ordinary icon, and the map is exactly as static as it
   was before this item (the stylesheet's global reduced-motion
   block also kills every CSS animation). */
const tmReduced = !!(window.matchMedia &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches);
const freshIcon = L.divIcon({className: 'pulse pulse-fresh', iconSize: [14, 14]});
let seenAttackers = null;
let focusEntries = [];
let focusTimer = null;
let focusIdx = -1;
let focusPrev = null;

function stopFocus() {
  if (focusTimer) { clearInterval(focusTimer); focusTimer = null; }
  if (focusPrev) {
    try { focusPrev.marker.setStyle({weight: 2, fillOpacity: 0.35}); } catch (e) {}
    focusPrev = null;
  }
  focusIdx = -1;
}

function cycleFocus() {
  if (!focusEntries.length) return;
  if (focusPrev) {
    try { focusPrev.marker.setStyle({weight: 2, fillOpacity: 0.35}); } catch (e) {}
  }
  focusIdx = (focusIdx + 1) % focusEntries.length;
  const entry = focusEntries[focusIdx];
  focusPrev = entry;
  try { entry.marker.setStyle({weight: 4, fillOpacity: 0.6}); } catch (e) {}
  const el = document.getElementById('tm-focus');
  if (el) {
    el.hidden = false;
    el.textContent = 'Focus: ' + entry.name + ' — ' + fmt(entry.vol) +
      ' attacks today';
  }
}

// Aggregate the per-IP markers into one volume point per source country:
// centroid of that country's mapped IPs, summed attacks, top attack types.
// The API's countries[] totals (all sources, not just the mapped top-40)
// are merged in by region-name match when available.
function countryPoints(d) {
  const byName = {};
  (d.markers || []).forEach(m => {
    const k = m.country || 'Unknown';
    const g = byName[k] || (byName[k] = {name: k, lat: 0, lon: 0, n: 0, attacks: 0, types: {}});
    g.lat += m.lat; g.lon += m.lon; g.n++; g.attacks += (m.attacks || 0);
    (m.types || []).forEach(t => { g.types[t] = (g.types[t] || 0) + (m.attacks || 0); });
  });
  const totals = {};
  try {
    const dn = new Intl.DisplayNames(['en'], {type: 'region'});
    (d.countries || []).forEach(c => { try { totals[dn.of(c.code).toLowerCase()] = c.count; } catch (e) {} });
  } catch (e) {}
  return Object.values(byName).map(g => ({
    name: g.name, lat: g.lat / g.n, lon: g.lon / g.n, ips: g.n, attacks: g.attacks,
    total: (totals[g.name.toLowerCase()] != null ? totals[g.name.toLowerCase()] : null),
    topTypes: Object.entries(g.types).sort((a, b) => b[1] - a[1]).slice(0, 3).map(x => x[0])
  }));
}
function volColor(v) { return v > 50000 ? '#ff4444' : v > 10000 ? '#ff7b33' : v > 2000 ? '#ffb300' : '#00e676'; }

async function load() {
  try {
    const r = await fetch('/api/threat-data');
    const d = await r.json();
    document.getElementById('upd').textContent =
      'Last updated ' + fmtCT(d.updated) +
      (d.status === 'ok' ? '' : ' — ' + (d.error || d.status) + ' — retrying automatically.');
    document.getElementById('counters').innerHTML =
      '<div class="counter"><b data-cu="' + (d.attacks_today || 0) + '">0</b><span>attacks logged today</span></div>' +
      '<div class="counter"><b data-cu="' + (d.sources_today || 0) + '">0</b><span>attacking sources today</span></div>' +
      '<div class="counter"><b data-cu="' + d.markers.length + '">0</b><span>top attackers mapped</span></div>' +
      '<div class="counter"><b data-cu="' + d.arcs.length + '">0</b><span>attack paths</span></div>';
    // Design pass: on first load the counters count up to their live
    // values (SSG.countUp sets them instantly under reduced motion);
    // on the 60s refreshes they update in place — a live instrument,
    // not a looping animation.
    document.querySelectorAll('#counters [data-cu]').forEach(function (el) {
      var v = Number(el.getAttribute('data-cu'));
      if (window.SSG && cuFirst) SSG.countUp(el, v, fmt); else el.textContent = fmt(v);
    });
    cuFirst = false;
    // ROUND3 item 2: which attacker IPs are new since the last
    // load (motion only — never computed under reduced motion).
    const freshIps = new Set();
    if (!tmReduced && seenAttackers) {
      (d.markers || []).forEach(m => {
        if (!seenAttackers.has(m.ip)) freshIps.add(m.ip);
      });
    }
    seenAttackers = new Set((d.markers || []).map(m => m.ip));
    stopFocus();
    focusEntries = [];
    layers.forEach(l => map.removeLayer(l)); layers = [];
    countryPoints(d).forEach(g => {
      const vol = g.total != null ? g.total : g.attacks;
      const circ = L.circleMarker([g.lat, g.lon], {
          radius: Math.max(8, Math.min(26, 4 + Math.log10(vol + 1) * 4.2)),
          color: volColor(vol), weight: 2, fillColor: volColor(vol), fillOpacity: 0.35})
        .bindPopup('<b>' + esc(g.name) + '</b><br>' +
          fmt(vol) + ' attacks logged today' + (g.total != null ? ' (all sources)' : ' (mapped sources)') + '<br>' +
          '<span class="popmeta">from ' + g.ips + ' mapped attacking IP' + (g.ips === 1 ? '' : 's') + '</span>' +
          (g.topTypes.length ? '<br>Top types: ' + esc(g.topTypes.join(', ')) : '') +
          (d.families && d.families.length ? '<br><span class="popmeta">Top malware families today (global): ' +
            esc(d.families.slice(0, 3).map(f => f.name).join(', ')) + '</span>' : ''));
      circ.addTo(map); layers.push(circ);
      focusEntries.push({marker: circ, name: g.name, vol: vol});
    });
    (d.markers || []).forEach(m => {
      const mk = L.marker([m.lat, m.lon],
        {icon: freshIps.has(m.ip) ? freshIcon : pulseIcon})
        .bindPopup('<b>' + esc(m.ip) + '</b> (' + fmt(m.attacks) + ' attacks)<br>' +
                   esc(m.country) + (m.asname ? ' &middot; ' + esc(m.asname) : '') +
                   (m.types && m.types.length ? '<br><span class="dim">' + esc(m.types.join(', ')) + '</span>' : ''));
      mk.addTo(map); layers.push(mk);
    });
    (d.arcs || []).forEach(a => {
      const line = L.polyline([a.from, a.to], {color: '#ff4444', weight: 1.5, opacity: 0.75, dashArray: '6 8', className: 'arc'})
        .bindPopup('<b>' + esc(a.from_cc) + ' &rarr; sensor network</b><br>' + esc(a.label));
      line.addTo(map); layers.push(line);
    });
    document.getElementById('ctrs').innerHTML = (d.countries || []).map(c =>
      '<li><span>' + esc(c.code) + '</span><div class="bar"><i data-w="' +
      Math.min(100, Math.log10(c.count + 1) * 28) + '"></i></div><b>' + fmt(c.count) + '</b></li>').join('') || '<li class="dim">No data yet</li>';
    document.getElementById('types').innerHTML = (d.attack_types || []).map(t =>
      '<li><span>' + esc(t.name) + '</span><div class="bar"><i data-w="' +
      Math.min(100, Math.log10(t.count + 1) * 28) + '"></i></div><b>' + fmt(t.count) + '</b></li>').join('') || '<li class="dim">No data yet</li>';
    if (d.families && d.families.length) {
      document.getElementById('famsec').hidden = false;
      document.getElementById('fams').innerHTML = d.families.map(f =>
        '<li><span>' + esc(f.name) + '</span><div class="bar"><i data-w="' +
        Math.min(100, f.count * 4) + '"></i></div><b>' + f.count + '</b></li>').join('');
    }
    setBars(document.getElementById('ctrs')); setBars(document.getElementById('types')); setBars(document.getElementById('fams'));
    document.getElementById('ticker').innerHTML = (d.feed || []).map(f =>
      '<div class="tick"><code>' + esc(f.ip) + '</code><span>' + fmt(f.attacks) + ' attacks</span><em>' +
      esc(f.country) + (f.asname ? ' · ' + esc(f.asname) : '') + (f.types ? ' · ' + esc(f.types) : '') + '</em></div>').join('')
      || '<p class="dim">No attackers in the current window.</p>';
    // ROUND3 item 2: start the slow focus cycle over the country
    // volumes just rendered — motion-permitting visitors only.
    if (!tmReduced && focusEntries.length > 1) {
      cycleFocus();
      focusTimer = setInterval(cycleFocus, 6000);
    }
  } catch (e) {
    document.getElementById('upd').textContent = 'Could not reach the server — retrying.';
  }
}

/* SHADOWBROKER-ADOPT-2026-12-01 (item 2): render the IODA outage
   overlay from the existing /api/internet-weather payload — the
   same country rows (centroid, IODA overall score, 0-100 intensity,
   24h event count, signal set) the Internet Weather board draws.
   Countries with no centroid in the payload (lat/lon null) or no
   reported outage intensity are skipped: the layer shows outages,
   not a world map of healthy countries. Failures here never touch
   the threat render — the layer just keeps its last frame, and
   the caption carries the data's real timestamp either way. */
const WX_SIGNALS = {bgp: 'BGP routing', ping: 'active probing', gtr: 'Google traffic'};
function wxColorTm(v) { return v > 66 ? '#ff4444' : v >= 34 ? '#ff7b33' : v >= 1 ? '#ffb300' : '#00e676'; }
async function loadOutages() {
  try {
    const r = await fetch('/api/internet-weather');
    const d = await r.json();
    outageLayer.clearLayers();
    (d.countries || []).forEach(c => {
      if (c.lat == null || c.lon == null || !(c.intensity >= 1)) return;
      const col = wxColorTm(c.intensity);
      const sig = (c.signals || []).map(s => WX_SIGNALS[s] || s).join(' · ');
      const circ = L.circleMarker([c.lat, c.lon], {
          radius: Math.max(8, Math.min(24, 7 + c.intensity * 0.17)),
          color: col, weight: 2, fillColor: col, fillOpacity: 0.3, dashArray: '3 4'})
        .bindPopup('<b>' + esc(c.name) + '</b><br>' +
          fmt(c.events) + ' outage event' + (c.events === 1 ? '' : 's') +
          ' in the last 24 hours<br>' +
          '<span class="popmeta">IODA overall score ' + esc(c.score) +
          (sig ? ' · signals: ' + esc(sig) : '') + '</span><br>' +
          '<span class="popmeta">Source: IODA &mdash; Internet Outage Detection ' +
          'and Analysis, Georgia Tech</span>');
      circ.addTo(outageLayer);
    });
    const el = document.getElementById('ioda-updated');
    if (el) {
      el.textContent = 'Outage data as of ' + fmtCT(d.updated) +
        ' · trailing 24 hours · refreshed about every 15 minutes' +
        (d.status === 'ok' ? '.' : ' · IODA is reporting problems right now, so the picture may be incomplete.');
    }
  } catch (e) { /* keep the last frame; the threat load reports its own state */ }
}

function setBars(el) { el.querySelectorAll('i[data-w]').forEach(function (i) { i.style.width = i.dataset.w + '%'; }); }
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function fmt(n) { return Number(n || 0).toLocaleString('en-US'); }
load();
loadOutages();
setInterval(load, 60000);
setInterval(loadOutages, 60000);

/* POLISH-LANE-A-2026-10-27: house timestamp format — America/Chicago,
   long date + 12-hour clock + CT, matching the server ct_time filter. */
function fmtCT(iso) {
  if (!iso) return 'never';
  var t = Date.parse(iso);
  if (isNaN(t)) return String(iso);
  try {
    return new Intl.DateTimeFormat('en-US', {timeZone: 'America/Chicago', month: 'long', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true}).format(new Date(t)) + ' CT';
  } catch (e) { return String(iso); }
}
