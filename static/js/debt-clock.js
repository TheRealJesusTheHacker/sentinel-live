/* US Debt Clock ticker — LIVE-INTEL-DEBTCLOCK-2026-11-15.
   The server renders each figure's official base value plus a
   derived per-second rate (data-dc-base / data-dc-rate /
   data-dc-dec). This script only advances the display locally;
   it fetches nothing. With prefers-reduced-motion the values
   stay exactly as the server rendered them. */
(function () {
  "use strict";
  var els = document.querySelectorAll("[data-dc-base][data-dc-rate]");
  if (!els.length) {
    return;
  }
  var reduce = window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) {
    return;
  }
  var tickers = [];
  els.forEach(function (el) {
    var base = parseFloat(el.getAttribute("data-dc-base"));
    var rate = parseFloat(el.getAttribute("data-dc-rate"));
    var dec = parseInt(el.getAttribute("data-dc-dec") || "0", 10);
    if (isFinite(base) && isFinite(rate) && rate !== 0) {
      tickers.push({ el: el, base: base, rate: rate, dec: dec });
    }
  });
  if (!tickers.length) {
    return;
  }
  function fmt(value, dec) {
    return "$" + value.toLocaleString("en-US", {
      minimumFractionDigits: dec,
      maximumFractionDigits: dec
    });
  }
  var t0 = Date.now();
  window.setInterval(function () {
    var elapsed = (Date.now() - t0) / 1000;
    tickers.forEach(function (t) {
      t.el.textContent = fmt(t.base + t.rate * elapsed, t.dec);
    });
  }, 1000);
})();
