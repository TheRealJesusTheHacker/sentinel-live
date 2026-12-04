/* ROUND3-2026-10-31 (item 7): the last-verified stamp ticker.
   The stamp's value originates server-side: base.html renders it
   from the shared monitor-state parser with the monitor's own
   newest timestamp in data-checked-ms. This script only re-
   expresses that same instant as relative time as the minutes
   pass — it never invents a fresher time, and once the underlying
   state passes the status strip's own staleness rule (20 minutes)
   the stamp HIDES rather than standing on a stale claim. */
(function () {
  var el = document.getElementById('verified-stamp');
  if (!el) return;
  var checked = Number(el.getAttribute('data-checked-ms') || 0);
  if (!checked) { el.hidden = true; return; }
  var STALE_MS = 20 * 60 * 1000;

  function tick() {
    var age = Date.now() - checked;
    if (age > STALE_MS) { el.hidden = true; return; }
    var m = Math.max(0, Math.floor(age / 60000));
    el.textContent = 'Independently checked ' +
      (m === 0 ? 'less than a minute ago'
               : m === 1 ? '1 minute ago'
                         : m + ' minutes ago');
  }

  tick();
  setInterval(tick, 30000);
})();
