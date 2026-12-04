/* ROUND3-2026-10-31 (item 3): the rotating hero intel.
   Every card is server-rendered (index.html) from the real
   stores; this script only rotates which one is visible, on a
   calm ~8s cadence. Reduced motion (or a single card) means NO
   timer is ever started and the first card stays put — the same
   static result a no-JS visitor gets. */
(function () {
  var cards = Array.prototype.slice.call(
    document.querySelectorAll('[data-hi-card]'));
  if (cards.length < 2) return;
  if (window.SSG && SSG.reduced) return;
  if (window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var i = 0;
  setInterval(function () {
    cards[i].hidden = true;
    cards[i].classList.remove('hi-active');
    i = (i + 1) % cards.length;
    cards[i].hidden = false;
    cards[i].classList.add('hi-active');
  }, 8000);
})();
