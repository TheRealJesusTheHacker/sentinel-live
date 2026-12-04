/* Sentinel Christmas splash — living scene engine (shared, all directions).
   Gate: Christmas Day is a FIXED date (Dec 25); the window mirrors the
   Thanksgiving 3-day pattern — day before / day of / day after:
     in window  <=>  month = December (11) AND day in {24, 25, 26}
   Disjointness (proven in the design record): Thanksgiving's window is
   Nov 21-29 in every year (two-century sweep, THANKSGIVING-SPLASH-
   2026-11-01) and Dec 24 > Nov 29; Halloween is Oct 30-Nov 1; the New
   Year window starts Dec 31 > Dec 26. No two seasonal windows can ever
   share a day.
   Sequence (Thanksgiving v4 family): living stage from first paint,
   logo flash at 4.5s front-and-center, greeting builds letter-by-letter
   from 7.25s (45ms stagger) center-bottom, fade 9.8s / hard release
   10.6s / watchdog 12s. Tap/click/key = optional skip only. Reduced
   motion: static poster + static greeting, no flash, 1.4s / 2.1s. */
(function () {
  "use strict";

  function xmInWindow(d) {
    return d.getMonth() === 11 && d.getDate() >= 24 && d.getDate() <= 26;
  }

  function mulberry32(seed) {
    var a = seed >>> 0;
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  var GREETINGS = { en: "MERRY CHRISTMAS", es: "FELIZ NAVIDAD" };

  function el(tag, cls, parent) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }

  function buildSplash(mount, cfg) {
    var reduced = window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var lang = cfg.lang || "en";
    var text = (cfg.greeting && cfg.greeting[lang]) || GREETINGS[lang] || GREETINGS.en;
    var rnd = mulberry32(cfg.seed || 20261225);
    var timers = [];
    function later(fn, ms) { timers.push(setTimeout(fn, ms)); }

    var root = el("div", "xm-splash" + (reduced ? " xm-reduced" : ""), mount);
    root.setAttribute("role", "status");
    root.setAttribute("aria-label", text.charAt(0) + text.slice(1).toLowerCase());
    var stage = el("div", "xm-stage", root);
    el("div", "xm-field", stage);
    var card = el("div", "xm-card", stage);

    if (reduced) {
      var poster = el("img", "xm-poster", card);
      poster.src = cfg.assets + "poster.jpg";
      poster.alt = "";
    } else {
      ["bg", "mid", "fg"].forEach(function (b) {
        var img = el("img", "xm-band xm-band--" + b, card);
        img.src = cfg.assets + "band-" + b + ".webp";
        img.alt = "";
      });
      el("div", "xm-exposure", card);
      if (cfg.aurora) el("div", "xm-aurora", card);
      if (cfg.moon) {
        var mh = el("div", "xm-moonh", card);
        mh.style.left = cfg.moon.x + "%"; mh.style.top = cfg.moon.y + "%";
        mh.style.width = cfg.moon.size + "%";
      }
      (cfg.glows || []).forEach(function (g) {
        var gl = el("div", "xm-glow" + (g.cls ? " xm-glow--" + g.cls : "") +
          (g.flicker ? " xm-flicker" : ""), card);
        gl.style.left = g.x + "%"; gl.style.top = g.y + "%"; gl.style.width = g.size + "%";
        if (g.flicker) gl.style.animationDuration = (1.2 + rnd() * 1.6).toFixed(2) + "s";
      });
      if (cfg.smoke) {
        var sm = el("div", "xm-smoke", card);
        sm.style.left = cfg.smoke.x + "%"; sm.style.top = cfg.smoke.y + "%";
        for (var s = 0; s < 3; s++) el("i", "", sm);
      }
      if (cfg.stars) {
        for (var st = 0; st < 46; st++) {
          var star = el("span", "xm-star", card);
          var sz = (1 + rnd() * 1.8).toFixed(1);
          star.style.left = (rnd() * 100).toFixed(1) + "%";
          star.style.top = (rnd() * 52).toFixed(1) + "%";
          star.style.width = sz + "px"; star.style.height = sz + "px";
          star.style.animationDelay = (rnd() * 3).toFixed(2) + "s";
        }
      }
      el("div", "xm-mist xm-mist--a", card);
      el("div", "xm-mist xm-mist--b", card);
      if (cfg.winsnow) {
        var ws = el("div", "xm-winsnow", card);
        ws.style.clipPath = cfg.winsnow;
        addSnow(ws, rnd, { far: 14, mid: 10, near: 0 });
      }
      if (cfg.snow) addSnow(card, rnd, cfg.snow);
      if (cfg.embers) {
        var em = el("div", "xm-embers", card);
        for (var e = 0; e < cfg.embers.n; e++) {
          var sp = el("span", "xm-ember", em);
          var esz = (3 + rnd() * 5).toFixed(1);
          sp.style.left = (cfg.embers.x + (rnd() * 6 - 3)).toFixed(1) + "%";
          sp.style.top = cfg.embers.y + "%";
          sp.style.width = esz + "px"; sp.style.height = esz + "px";
          sp.style.animationDuration = (3.2 + rnd() * 2.6).toFixed(2) + "s";
          sp.style.animationDelay = (-rnd() * 5).toFixed(2) + "s";
        }
      }
      el("div", "xm-sheen", card);
    }

    var brand = el("div", "xm-brand", card);
    brand.textContent = "SENTINEL SAFEGUARD LLC";
    el("div", "xm-dim", card);

    if (!reduced) {
      var flash = el("div", "xm-flash", card);
      flash.setAttribute("aria-hidden", "true");
      el("div", "xm-flash__bloom", flash);
      el("div", "xm-ring xm-ring--a", flash);
      el("div", "xm-ring xm-ring--b", flash);
      var box = el("div", "xm-flash__box", flash);
      ["base", "a", "b"].forEach(function (k) {
        var im = el("img", "xm-flash__img xm-flash__img--" + k, box);
        /* logo-keyed.webp = the canonical logo artwork (sha256 a4465126…)
           with its black ground luminance-keyed to alpha — the same
           keying mix-blend:screen performs, baked into the asset so the
           flash can never render as a pasted rectangle inside animated
           stacking contexts. */
        im.src = cfg.assets + "logo-keyed.webp";
        im.alt = "";
      });
      later(function () {
        stage.classList.add("xm-flash-on");
        flash.classList.add("is-flash");
      }, 4500);
    }

    var greet = el("h2", "xm-greet", card);
    var delay = 7.25;
    text.split("").forEach(function (ch) {
      if (ch === " ") { el("span", "xm-greet__sp", greet).textContent = " "; return; }
      var sp = el("span", "xm-greet__ch", greet);
      sp.textContent = ch;
      sp.style.animationDelay = delay.toFixed(3) + "s";
      delay += 0.045;
    });
    greet.classList.add("is-on");

    var skip = el("p", "xm-skip", root);
    skip.textContent = "Tap anywhere to continue";

    var done = false;
    function release(hard) {
      if (done) return; done = true;
      root.classList.add("xm-exit");
      timers.forEach(clearTimeout);
      setTimeout(function () {
        if (root.parentNode) root.parentNode.removeChild(root);
        if (cfg.onDone) cfg.onDone();
      }, hard ? 60 : 820);
    }
    root.addEventListener("pointerdown", function () { release(false); });
    window.addEventListener("keydown", function kd(ev) {
      if (done) { window.removeEventListener("keydown", kd); return; }
      release(false); window.removeEventListener("keydown", kd);
    });
    if (reduced) {
      later(function () { release(false); }, 1400);
      later(function () { release(true); }, 2100);
    } else {
      later(function () { release(false); }, 9800);
      later(function () { release(true); }, 10600);
    }
    later(function () { release(true); }, 12000); /* watchdog backstop */
    return root;
  }

  function addSnow(layer, rnd, counts) {
    var snow = layer.className === "xm-winsnow" ? layer : el("div", "xm-snow", layer);
    [["far", counts.far || 0, 2, 3.5, 8, 12], ["mid", counts.mid || 0, 3.5, 5.5, 6, 9],
     ["near", counts.near || 0, 5.5, 8, 4.5, 7]].forEach(function (spec) {
      for (var i = 0; i < spec[1]; i++) {
        var f = el("span", "xm-flake xm-flake--" + spec[0], snow);
        var sz = (spec[2] + rnd() * (spec[3] - spec[2])).toFixed(1);
        f.style.left = (rnd() * 100).toFixed(1) + "%";
        f.style.width = sz + "px"; f.style.height = sz + "px";
        var dur = spec[4] + rnd() * (spec[5] - spec[4]);
        f.style.animation = "xmFall " + dur.toFixed(2) + "s linear " +
          (-rnd() * dur).toFixed(2) + "s infinite";
        var inner = el("i", "", f);
        inner.style.animationDuration = (2.2 + rnd() * 1.6).toFixed(2) + "s";
      }
    });
  }

  if (typeof window !== "undefined") {
    window.SentinelChristmasSplash = { build: buildSplash, inWindow: xmInWindow, GREETINGS: GREETINGS };
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { inWindow: xmInWindow, GREETINGS: GREETINGS };
  }
})();
