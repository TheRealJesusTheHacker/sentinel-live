/* ROUND3-2026-10-31 (item 1): the live pulse band refresher.
   The band is server-rendered in base.html from the same builder
   this polls — GET /api/pulse returns ONLY the sanitized segment
   fields (DEFCON level + constant name, newest published headline,
   newest KC scam alert, whitelisted overall status). Polls every
   120s and rebuilds the segments with textContent/createElement
   only (no innerHTML, so a title can never become markup). A
   segment missing from the payload loses its place in the band;
   an empty payload or a failed fetch hides the band entirely —
   the band never shows a stale or invented value. */
(function () {
  var band = document.getElementById('pulse-band');

  function ensureBand() {
    if (band) return band;
    var header = document.querySelector('header.topbar');
    if (!header || !header.parentNode) return null;
    band = document.createElement('div');
    band.className = 'pulse-band';
    band.id = 'pulse-band';
    band.setAttribute('role', 'region');
    band.setAttribute('aria-label', 'Live pulse');
    header.parentNode.insertBefore(band, header.nextSibling);
    return band;
  }

  function safeUrl(u) {
    return (typeof u === 'string' && u.charAt(0) === '/') ? u : null;
  }

  function seg(name) {
    var s = document.createElement('span');
    s.className = 'pulse-seg';
    s.setAttribute('data-pulse-seg', name);
    return s;
  }

  function link(url, text) {
    var a = document.createElement('a');
    a.href = url;
    a.textContent = text;
    return a;
  }

  function render(d) {
    if (!d || (!d.defcon && !d.headline && !d.kc_alert && !d.status)) {
      if (band) band.hidden = true;
      return;
    }
    if (!ensureBand()) return;
    band.hidden = false;
    band.textContent = '';
    if (d.defcon && safeUrl(d.defcon.url)) {
      var s1 = seg('defcon');
      s1.appendChild(document.createTextNode('Cyber DEFCON '));
      var strong = document.createElement('strong');
      strong.className = 'tl-lvl tl-lvl-' + (6 - Number(d.defcon.level || 0));
      strong.textContent = String(d.defcon.level) + ' — ' + String(d.defcon.name || '');
      var a1 = link(d.defcon.url, '');
      a1.textContent = '';
      a1.appendChild(strong);
      s1.appendChild(a1);
      band.appendChild(s1);
    }
    if (d.headline && safeUrl(d.headline.url)) {
      var s2 = seg('headline');
      s2.appendChild(document.createTextNode('Latest: '));
      s2.appendChild(link(d.headline.url, String(d.headline.title || '')));
      band.appendChild(s2);
    }
    if (d.kc_alert && safeUrl(d.kc_alert.url)) {
      var s3 = seg('kc_alert');
      s3.appendChild(document.createTextNode('Kansas City scam alert: '));
      s3.appendChild(link(d.kc_alert.url, String(d.kc_alert.title || '')));
      band.appendChild(s3);
    }
    if (d.status && safeUrl(d.status.url)) {
      var s4 = seg('status');
      var dot = document.createElement('span');
      dot.className = 'status-dot status-' + String(d.status.state || '').toLowerCase();
      dot.setAttribute('aria-hidden', 'true');
      s4.appendChild(dot);
      s4.appendChild(link(d.status.url, 'Systems: ' + String(d.status.state || '')));
      band.appendChild(s4);
    }
    if (!band.children.length) band.hidden = true;
  }

  function poll() {
    fetch('/api/pulse')
      .then(function (r) { return r.json(); })
      .then(render)
      .catch(function () { if (band) band.hidden = true; });
  }

  setInterval(poll, 120000);
})();
