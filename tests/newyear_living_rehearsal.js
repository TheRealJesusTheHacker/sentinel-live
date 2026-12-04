#!/usr/bin/env node
/* NEWYEAR-2026-11-25 (N4B "Champagne Watch, Enhanced", owner
   pick 2026-11-25, approved AS SHOWN with its labeled
   off-palette champagne-gold exception): DOM rehearsal for
   the public homepage's New Year controller + the shared New
   Year engine. Executes the REAL static/js/newyear-splash.js
   (engine) and the REAL static/js/home-newyear.js
   (controller), in the page's load order, against a stub DOM
   whose dormant tree mirrors site/index.html's shipped markup
   (empty New Year mount, welcome / Christmas / Thanksgiving /
   Halloween overlays), with a fixture clock and recording
   timers, and proves:
     1. the FIXED-DATE gate: Dec 31 – Jan 2 IN (2025/2026/
        2027), Dec 30 / Jan 3 OUT; Christmas Day 2026 (Dec 25),
        Thanksgiving Day 2026 (Nov 26) and Halloween (Oct 31)
        are OUT;
     2. disjointness: sweeping every day of 1900–2100, the New
        Year window never overlaps the Halloween, Thanksgiving
        or Christmas windows (engine's inWindow);
     3. out-of-window: the overlay removes itself, the welcome
        splash is untouched, the mount stays empty (nothing
        seasonal is built or sourced);
     4. in-window: the engine builds the N4B scene — three band
        plates sourced from /assets/newyear/, the keyed logo in
        the flash (3 imgs), 45 snowfall flakes in three classes,
        2 anchored glows (1 gold = the approved champagne
        exception, 1 soft), the moon halo, 2 ambient bursts
        (1 gold), 2 searchlight beams, 25 party windows, 15
        confetti motes, the 8-burst finale (3 white, 1 gold,
        154 sparks), the city pulse, the clock strike, the
        toast (flare + cork + 12 bubbles), and the year layer
        ("2026" resting, "2027" waiting);
     5. the greeting is a DOM layer: spans spell HAPPY NEW
        YEAR, built by the engine at show time; with an es page
        lang the same build spells FELIZ AÑO NUEVO;
     6. the logo flash: its 4.5s timer adds is-flash + the
        stage's ny-flash-on by timer alone; the year turn: its
        6.6s timer adds is-turn to the year layer;
     7. release is zero-interaction: the 9.8s fade, the engine
        removal, the controller's onDone cleanup (splash-lock
        off, overlay gone); the 12s watchdogs stand behind;
     8. session repeat: no replay, mount never built;
     9. reduced motion: the poster still is sourced instead,
        the bands are NOT, NO flash element exists, the static
        "2027" rides the poster, prompt 1.4s release;
    10. owner preview: ?preview=newyear forces the season for
        one load on any date — full sequence, the Christmas +
        Thanksgiving + Halloween overlays step aside, and the
        cadence flag is neither read nor written;
        ?preview=christmas / ?preview=thanksgiving /
        ?preview=halloween step aside; unknown values follow
        the natural gate.
   Exit 0 = all assertions pass; prints NEWYEAR_LIVING_OK. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const engineJs = fs.readFileSync(path.join(ROOT, 'static', 'js', 'newyear-splash.js'), 'utf8');
const ctrlJs = fs.readFileSync(path.join(ROOT, 'static', 'js', 'home-newyear.js'), 'utf8');

let failures = 0;
function check(name, cond) {
  console.log((cond ? 'PASS ' : 'FAIL ') + name);
  if (!cond) failures++;
}

class StyleStub {
  constructor() { this.vars = {}; }
  setProperty(k, v) { this.vars[k] = String(v); }
  getPropertyValue(k) { return this.vars[k] || ''; }
}
class El {
  constructor(tag) {
    this.tagName = tag; this._id = ''; this._classes = new Set();
    this.children = []; this.parent = null; this.style = new StyleStub();
    this._listeners = {}; this.attrs = {}; this.dataset = {};
    this.hidden = false; this.detached = false; this.textContent = '';
  }
  get id() { return this._id; } set id(v) { this._id = v; }
  get className() { return [...this._classes].join(' '); }
  set className(v) { this._classes = new Set(String(v).split(/\s+/).filter(Boolean)); }
  get classList() { const s = this._classes; return {
    add: c => s.add(c), contains: c => s.has(c), remove: c => s.delete(c) }; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(t, f) { (this._listeners[t] = this._listeners[t] || []).push(f); }
  removeEventListener(t, f) { const a = this._listeners[t] || []; const i = a.indexOf(f); if (i >= 0) a.splice(i, 1); }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  get parentNode() { return this.parent; }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); if (c.parent === this) c.parent = null; c.detached = true; return c; }
  remove() { this.detached = true; if (this.parent) { const i = this.parent.children.indexOf(this); if (i >= 0) this.parent.children.splice(i, 1); this.parent = null; } }
  dispatch(t) { (this._listeners[t] || []).slice().forEach(f => f({ type: t })); }
  querySelector(sel) {
    const byClass = sel.startsWith('.');
    const want = byClass ? sel.slice(1) : sel;
    let hit = null;
    (function walk(e) {
      if (hit) return;
      for (const c of e.children) {
        if (byClass ? c._classes.has(want) : c.tagName === want) { hit = c; return; }
        walk(c);
      }
    })(this);
    return hit;
  }
  querySelectorAll(sel) {
    const byClass = sel.startsWith('.');
    const want = byClass ? sel.slice(1) : sel;
    const out = [];
    (function walk(e) {
      for (const c of e.children) {
        if (byClass ? c._classes.has(want) : c.tagName === want) out.push(c);
        walk(c);
      }
    })(this);
    return out;
  }
}

function el(tag, cls) { const e = new El(tag); if (cls) e.className = cls; return e; }

/* The dormant tree exactly as site/index.html ships it. */
function buildTree() {
  const welcome = el('div', 'sentinel-splash'); welcome.id = 'sentinel-splash';
  const newyear = el('div', 'sentinel-newyear'); newyear.id = 'sentinel-newyear';
  newyear.hidden = true;
  const mount = el('div', 'sentinel-newyear__mount'); mount.id = 'sentinel-newyear-mount';
  newyear.appendChild(mount);
  const christmas = el('div', 'sentinel-christmas'); christmas.id = 'sentinel-christmas';
  const tg = el('div', 'sentinel-thanksgiving'); tg.id = 'sentinel-thanksgiving';
  const hw = el('div', 'sentinel-halloween'); hw.id = 'sentinel-halloween';
  return { welcome, newyear, mount, christmas, tg, hw };
}

function makeWorld(fixedMs, reduced, seen, search, lang) {
  const T = buildTree();
  const byId = { 'sentinel-newyear': T.newyear, 'sentinel-newyear-mount': T.mount,
                 'sentinel-splash': T.welcome, 'sentinel-christmas': T.christmas,
                 'sentinel-thanksgiving': T.tg, 'sentinel-halloween': T.hw };
  const timers = new Map();
  let nextTimer = 1;
  const fakeSetTimeout = (fn, delay) => { const id = nextTimer++; timers.set(id, { fn, delay }); return id; };
  const fakeClearTimeout = id => { timers.delete(id); };
  const winListeners = {};
  const storage = { v: seen ? '1' : null,
    getItem() { return this.v; }, setItem(k, val) { this.v = val; } };
  const documentElement = new El('html');
  documentElement.setAttribute('lang', lang || 'en');
  const body = new El('body');
  const winStub = {
    matchMedia: () => ({ matches: !!reduced }),
    setTimeout: fakeSetTimeout, clearTimeout: fakeClearTimeout,
    sessionStorage: storage,
    location: { search: search || '' },
    addEventListener(t, f) { (winListeners[t] = winListeners[t] || []).push(f); },
    removeEventListener(t, f) { const a = winListeners[t] || []; const i = a.indexOf(f); if (i >= 0) a.splice(i, 1); },
  };
  class FakeDate extends Date {
    constructor(...a) { super(...(a.length ? a : [fixedMs])); }
    static now() { return fixedMs; }
  }
  const sandbox = {
    document: {
      getElementById: id => { const e2 = byId[id]; return e2 && !e2.detached ? e2 : null; },
      createElement: tag => new El(tag),
      documentElement, body,
    },
    window: winStub,
    Date: FakeDate,
    setTimeout: fakeSetTimeout, clearTimeout: fakeClearTimeout,
    console,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(engineJs, sandbox, { filename: 'newyear-splash.js' });
  const engine = winStub.SentinelNewYearSplash;
  vm.runInContext(ctrlJs, sandbox, { filename: 'home-newyear.js' });
  return {
    ...T, storage, engine, documentElement, body,
    splashRoot: () => T.mount.querySelector('.ny-splash'),
    count: cls => T.mount.querySelectorAll(cls).length,
    fire: delay => {
      for (const [id, t] of [...timers.entries()]) {
        if (t.delay === delay) { timers.delete(id); t.fn(); return true; }
      }
      return false;
    },
    hasTimer: delay => [...timers.values()].some(t => t.delay === delay),
  };
}
const D = (y, m, d) => new Date(y, m, d, 12, 0, 0).getTime();

/* 1. the fixed-date gate */
for (const [label, ms, inside] of [
  ['2026 Dec 30 (day before window)', D(2026, 11, 30), false],
  ['2026 Dec 31 (New Year\'s Eve)', D(2026, 11, 31), true],
  ['2027 Jan 1 (New Year\'s Day)', D(2027, 0, 1), true],
  ['2027 Jan 2 (day after)', D(2027, 0, 2), true],
  ['2027 Jan 3 (day after window)', D(2027, 0, 3), false],
  ['2025 Dec 31', D(2025, 11, 31), true],
  ['2026 Jan 1', D(2026, 0, 1), true],
  ['2026 Jan 2', D(2026, 0, 2), true],
  ['2027 Dec 31', D(2027, 11, 31), true],
  ['2027 Jan 3 (day after window)', D(2027, 0, 3), false],
  ['2026 Dec 25 (Christmas — not ours)', D(2026, 11, 25), false],
  ['2026 Nov 26 (Thanksgiving — not ours)', D(2026, 10, 26), false],
  ['2026 Oct 31 (Halloween — not ours)', D(2026, 9, 31), false],
]) {
  const w = makeWorld(ms, false, false);
  check(`gate ${label}: ${inside ? 'IN window (scene builds)' : 'OUT (overlay removes itself)'}`,
        inside ? !!w.splashRoot() : w.newyear.detached === true);
  if (!inside) {
    check(`gate ${label}: welcome splash untouched`, w.welcome.detached === false);
    check(`gate ${label}: mount stays empty — nothing seasonal built`, w.mount.children.length === 0);
  }
}

/* 2. two-century disjointness sweep (engine gate vs the other
      seasonal rules, computed the way each surface computes them) */
{
  const w = makeWorld(D(2026, 11, 31), false, false);
  const inNy = w.engine.inWindow;
  const tgDay = y => { const dow = new Date(y, 10, 1).getDay(); return 1 + ((4 - dow + 7) % 7) + 21; };
  let overlap = 0, nyDays = 0;
  for (let y = 1900; y <= 2100; y++) {
    for (let m = 0; m < 12; m++) {
      for (let d = 1; d <= 31; d++) {
        const dt = new Date(y, m, d);
        if (dt.getMonth() !== m) continue;
        if (!inNy(dt)) continue;
        nyDays++;
        const hw = (m === 9 && d >= 30) || (m === 10 && d === 1);
        const tg = m === 10 && d >= tgDay(y) - 1 && d <= tgDay(y) + 1;
        const xm = m === 11 && d >= 24 && d <= 26;
        if (hw || tg || xm) overlap++;
      }
    }
  }
  check('sweep 1900–2100: New Year window is exactly 3 days × 201 years', nyDays === 603);
  check('sweep 1900–2100: zero overlap with Halloween / Thanksgiving / Christmas', overlap === 0);
}

/* 3. in-window full N4B sequence */
{
  const w = makeWorld(D(2026, 11, 31), false, false);
  check('in-window: overlay revealed', w.newyear.hidden === false && !w.newyear.detached);
  check('in-window: welcome splash removed for the season', w.welcome.detached === true);
  check('in-window: christmas overlay removed (never stack)', w.christmas.detached === true);
  check('in-window: thanksgiving overlay removed (never stack)', w.tg.detached === true);
  check('in-window: halloween overlay removed (never stack)', w.hw.detached === true);
  check('in-window: splash-lock on the page while the scene plays',
        w.documentElement.classList.contains('splash-lock'));
  const bands = w.mount.querySelectorAll('.ny-band');
  check('scene: the three band plates are sourced from the newyear assets',
        bands.length === 3 && bands[0].src === '/assets/newyear/band-bg.webp' &&
        bands[1].src === '/assets/newyear/band-mid.webp' &&
        bands[2].src === '/assets/newyear/band-fg.webp');
  check('scene: poster NOT sourced in the full-motion path', !w.mount.querySelector('.ny-poster'));
  check('living: moon halo built', w.count('.ny-moonh') === 1);
  const glows = w.mount.querySelectorAll('.ny-glow');
  check('living: 2 anchored glows (1 gold champagne anchor + 1 soft city wash)',
        glows.length === 2 && w.count('.ny-glow--gold') === 1 && w.count('.ny-glow--soft') === 1);
  check('living: the champagne glow flickers', w.count('.ny-flicker') === 1);
  check('living: three-class snowfall (22 far + 16 mid + 7 near = 45 flakes)',
        w.count('.ny-flake') === 45 && w.count('.ny-flake--far') === 22 &&
        w.count('.ny-flake--mid') === 16 && w.count('.ny-flake--near') === 7);
  check('living: 2 ambient bursts (1 gold = the firework accent exception)',
        w.count('.ny-burst') === 2 && w.count('.ny-burst--gold') === 1);
  check('living: 2 searchlight beams (1 flipped)', w.count('.ny-beam') === 2 && w.count('.ny-beam--flip') === 1);
  check('living: 25 party windows twinkle in the far city', w.count('.ny-win') === 25);
  check('living: 15 confetti motes drift', w.count('.ny-mote') === 15);
  const fb = w.mount.querySelectorAll('.ny-fburst');
  check('finale: 8 choreographed bursts (3 white, 1 gold, 4 emerald)',
        fb.length === 8 && w.count('.ny-fburst--white') === 3 && w.count('.ny-fburst--gold') === 1);
  check('finale: 154 sparks across the volley',
        fb.reduce((n, b) => n + b.querySelectorAll('i').length, 0) === 154);
  check('midnight: the city pulse rides the volley', w.count('.ny-citypulse') === 1);
  check('midnight: the clock strike is built (2 rings + core)',
        w.count('.ny-strike') === 1 && w.count('.ny-strike__ring') === 2 && w.count('.ny-strike__core') === 1);
  check('toast: flare + cork (core + 9 sparks) + 12 glass bubbles',
        w.count('.ny-toast') === 1 && w.count('.ny-toast__flare') === 1 &&
        w.count('.ny-cork') === 1 && w.mount.querySelector('.ny-cork').querySelectorAll('i').length === 9 &&
        w.count('.ny-bubble') === 12);
  const yr = w.mount.querySelector('.ny-year');
  check('year turn: "2026" rests and "2027" waits in the year layer',
        !!yr && w.mount.querySelector('.ny-year__old').textContent === '2026' &&
        w.mount.querySelector('.ny-year__new').textContent === '2027' &&
        !yr.classList.contains('is-turn'));
  check('brand: the Sentinel Safeguard LLC name rides the card',
        w.mount.querySelector('.ny-brand').textContent === 'SENTINEL SAFEGUARD LLC');
  const g = w.mount.querySelector('.ny-greet');
  const letters = g.children.filter(c => c._classes.has('ny-greet__ch'));
  check('greeting: 12 letter spans spell the greeting (DOM layer)',
        letters.map(s => s.textContent).join('') === 'HAPPYNEWYEAR');
  check('greeting: switched on', g.classList.contains('is-on'));
  const f = w.mount.querySelector('.ny-flash');
  const fimgs = f.querySelectorAll('img');
  check('flash: the three flash images carry the KEYED canonical logo',
        fimgs.length === 3 && fimgs.every(img => img.src === '/assets/newyear/logo-keyed.webp'));
  check('flash: not fired before its beat', !f.classList.contains('is-flash'));
  check('flash: the 4.5s flash timer fires', w.fire(4500));
  check('flash: is-flash applied by the timer alone', f.classList.contains('is-flash'));
  check('flash: the stage dim rides the same timer (ny-flash-on)',
        w.mount.querySelector('.ny-stage').classList.contains('ny-flash-on'));
  check('year turn: the 6.6s timer turns the year', w.fire(6600) && yr.classList.contains('is-turn'));
  check('zero-interaction: 9.8s fade fires on timers alone',
        w.fire(9800) && w.splashRoot().classList.contains('ny-exit'));
  check('zero-interaction: engine removal completes hands-free', w.fire(820) && !w.splashRoot());
  check('cleanup: onDone removed the overlay + the splash-lock',
        w.newyear.detached === true && !w.documentElement.classList.contains('splash-lock'));
}
/* 4. hard release + watchdogs stand behind the fade */
{
  const w = makeWorld(D(2026, 11, 31), false, false);
  check('hard release: 10.6s engine timer armed', w.hasTimer(10600));
  check('watchdog: 12s timers armed (engine + controller)', w.hasTimer(12000));
  check('hard release: fires and clears the scene', w.fire(10600) && w.fire(60) && !w.splashRoot());
}
/* 5. session repeat */
{
  const w = makeWorld(D(2026, 11, 31), false, true);
  check('session repeat: overlay removed, no replay', w.newyear.detached === true);
  check('session repeat: mount never built', w.mount.children.length === 0);
}
/* 6. reduced motion */
{
  const w = makeWorld(D(2026, 11, 31), true, false);
  const root = w.splashRoot();
  check('reduced: scene root carries the still treatment', !!root && root.classList.contains('ny-reduced'));
  const poster = w.mount.querySelector('.ny-poster');
  check('reduced: the rooftop poster is sourced as the still', !!poster && poster.src === '/assets/newyear/poster.jpg');
  check('reduced: the static "2027" rides the poster', !!w.mount.querySelector('.ny-year-static') &&
        w.mount.querySelector('.ny-year-static').textContent === '2027');
  check('reduced: bands never sourced', w.count('.ny-band') === 0);
  check('reduced: NO flash element exists', !w.mount.querySelector('.ny-flash'));
  check('reduced: no flakes, no bursts, no finale', w.count('.ny-flake') === 0 &&
        w.count('.ny-burst') === 0 && w.count('.ny-fburst') === 0);
  const g = w.mount.querySelector('.ny-greet');
  check('reduced: greeting present as the still line', !!g && g.children.length === 14);
  check('reduced: 1.4s fade fires', w.fire(1400) && root.classList.contains('ny-exit'));
  check('reduced: prompt removal + overlay cleanup', w.fire(820) && w.newyear.detached === true);
}
/* 7. owner preview */
{
  const w = makeWorld(D(2026, 10, 24), false, false, '?preview=newyear');
  check('preview: out-of-window date + ?preview=newyear shows the splash', !!w.splashRoot());
  check('preview: cadence flag is NOT written (a preview never suppresses the real showing)', w.storage.v === null);
  check('preview: welcome splash removed for the season', w.welcome.detached === true);
  check('preview: christmas overlay steps aside (the seasons never stack)', w.christmas.detached === true);
  check('preview: thanksgiving overlay steps aside', w.tg.detached === true);
  check('preview: halloween overlay steps aside', w.hw.detached === true);
  check('preview: the scene runs (band plates sourced)', w.mount.querySelectorAll('.ny-band').length === 3);
  check('preview: release still timer-driven', w.fire(9800) && w.splashRoot().classList.contains('ny-exit'));
}
{
  const w = makeWorld(D(2026, 10, 24), false, true, '?preview=newyear');
  check('preview: an earlier real showing does NOT suppress the preview', !!w.splashRoot());
  check('preview: cadence flag left exactly as it was', w.storage.v === '1');
}
{
  const w = makeWorld(D(2026, 11, 25), false, false, '?preview=newyear');
  check("preview: on Christmas's own day the preview still shows New Year", !!w.splashRoot());
  check("preview: on Christmas's day the christmas overlay is the one that steps aside", w.christmas.detached === true);
}
{
  const w = makeWorld(D(2027, 0, 1), false, false, '?preview=christmas');
  check('preview=christmas: newyear steps aside even inside its own window', w.newyear.detached === true);
  check('preview=christmas: welcome splash untouched (the door belongs to Christmas)', w.welcome.detached === false);
  check('preview=christmas: mount never built', w.mount.children.length === 0);
}
{
  const w = makeWorld(D(2027, 0, 1), false, false, '?preview=thanksgiving');
  check('preview=thanksgiving: newyear steps aside even inside its own window', w.newyear.detached === true);
  check('preview=thanksgiving: welcome splash untouched', w.welcome.detached === false);
}
{
  const w = makeWorld(D(2027, 0, 1), false, false, '?preview=halloween');
  check('preview=halloween: newyear steps aside even inside its own window', w.newyear.detached === true);
  check('preview=halloween: welcome splash untouched', w.welcome.detached === false);
}
{
  const w = makeWorld(D(2026, 11, 30), false, false, '?preview=bogus');
  check('preview=<unknown>: natural behavior — overlay removes itself out of window', w.newyear.detached === true);
  const w2 = makeWorld(D(2026, 11, 31), false, false, '?preview=bogus');
  check('preview=<unknown>: natural behavior — in-window load still shows', !!w2.splashRoot());
}
{
  const w = makeWorld(D(2026, 11, 31), false, false);
  check('natural in-window load still consumes the cadence flag exactly as designed', w.storage.v === '1');
}
/* 8. Spanish drop-in: the engine greeting follows the page lang */
{
  const w = makeWorld(D(2026, 11, 31), false, false, '', 'es');
  const g = w.mount.querySelector('.ny-greet');
  const letters = g.children.filter(c => c._classes.has('ny-greet__ch'));
  check('es: with an es page lang the greeting spells FELIZ AÑO NUEVO',
        letters.map(s => s.textContent).join('') === 'FELIZAÑONUEVO');
}

console.log(failures === 0 ? 'NEWYEAR_LIVING_OK' : 'NEWYEAR_LIVING_FAILED');
process.exit(failures === 0 ? 0 : 1);
