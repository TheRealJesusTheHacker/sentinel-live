/* STUDY-2026-11-09 (L2 fix), ES twin: fills the attacks-today
   datum on the Spanish home from the SAME already-public
   same-origin source the ops hero uses (/api/threat-data,
   SANS/DShield sensor network). On any failure the placeholder
   dash stays — the page never shows an invented number.
   HERO UPDATE (OC-1) 2026-11-09: the fill now counts up in the
   estate's M-03 dialect (900 ms cubic-out, the same motion
   home.js uses for the EN hero figure); under reduced-motion
   the final value lands instantly. */
(function () {
  var el = document.getElementById('pv-hero-attacks');
  if (!el) return;
  function fill(target) {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      el.textContent = target.toLocaleString('es-US');
      return;
    }
    var t0 = null;
    function step(ts) {
      if (!t0) t0 = ts;
      var p = Math.min(1, (ts - t0) / 900), e = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(target * e).toLocaleString('es-US');
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }
  fetch('/api/threat-data').then(function (r) { return r.json(); })
    .then(function (d) {
      if (d && typeof d.attacks_today === 'number') {
        fill(d.attacks_today);
      }
    }).catch(function () { /* keep the dash */ });
})();

/* FEATURE-WAVE-2026-11-09 (Item 3): the KC Cyber Weather strip
   on the Spanish home. Filled from /api/pulse — the same
   public feed the KC Cyber Weather widget serves (cyber
   DEFCON + newest KC scam alert, sanitized server-side). The
   alert titles are the news desk's own (published in English)
   and are shown as published. On any failure the honest
   fallback line stays; no level is ever invented here. */
(function () {
  var line = document.getElementById('kcw-line');
  if (!line) return;
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); }
  fetch('/api/pulse').then(function (r) { return r.json(); })
    .then(function (d) {
      var parts = [];
      if (d && d.defcon && d.defcon.level) {
        parts.push('DEFCON cibernético <strong>' + d.defcon.level +
          ' &mdash; ' + esc(d.defcon.name) + '</strong>');
      }
      if (d && d.kc_alert && d.kc_alert.title) {
        parts.push('Última alerta KC: ' + esc(d.kc_alert.title));
      }
      if (parts.length) { line.innerHTML = parts.join(' &middot; '); }
    }).catch(function () { /* keep the fallback line */ });
})();
