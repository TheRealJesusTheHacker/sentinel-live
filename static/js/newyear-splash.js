/* Sentinel New Year splash — living scene engine (shared, all directions).
   Gate: New Year is a fixed turn of the year; the window mirrors the
   Thanksgiving 3-day pattern — day before / day of / day after Jan 1:
     in window  <=>  (month = December (11) AND day = 31)
                     OR (month = January (0) AND day in {1, 2})
   Disjointness (proven in the design record, tools/gate_test_newyear.js
   two-century sweep): Halloween is Oct 30-Nov 1; Thanksgiving's window
   is Nov 21-29 in every year; Christmas is Dec 24-26 and Dec 26 < Dec 31;
   Jan 2 < the earliest possible next-season day. No two seasonal windows
   can ever share a day.
   Sequence (Thanksgiving v4 family): living stage from first paint,
   logo flash at 4.5s front-and-center, greeting builds letter-by-letter
   from 7.25s (45ms stagger) center-bottom, fade 9.8s / hard release
   10.6s / watchdog 12s. Tap/click/key = optional skip only. Reduced
   motion: static poster + static greeting, no flash, 1.4s / 2.1s.
   New living layers vs the Christmas engine: DOM fireworks bursts
   (cfg.fireworks) and the year-turn numerals (cfg.yearTurn, N3).
   N4B ENHANCEMENT (owner: "better and more New Year's themed", the
   picked N4 rooftop + a real midnight): cfg.finale — one-shot
   choreographed volley timed to the year turn at 6.6s (build,
   crescendo, falloff; NOT the ambient 5.2s loop); cfg.toast — the
   champagne beat at midnight (gold flare on the bottle/glasses
   anchor, cork-pop sparkle fan, bubble shimmer rising in the two
   glasses; gold stays inside the owner's N4 exception scope);
   cfg.strike — a distant skyline clock-strike pulse at 6.6s;
   cfg.cityPulse — the city glow swelling with the volley;
   cfg.beams / cfg.confetti / cfg.citylights — far-city New Year
   texture (searchlight sweeps, sparse emerald/white confetti motes,
   party-window twinkles), all strictly on-palette. Reduced motion
   gains a static "2027" so the poster is still the New Year poster. */
(function () {
  "use strict";

  function nyInWindow(d) {
    var m = d.getMonth(), day = d.getDate();
    return (m === 11 && day === 31) || (m === 0 && day >= 1 && day <= 2);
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

  var GREETINGS = { en: "HAPPY NEW YEAR", es: "FELIZ AÑO NUEVO" };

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
    var rnd = mulberry32(cfg.seed || 20261231);
    var timers = [];
    function later(fn, ms) { timers.push(setTimeout(fn, ms)); }

    var root = el("div", "ny-splash" + (reduced ? " ny-reduced" : ""), mount);
    root.setAttribute("role", "status");
    root.setAttribute("aria-label", text.charAt(0) + text.slice(1).toLowerCase());
    var stage = el("div", "ny-stage", root);
    el("div", "ny-field", stage);
    var card = el("div", "ny-card", stage);

    if (reduced) {
      var poster = el("img", "ny-poster", card);
      poster.src = cfg.assets + "poster.jpg";
      poster.alt = "";
      if (cfg.yearTurn) {
        var ys = el("div", "ny-year-static", card);
        ys.setAttribute("aria-hidden", "true");
        ys.textContent = "2027";
      }
    } else {
      ["bg", "mid", "fg"].forEach(function (b) {
        var img = el("img", "ny-band ny-band--" + b, card);
        img.src = cfg.assets + "band-" + b + ".webp";
        img.alt = "";
      });
      el("div", "ny-exposure", card);
      if (cfg.aurora) el("div", "ny-aurora", card);
      if (cfg.moon) {
        var mh = el("div", "ny-moonh", card);
        mh.style.left = cfg.moon.x + "%"; mh.style.top = cfg.moon.y + "%";
        mh.style.width = cfg.moon.size + "%";
      }
      (cfg.glows || []).forEach(function (g) {
        var gl = el("div", "ny-glow" + (g.cls ? " ny-glow--" + g.cls : "") +
          (g.flicker ? " ny-flicker" : ""), card);
        gl.style.left = g.x + "%"; gl.style.top = g.y + "%"; gl.style.width = g.size + "%";
        if (g.flicker) gl.style.animationDuration = (1.2 + rnd() * 1.6).toFixed(2) + "s";
      });
      if (cfg.smoke) {
        var sm = el("div", "ny-smoke", card);
        sm.style.left = cfg.smoke.x + "%"; sm.style.top = cfg.smoke.y + "%";
        for (var s = 0; s < 3; s++) el("i", "", sm);
      }
      if (cfg.stars) {
        for (var st = 0; st < 46; st++) {
          var star = el("span", "ny-star", card);
          var sz = (1 + rnd() * 1.8).toFixed(1);
          star.style.left = (rnd() * 100).toFixed(1) + "%";
          star.style.top = (rnd() * 52).toFixed(1) + "%";
          star.style.width = sz + "px"; star.style.height = sz + "px";
          star.style.animationDelay = (rnd() * 3).toFixed(2) + "s";
        }
      }
      el("div", "ny-mist ny-mist--a", card);
      el("div", "ny-mist ny-mist--b", card);
      if (cfg.winsnow) {
        var ws = el("div", "ny-winsnow", card);
        ws.style.clipPath = cfg.winsnow;
        addSnow(ws, rnd, { far: 14, mid: 10, near: 0 });
      }
      if (cfg.snow) addSnow(card, rnd, cfg.snow);
      if (cfg.embers) {
        var em = el("div", "ny-embers", card);
        for (var e = 0; e < cfg.embers.n; e++) {
          var sp = el("span", "ny-ember", em);
          var esz = (3 + rnd() * 5).toFixed(1);
          sp.style.left = (cfg.embers.x + (rnd() * 6 - 3)).toFixed(1) + "%";
          sp.style.top = cfg.embers.y + "%";
          sp.style.width = esz + "px"; sp.style.height = esz + "px";
          sp.style.animationDuration = (3.2 + rnd() * 2.6).toFixed(2) + "s";
          sp.style.animationDelay = (-rnd() * 5).toFixed(2) + "s";
        }
      }
      if (cfg.fireworks) {
        var bl = el("div", "ny-bursts", card);
        cfg.fireworks.forEach(function (fw) {
          var b = el("div", "ny-burst" + (fw.cls ? " ny-burst--" + fw.cls : ""), bl);
          b.style.left = fw.x + "%"; b.style.top = fw.y + "%";
          b.style.setProperty("--dl", (fw.delay || 0) + "s");
          b.style.setProperty("--rd", (fw.r * 2) + "px");
          el("span", "ny-burst__core", b);
          for (var k = 0; k < 14; k++) {
            var sp = el("i", "", b);
            var ang = (k / 14) * 360 + rnd() * 18;
            var dist = fw.r * (0.55 + rnd() * 0.5);
            sp.style.setProperty("--a", ang.toFixed(1) + "deg");
            sp.style.setProperty("--d", dist.toFixed(0) + "px");
          }
        });
      }
      if (cfg.beams) {
        var bm = el("div", "ny-beams", card);
        cfg.beams.forEach(function (b) {
          var bd = el("div", "ny-beam" + (b.flip ? " ny-beam--flip" : ""), bm);
          bd.style.left = (b.flip ? b.x - 48 : b.x) + "%";
          bd.style.top = b.y + "%";
          bd.style.setProperty("--tilt", (b.tilt || 0) + "deg");
          bd.style.animationDuration = (b.dur || 9) + "s";
          bd.style.animationDelay = (-(rnd() * 4)).toFixed(2) + "s";
        });
      }
      if (cfg.citylights) {
        var cl = el("div", "ny-winlights", card);
        cfg.citylights.forEach(function (c) {
          for (var w = 0; w < c.n; w++) {
            var wd = el("span", "ny-win" + (rnd() > 0.72 ? " ny-win--white" : ""), cl);
            wd.style.left = (c.x + (rnd() * c.w - c.w / 2)).toFixed(1) + "%";
            wd.style.top = (c.y + (rnd() * c.h - c.h / 2)).toFixed(1) + "%";
            wd.style.animationDelay = (rnd() * 4).toFixed(2) + "s";
            wd.style.animationDuration = (2.6 + rnd() * 3).toFixed(2) + "s";
          }
        });
      }
      if (cfg.confetti) {
        var cf = el("div", "ny-confetti", card);
        for (var ci = 0; ci < cfg.confetti.n; ci++) {
          var cm = el("span", "ny-mote" + (ci % 3 === 2 ? " ny-mote--white" : ""), cf);
          cm.style.left = (rnd() * 100).toFixed(1) + "%";
          cm.style.top = (cfg.confetti.top + rnd() * cfg.confetti.band).toFixed(1) + "%";
          var cd = 7 + rnd() * 5;
          cm.style.animationDuration = cd.toFixed(2) + "s";
          cm.style.animationDelay = (-rnd() * cd).toFixed(2) + "s";
        }
      }
      if (cfg.finale) {
        var fl = el("div", "ny-bursts ny-finale", card);
        cfg.finale.forEach(function (fw) {
          var b = el("div", "ny-fburst" + (fw.cls ? " ny-fburst--" + fw.cls : ""), fl);
          b.style.left = fw.x + "%"; b.style.top = fw.y + "%";
          b.style.setProperty("--dl", (fw.at || 0) + "s");
          b.style.setProperty("--rd", (fw.r * 2) + "px");
          el("span", "ny-fburst__halo", b);
          el("span", "ny-fburst__core", b);
          var nsp = fw.sparks || 18;
          for (var k = 0; k < nsp; k++) {
            var sp = el("i", "", b);
            var ang = (k / nsp) * 360 + rnd() * 22;
            /* distances cluster inward (pow curve) so a frozen frame
               reads as a burst of light, not a dotted ring */
            var dist = fw.r * (0.3 + Math.pow(rnd(), 1.4) * 0.85);
            var ssz = (3 + rnd() * 3.5).toFixed(1);
            sp.style.width = ssz + "px"; sp.style.height = ssz + "px";
            sp.style.margin = (-ssz / 2) + "px";
            sp.style.setProperty("--a", ang.toFixed(1) + "deg");
            sp.style.setProperty("--d", dist.toFixed(0) + "px");
          }
        });
      }
      if (cfg.cityPulse) el("div", "ny-citypulse", card);
      if (cfg.strike) {
        var sk = el("div", "ny-strike", card);
        sk.style.left = cfg.strike.x + "%"; sk.style.top = cfg.strike.y + "%";
        el("span", "ny-strike__ring", sk);
        el("span", "ny-strike__ring ny-strike__ring--b", sk);
        el("span", "ny-strike__core", sk);
      }
      if (cfg.toast) {
        var tl = el("div", "ny-toast", card);
        var tf = el("div", "ny-toast__flare", tl);
        tf.style.left = cfg.toast.x + "%"; tf.style.top = cfg.toast.y + "%";
        tf.style.width = (cfg.toast.size || 26) + "%";
        var ck = el("div", "ny-cork", tl);
        ck.style.left = cfg.toast.corkX + "%"; ck.style.top = cfg.toast.corkY + "%";
        el("span", "ny-cork__core", ck);
        for (var q = 0; q < 9; q++) {
          var cs = el("i", "", ck);
          var cang = -160 + q * 22 + rnd() * 10; /* upward fan off the cork */
          var cdist = 26 + rnd() * 30;
          cs.style.setProperty("--a", cang.toFixed(1) + "deg");
          cs.style.setProperty("--d", cdist.toFixed(0) + "px");
        }
        var bb = el("div", "ny-bubbles", tl);
        (cfg.toast.glasses || []).forEach(function (gx) {
          for (var bi = 0; bi < 6; bi++) {
            var bd2 = el("span", "ny-bubble", bb);
            bd2.style.left = (gx + (rnd() * 1.6 - 0.8)).toFixed(2) + "%";
            bd2.style.top = cfg.toast.bubbleTop + "%";
            bd2.style.animationDelay = (6.7 + bi * 0.33 + rnd() * 0.2).toFixed(2) + "s";
            bd2.style.animationDuration = (1.1 + rnd() * 0.5).toFixed(2) + "s";
          }
        });
      }
      if (cfg.yearTurn) {
        var yr = el("div", "ny-year", card);
        yr.setAttribute("aria-hidden", "true");
        var yo = el("span", "ny-year__old", yr); yo.textContent = "2026";
        var yn = el("span", "ny-year__new", yr); yn.textContent = "2027";
        /* the turn lands just after the logo flash envelope ends
           (~6.55s): the old year glitches out, the new year punches in,
           holds, and is gone before the 9.8s fade (CSS: 3s envelope). */
        later(function () { yr.classList.add("is-turn"); }, 6600);
      }
      el("div", "ny-sheen", card);
    }

    var brand = el("div", "ny-brand", card);
    brand.textContent = "SENTINEL SAFEGUARD LLC";
    el("div", "ny-dim", card);

    if (!reduced) {
      var flash = el("div", "ny-flash", card);
      flash.setAttribute("aria-hidden", "true");
      el("div", "ny-flash__bloom", flash);
      el("div", "ny-ring ny-ring--a", flash);
      el("div", "ny-ring ny-ring--b", flash);
      var box = el("div", "ny-flash__box", flash);
      ["base", "a", "b"].forEach(function (k) {
        var im = el("img", "ny-flash__img ny-flash__img--" + k, box);
        /* logo-keyed.webp = the canonical logo artwork (sha256 a4465126…)
           with its black ground luminance-keyed to alpha — the same
           keying mix-blend:screen performs, baked into the asset so the
           flash can never render as a pasted rectangle inside animated
           stacking contexts. */
        im.src = cfg.assets + "logo-keyed.webp";
        im.alt = "";
      });
      later(function () {
        stage.classList.add("ny-flash-on");
        flash.classList.add("is-flash");
      }, 4500);
    }

    var greet = el("h2", "ny-greet", card);
    var delay = 7.25;
    text.split("").forEach(function (ch) {
      if (ch === " ") { el("span", "ny-greet__sp", greet).textContent = " "; return; }
      var sp = el("span", "ny-greet__ch", greet);
      sp.textContent = ch;
      sp.style.animationDelay = delay.toFixed(3) + "s";
      delay += 0.045;
    });
    greet.classList.add("is-on");

    var skip = el("p", "ny-skip", root);
    skip.textContent = "Tap anywhere to continue";

    var done = false;
    function release(hard) {
      if (done) return; done = true;
      root.classList.add("ny-exit");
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
    var snow = layer.className === "ny-winsnow" ? layer : el("div", "ny-snow", layer);
    [["far", counts.far || 0, 2, 3.5, 8, 12], ["mid", counts.mid || 0, 3.5, 5.5, 6, 9],
     ["near", counts.near || 0, 5.5, 8, 4.5, 7]].forEach(function (spec) {
      for (var i = 0; i < spec[1]; i++) {
        var f = el("span", "ny-flake ny-flake--" + spec[0], snow);
        var sz = (spec[2] + rnd() * (spec[3] - spec[2])).toFixed(1);
        f.style.left = (rnd() * 100).toFixed(1) + "%";
        f.style.width = sz + "px"; f.style.height = sz + "px";
        var dur = spec[4] + rnd() * (spec[5] - spec[4]);
        f.style.animation = "nyFall " + dur.toFixed(2) + "s linear " +
          (-rnd() * dur).toFixed(2) + "s infinite";
        var inner = el("i", "", f);
        inner.style.animationDuration = (2.2 + rnd() * 1.6).toFixed(2) + "s";
      }
    });
  }

  if (typeof window !== "undefined") {
    window.SentinelNewYearSplash = { build: buildSplash, inWindow: nyInWindow, GREETINGS: GREETINGS };
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { inWindow: nyInWindow, GREETINGS: GREETINGS };
  }
})();
