/* NIGHT WATCH life layer. Enhancement only — no-JS pages are
   complete. CSS owns all animation; this script only polls:
   /__sentinel_alive every 30 s (4 s timeout, 120 s back-off),
   /__sentinel_status.json rendered only when < 15 min fresh. */
(function () {
  'use strict';
  var B = document.body;
  var mode = B.getAttribute('data-nw');
  function GA(n) { return B.getAttribute('data-' + n) || ''; }
  function fetchT(url, ms) {
    var c = new AbortController();
    setTimeout(function () { c.abort(); }, ms);
    return fetch(url, { signal: c.signal }); }
  function nowCT() {
    return new Intl.DateTimeFormat(B.lang === 'es' ? 'es-US' : 'en-US', { timeZone: 'America/Chicago', hour: 'numeric', minute: '2-digit' }).format(new Date()); }
  if (mode === 'maint') {
    var line=document.getElementById('nw-recheck'),txt=document.getElementById('nw-recheck-text'),label=document.querySelector('.statusline span:last-child'),ring=document.getElementById('nw-ring'),tick=document.getElementById('nw-tick');
    var delay = 30000, fails = 0;
    function armRing() {
      if (!ring) return;
      ring.style.transition = 'none';
      ring.style.setProperty('--nw-ring', '0');
      void ring.getBoundingClientRect();
      ring.style.transition = 'stroke-dashoffset ' + (delay / 1000) +
        's linear';
      ring.style.setProperty('--nw-ring', '57');
    }
    function setText(msg) { if (txt) txt.textContent = msg; }
    function poll() {
      fetchT('/__sentinel_alive', 4000).then(function (r) {
        if (!r.ok) throw new Error('bad');
        return r.json();
      }).then(function (d) {
        fails = 0; delay = 30000;
        if (d && d.maintenance === false) {
          if (label) label.textContent = GA('back');
          if (ring) ring.style.display = 'none';
          if (tick) tick.classList.add('on');
          setTimeout(function () { location.reload(); }, 1150);
          return;
        }
        setText(GA('checked') + ' ' + nowCT() + ' CT.');
        armRing();
        setTimeout(poll, delay);
      }).catch(function () {
        fails += 1;
        if (fails >= 2) {
          delay = 120000;
          setText(GA('checking'));
        } else {
          setText(GA('checked') + ' ' + nowCT() + ' CT.');
        }
        armRing();
        setTimeout(poll, delay);
      });
    }
    fetchT('/__sentinel_status.json', 4000).then(function (r) {
      return r.ok ? r.json() : null;
    }).then(function (d) {
      if (!d || !d.available || !d.targets || !d.targets.length) return;
      var age = Date.now() - Date.parse(d.generated_at || '');
      if (!(age >= 0 && age < 15 * 60 * 1000)) return;
      var box = document.getElementById('nw-sysstrip'), list = document.getElementById('nw-syslist');
      if (!box || !list) return;
      d.targets.forEach(function (t) {
        var li = document.createElement('li');
        var a = document.createElement('span'); a.textContent = t.label;
        var b = document.createElement('span');
        b.className = 'st' + (t.state === 'up' ? '' : ' down');
        b.textContent = t.state === 'up'
          ? GA('up') : GA('down');
        li.appendChild(a); li.appendChild(b); list.appendChild(li);
      });
      box.hidden = false;
    }).catch(function () { /* strip stays hidden; page is whole */ });
    if (line) line.hidden = false;
    armRing();
    setTimeout(poll, delay);
  }
  if (mode === 'fault') {
    var card = document.querySelector('.route[data-retry]');
    if (card) {
      card.addEventListener('click', function (ev) {
        ev.preventDefault();
        var url = card.getAttribute('href');
        fetchT(url, 4000).then(function (r) {
          if (r.status === 500) throw new Error('still');
          location.href = url;
        }).catch(function () {
          var t=document.getElementById('nw-fault-note');
          if (t) t.textContent = GA('still') + ' ' + nowCT() + ' CT.';
          card.classList.remove('shake');
          void card.offsetWidth;
          card.classList.add('shake');
        });
      });
    }
  }
})();
