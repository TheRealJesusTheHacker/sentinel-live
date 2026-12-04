/* GEOCAMS-2026-11-06 — Geopolitical Cameras interactions.
   Click-to-load ONLY: no player iframe exists until a visitor
   opens a camera (page weight + data discipline). Patterns per
   DESIGN-LANGUAGE.md: M-01 press-sink (CSS), M-05 ease-out expand
   (CSS), M-09 capped stagger (motion.css, server-rendered grid),
   M-14 sliding filter indicator + tab continuity (the viewer and
   page chrome never move; only the grid below the pills changes).
   Ten-state handling: skeleton while a player loads (8s slow-
   network note), per-card + viewer offline states on load error
   or 15s silence, designed empty state per filter. A dead feed
   degrades to plain language + a source link — never a broken box.
   The page is language-neutral: it reads the copy language from
   the document element (base.html = en, base_es.html = es). */
(function () {
  "use strict";
  var LANG = (document.documentElement.lang || "en").slice(0, 2) === "es" ? "es" : "en";
  var T = {
    en: { loading: "Loading the live feed…", slow: "Still loading — this feed is slow to answer.",
          nowWatching: "Now watching" },
    es: { loading: "Cargando la transmisión en vivo…", slow: "Sigue cargando — esta transmisión tarda en responder.",
          nowWatching: "Viendo ahora" }
  }[LANG];

  var cards = Array.prototype.slice.call(document.querySelectorAll(".gc-card"));
  var byId = {};
  cards.forEach(function (c) { byId[c.getAttribute("data-cam-id")] = c; });

  /* ---------- live local clocks (each camera's own timezone) --- */
  var clockEls = [];
  cards.forEach(function (card) {
    var tz = card.getAttribute("data-tz");
    var id = card.getAttribute("data-cam-id");
    var el = card.querySelector("[data-clock]");
    if (el && tz) clockEls.push({ el: el, tz: tz, id: id, full: false });
  });
  var viewerClock = document.getElementById("gc-v-clock");
  var viewerTz = null;
  function fmt(tz, full) {
    try {
      return new Intl.DateTimeFormat(LANG === "es" ? "es" : "en-GB", {
        timeZone: tz, hour: "2-digit", minute: "2-digit",
        second: full ? "2-digit" : undefined, hour12: false
      }).format(new Date());
    } catch (e) { return "--:--"; }
  }
  function tickClocks() {
    clockEls.forEach(function (c) { c.el.textContent = fmt(c.tz, false); });
    if (viewerClock && viewerTz) viewerClock.textContent = fmt(viewerTz, true);
  }
  tickClocks();
  setInterval(tickClocks, 1000);

  /* ---------- featured viewer --------------------------------- */
  var stage = document.getElementById("gc-stage");
  var stageEmpty = document.getElementById("gc-stage-empty");
  var meta = document.getElementById("gc-viewer-meta");
  var offline = document.getElementById("gc-offline");
  var vName = document.getElementById("gc-v-name");
  var vLoc = document.getElementById("gc-v-loc");
  var vProvider = document.getElementById("gc-v-provider");
  var vWatch = document.getElementById("gc-v-watch");
  var closeBtn = document.getElementById("gc-close");
  var current = null;         // cam id in the viewer
  var frame = null, opening = null, loadTimer = null, slowTimer = null;

  function clearTimers() {
    if (loadTimer) { clearTimeout(loadTimer); loadTimer = null; }
    if (slowTimer) { clearTimeout(slowTimer); slowTimer = null; }
  }
  function teardownPlayer() {
    clearTimers();
    if (frame) { frame.remove(); frame = null; }
    if (opening) { opening.remove(); opening = null; }
  }
  function markCardOffline(card, on) {
    if (!card) return;
    var note = card.querySelector(".gc-card-offline");
    if (note) note.hidden = !on;
    card.classList.toggle("is-offline", !!on);
  }
  function feedFailed(camId) {
    teardownPlayer();
    offline.hidden = false;
    markCardOffline(byId[camId], true);
  }
  function openCamera(camId, skipScroll) {
    var card = byId[camId];
    if (!card || !stage) return;
    if (current === camId && frame) return;
    teardownPlayer();
    offline.hidden = true;
    markCardOffline(card, false);
    current = camId;
    cards.forEach(function (c) { c.classList.toggle("is-now", c === card); });

    if (stageEmpty) stageEmpty.hidden = true;
    opening = document.createElement("div");
    opening.className = "gc-opening";
    opening.setAttribute("role", "status");
    opening.textContent = T.loading;
    stage.appendChild(opening);

    frame = document.createElement("iframe");
    frame.src = card.getAttribute("data-embed");
    frame.title = card.getAttribute("data-name") + " — " + card.getAttribute("data-loc");
    frame.setAttribute("allow", "autoplay; encrypted-media; picture-in-picture; fullscreen");
    frame.setAttribute("allowfullscreen", "");
    frame.setAttribute("referrerpolicy", "origin");
    frame.addEventListener("load", function () {
      clearTimers();
      if (opening) { opening.remove(); opening = null; }
    });
    frame.addEventListener("error", function () { feedFailed(camId); });
    stage.appendChild(frame);

    slowTimer = setTimeout(function () {
      if (opening) opening.textContent = T.slow;
    }, 8000);
    loadTimer = setTimeout(function () {
      /* 15s of silence with the skeleton still up = the player
         never answered (healthy players fire load well before
         this). If load fired, `opening` is already gone. */
      if (opening) feedFailed(camId);
    }, 15000);

    vName.textContent = card.getAttribute("data-name");
    vLoc.textContent = card.getAttribute("data-loc");
    vProvider.textContent = card.getAttribute("data-provider");
    vWatch.href = card.getAttribute("data-watch");
    viewerTz = card.getAttribute("data-tz");
    if (viewerClock) viewerClock.textContent = fmt(viewerTz, true);
    meta.hidden = false;
    if (!skipScroll) {
      var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      document.getElementById("gc-viewer").scrollIntoView(
        { behavior: reduce ? "auto" : "smooth", block: "start" });
    }
  }
  function closeViewer() {
    teardownPlayer();
    current = null;
    viewerTz = null;
    offline.hidden = true;
    meta.hidden = true;
    if (stageEmpty) stageEmpty.hidden = false;
    cards.forEach(function (c) { c.classList.remove("is-now"); });
  }
  cards.forEach(function (card) {
    var btn = card.querySelector("[data-open]");
    if (btn) btn.addEventListener("click", function () {
      openCamera(card.getAttribute("data-cam-id"), false);
    });
  });
  if (closeBtn) closeBtn.addEventListener("click", closeViewer);

  /* ---------- category filter (M-14 + glide) ------------------- */
  var pills = Array.prototype.slice.call(document.querySelectorAll(".gc-pill"));
  var ind = document.getElementById("gc-pill-ind");
  var emptyMsg = document.getElementById("gc-empty");
  var countEl = document.getElementById("gc-count");
  var total = cards.length;

  function moveInd(pill) {
    if (!ind || !pill) return;
    ind.style.width = pill.offsetWidth + "px";
    ind.style.height = pill.offsetHeight + "px";
    ind.style.transform = "translate(" + pill.offsetLeft + "px," + pill.offsetTop + "px)";
    ind.classList.add("on");
  }
  function activePill() {
    for (var i = 0; i < pills.length; i++)
      if (pills[i].classList.contains("is-active")) return pills[i];
    return pills[0];
  }
  function applyFilter(key) {
    var visible = 0;
    cards.forEach(function (card) {
      var show = key === "all" || card.getAttribute("data-cat") === key;
      if (show) {
        visible++;
        card.hidden = false;
        /* Force a reflow so the glide-in transition runs. */
        void card.offsetWidth;
        card.classList.remove("gc-hide");
      } else if (!card.hidden) {
        card.classList.add("gc-hide");
        var c = card;
        setTimeout(function () { if (c.classList.contains("gc-hide")) c.hidden = true; }, 360);
      }
    });
    if (emptyMsg) emptyMsg.hidden = visible !== 0;
    if (countEl) {
      countEl.setAttribute("data-visible", String(visible));
      countEl.setAttribute("data-total", String(total));
    }
  }
  pills.forEach(function (pill) {
    pill.addEventListener("click", function () {
      pills.forEach(function (p) {
        p.classList.toggle("is-active", p === pill);
        p.setAttribute("aria-pressed", p === pill ? "true" : "false");
      });
      moveInd(pill);
      applyFilter(pill.getAttribute("data-filter"));
    });
  });
  window.addEventListener("resize", function () { moveInd(activePill()); });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { moveInd(activePill()); });
  }
  moveInd(activePill());

  /* ---------- offline / online (ten-state: no internet) -------- */
  window.addEventListener("offline", function () {
    cards.forEach(function (c) { markCardOffline(c, true); });
  });
  window.addEventListener("online", function () {
    cards.forEach(function (c) { markCardOffline(c, false); });
  });
})();
