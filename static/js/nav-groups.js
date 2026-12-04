/* NAV-HUNT-2026-11-07 B-06: the grouped dropdown chrome is native
   <details>/<summary> with no JS by design, which let several
   groups stay open at once — their panels overlapped neighbouring
   summaries and each other, and a covered summary could not be
   reached to close its own group. This small enhancement keeps at
   most one group open per nav: opening one closes its siblings,
   clicking anywhere outside a nav group closes all of them, and
   Escape closes all and returns focus to the summary that was
   last used. Progressive enhancement only — with JS off the menus
   still open and navigate exactly as before. */
(function () {
  var lastSummary = null;

  function closeAll(except) {
    document.querySelectorAll("details.nav-group[open]").forEach(function (d) {
      if (d !== except) { d.open = false; }
    });
  }

  document.querySelectorAll("details.nav-group > summary").forEach(function (s) {
    s.addEventListener("click", function () {
      lastSummary = s;
      /* The click has not toggled this group yet (the toggle lands
         after the handler), so closing the others here is safe:
         whatever state this group ends in, it ends up the only
         one open. */
      closeAll(s.parentElement);
    });
  });

  document.addEventListener("click", function (e) {
    if (!e.target.closest("details.nav-group")) { closeAll(null); }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      closeAll(null);
      if (lastSummary) { lastSummary.focus(); }
    }
  });
})();
