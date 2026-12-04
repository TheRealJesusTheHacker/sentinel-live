/* Monthly Security Clinic countdown — ROUND 3 item 10 (2026-10-31).
   External file only (strict CSP). The target is server-rendered
   into the #clinic-countdown element's data-target attribute by
   clinic.html, and this script renders only when that element
   exists — the element itself is only rendered when a clinic date
   is set in clinic_config.json, so with no date set this file is
   not even loaded.
   Reduced-motion safe: with prefers-reduced-motion the countdown
   updates once a minute and never flashes or animates; otherwise
   it updates once a second. The numbers are text only. */
(function () {
  "use strict";
  var el = document.getElementById("clinic-countdown");
  if (!el) { return; }
  var target = Date.parse(el.getAttribute("data-target") || "");
  if (!isFinite(target)) { return; }
  var reduced = false;
  try {
    reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch (e) { reduced = false; }

  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function render() {
    var ms = target - Date.now();
    if (ms <= 0) {
      el.textContent = "The clinic day is here — see the details above.";
      return false;
    }
    var s = Math.floor(ms / 1000);
    var d = Math.floor(s / 86400); s -= d * 86400;
    var h = Math.floor(s / 3600); s -= h * 3600;
    var m = Math.floor(s / 60); s -= m * 60;
    el.textContent = d + (d === 1 ? " day, " : " days, ")
      + pad(h) + ":" + pad(m) + ":" + pad(s) + " until the clinic";
    return true;
  }
  if (!render()) { return; }
  var timer = window.setInterval(function () {
    if (!render()) { window.clearInterval(timer); }
  }, reduced ? 60000 : 1000);
})();
