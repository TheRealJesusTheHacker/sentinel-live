#!/usr/bin/env node
/* THANKSGIVING V4 (2026-11-01): DOM rehearsal for the public
   homepage's Thanksgiving controller. Executes the REAL
   static/js/home-thanksgiving.js against a stub DOM whose overlay
   tree mirrors site/index.html's shipped v4 markup (parallax band
   plates, exposure ramp, anchored fx wrappers, mist, three leaf
   classes, dimmer, front-and-center flash, scrim, greeting slot,
   skip line), with a fixture clock and recording timers, and proves:
     1. the COMPUTED gate: Thanksgiving = the fourth Thursday of
        November; the play window is Wed–Fri of that week —
        2025 Nov 26–28, 2026 Nov 25–27, 2027 Nov 24–26, 2028
        Nov 22–24 are IN; the days just outside are OUT; Oct 31
        (Halloween's day) and Dec 25 are OUT;
     2. out-of-window: the overlay removes itself, the welcome
        splash is untouched, no band plate is ever sourced;
     3. in-window: NO video exists anywhere in the overlay (the
        rejected T-N1 creative is gone); the three band plates are
        sourced at show time; the living layers are built (6
        candles, 18 smoke/steam puffs, 34 embers, 22 fireflies,
        54 leaves in three classes);
     4. the greeting is a DOM layer: 18 spans spell HAPPY
        THANKSGIVING, and it lives INSIDE the scene (bottom-center
        band per the owner's locked spec);
     5. the logo flash: the .tg-flash element sits inside the
        scene, and its 4.5s timer adds is-flash + the scene's
        tg-flash-on (dimmer) — fired by timer alone;
     6. release is zero-interaction: the 9.8s fade, the 10.6s hard
        release and removal fire on timers alone; the 12s watchdog
        stands behind them;
     7. session repeat: no replay, bands never sourced;
     8. reduced motion: the poster still is sourced instead, the
        bands are NOT, NO flash timer, the greeting shows as a
        still line, prompt 1.4s release;
     9. owner preview: ?preview=thanksgiving forces the season
        for one load on any date — full v4 sequence, the Halloween
        overlay steps aside, and the cadence flag is neither read
        nor written; ?preview=halloween steps aside instead.
   Exit 0 = all assertions pass; prints THANKSGIVING_LIVING_OK. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const ctrlJs = fs.readFileSync(path.join(ROOT, 'static', 'js', 'home-thanksgiving.js'), 'utf8');

let failures = 0;
function check(name, cond) {
  console.log((cond ? 'PASS ' : 'FAIL ') + name);
  if (!cond) failures++;
}

class El {
  constructor(tag) {
    this.tagName = tag; this._id = ''; this._classes = new Set();
    this.children = []; this.parent = null; this.style = {};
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

/* Build the overlay tree exactly as site/index.html ships it (v4). */
function buildOverlay() {
  const overlay = el('div', 'sentinel-thanksgiving');
  overlay.id = 'sentinel-thanksgiving';
  overlay.hidden = true;
  overlay.appendChild(el('div', 'tg-base'));
  const stage = el('div', 'sentinel-thanksgiving__stage');
  const scene = el('div', 'tg-scene');
  const bands = el('div', 'tg-bands');
  for (const [cls, band] of [['tg-band tg-band--bg', '/assets/thanksgiving-band-bg.webp'],
                             ['tg-band tg-band--mid', '/assets/thanksgiving-band-mid.webp'],
                             ['tg-band tg-band--fg', '/assets/thanksgiving-band-fg.webp']]) {
    const img = el('img', cls); img.setAttribute('data-band', band); bands.appendChild(img);
  }
  const poster = el('img', 'tg-poster');
  poster.setAttribute('data-poster', '/assets/thanksgiving-feast-poster.jpg');
  bands.appendChild(poster);
  scene.appendChild(bands);
  scene.appendChild(el('div', 'tg-expo'));
  const fxBg = el('div', 'tg-fx tg-fx--bg'); fxBg.appendChild(el('div', 'tg-moonh')); scene.appendChild(fxBg);
  const fxMid = el('div', 'tg-fx tg-fx--mid');
  const fireglow = el('div', 'tg-fireglow'); fireglow.appendChild(el('div', 'tg-fireglow__in')); fxMid.appendChild(fireglow);
  for (const [cls, anchor] of [['tg-puffs tg-puffs--smoke', 'smoke-fire'],
                               ['tg-puffs tg-puffs--smoke', 'smoke-chimney'],
                               ['tg-puffs tg-puffs--steam', 'steam-turkey'],
                               ['tg-puffs tg-puffs--steam', 'steam-bread']]) {
    const p = el('div', cls); p.setAttribute('data-anchor', anchor); fxMid.appendChild(p);
  }
  fxMid.appendChild(el('div', 'tg-candles'));
  fxMid.appendChild(el('div', 'tg-embers tg-embers--ambient'));
  fxMid.appendChild(el('div', 'tg-embers tg-embers--burst'));
  scene.appendChild(fxMid);
  scene.appendChild(el('div', 'tg-mist tg-mist--a'));
  scene.appendChild(el('div', 'tg-mist tg-mist--b'));
  scene.appendChild(el('div', 'tg-mist tg-mist--c'));
  scene.appendChild(el('div', 'tg-leaves tg-leaves--far'));
  scene.appendChild(el('div', 'tg-leaves tg-leaves--mid'));
  scene.appendChild(el('div', 'tg-leaves tg-leaves--near'));
  scene.appendChild(el('div', 'tg-dim'));
  const flash = el('div', 'tg-flash');
  flash.appendChild(el('div', 'tg-flash__bloom'));
  flash.appendChild(el('div', 'tg-ring tg-ring--a'));
  flash.appendChild(el('div', 'tg-ring tg-ring--b'));
  const box = el('div', 'tg-flash__box');
  for (const c of ['tg-flash__img tg-flash__img--base', 'tg-flash__img tg-flash__img--a', 'tg-flash__img tg-flash__img--b']) {
    const img = el('img', c); img.setAttribute('data-logo', '/assets/sentinel-safeguard-logo.jpg'); box.appendChild(img);
  }
  flash.appendChild(box);
  scene.appendChild(flash);
  scene.appendChild(el('div', 'tg-scrim'));
  const greet = el('p', 'tg-greet'); scene.appendChild(greet);
  stage.appendChild(scene);
  stage.appendChild(el('p', 'sentinel-thanksgiving__skip'));
  overlay.appendChild(stage);
  return overlay;
}

function makeWorld(fixedMs, reduced, seen, search) {
  const overlay = buildOverlay();
  const welcome = new El('div'); welcome.id = 'sentinel-splash';
  const halloween = new El('div'); halloween.id = 'sentinel-halloween';
  const byId = { 'sentinel-thanksgiving': overlay, 'sentinel-splash': welcome,
                 'sentinel-halloween': halloween };
  const timers = new Map();
  let nextTimer = 1;
  const fakeSetTimeout = (fn, delay) => { const id = nextTimer++; timers.set(id, { fn, delay }); return id; };
  const fakeClearTimeout = id => { timers.delete(id); };
  const winListeners = {};
  const storage = { v: seen ? '1' : null,
    getItem() { return this.v; }, setItem(k, val) { this.v = val; } };
  const documentElement = new El('html');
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
      getElementById: id => { const el2 = byId[id]; return el2 && !el2.detached ? el2 : null; },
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
  vm.runInContext(ctrlJs, sandbox, { filename: 'home-thanksgiving.js' });
  return {
    overlay, welcome, halloween, storage,
    scene: () => overlay.querySelector('.tg-scene'),
    greet: () => overlay.querySelector('.tg-greet'),
    flash: () => overlay.querySelector('.tg-flash'),
    bands: () => overlay.querySelectorAll('.tg-band'),
    poster: () => overlay.querySelector('.tg-poster'),
    count: cls => overlay.querySelectorAll(cls).length,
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

/* 1. the computed gate, across four Thanksgivings + edges */
for (const [label, ms, inside] of [
  ['2025 Nov 25 (Tue, day before window)', D(2025, 10, 25), false],
  ['2025 Nov 26 (Wed)', D(2025, 10, 26), true],
  ['2025 Nov 27 (Thanksgiving)', D(2025, 10, 27), true],
  ['2025 Nov 28 (Fri)', D(2025, 10, 28), true],
  ['2025 Nov 29 (Sat, day after window)', D(2025, 10, 29), false],
  ['2026 Nov 24 (Tue, day before window)', D(2026, 10, 24), false],
  ['2026 Nov 25 (Wed)', D(2026, 10, 25), true],
  ['2026 Nov 26 (Thanksgiving)', D(2026, 10, 26), true],
  ['2026 Nov 27 (Fri)', D(2026, 10, 27), true],
  ['2026 Nov 28 (Sat, day after window)', D(2026, 10, 28), false],
  ['2027 Nov 23 (Tue, day before window)', D(2027, 10, 23), false],
  ['2027 Nov 24 (Wed)', D(2027, 10, 24), true],
  ['2027 Nov 25 (Thanksgiving)', D(2027, 10, 25), true],
  ['2027 Nov 26 (Fri)', D(2027, 10, 26), true],
  ['2027 Nov 27 (Sat, day after window)', D(2027, 10, 27), false],
  ['2028 Nov 21 (Tue, day before window)', D(2028, 10, 21), false],
  ['2028 Nov 22 (Wed)', D(2028, 10, 22), true],
  ['2028 Nov 23 (Thanksgiving)', D(2028, 10, 23), true],
  ['2028 Nov 24 (Fri)', D(2028, 10, 24), true],
  ['2028 Nov 25 (Sat, day after window)', D(2028, 10, 25), false],
  ['2026 Oct 31 (Halloween — not ours)', D(2026, 9, 31), false],
  ['2026 Nov 1 (Halloween — not ours)', D(2026, 10, 1), false],
  ['2026 Dec 25', D(2026, 11, 25), false],
]) {
  const w = makeWorld(ms, false, false);
  check(`gate ${label}: ${inside ? 'IN window (overlay shows)' : 'OUT (overlay removes itself)'}`,
        inside ? (w.overlay.hidden === false && !w.overlay.detached) : w.overlay.detached === true);
  if (!inside) {
    check(`gate ${label}: welcome splash untouched`, w.welcome.detached === false);
    check(`gate ${label}: no band plate ever sourced`, w.bands().every(b => !b.src));
  }
}

/* 2. in-window full v4 sequence */
{
  const w = makeWorld(D(2026, 10, 26), false, false);
  check('in-window: overlay revealed', w.overlay.hidden === false && !w.overlay.detached);
  check('in-window: welcome splash removed for the season', w.welcome.detached === true);
  check('in-window: NO video element exists (the rejected creative is gone)', w.overlay.querySelector('video') === null);
  const bands = w.bands();
  check('scene: the three band plates are sourced at show time',
        bands.length === 3 && bands[0].src === '/assets/thanksgiving-band-bg.webp' &&
        bands[1].src === '/assets/thanksgiving-band-mid.webp' &&
        bands[2].src === '/assets/thanksgiving-band-fg.webp');
  check('scene: poster NOT sourced in the full-motion path', !w.poster().src);
  check('living: 6 candle flames built on the table',
        w.count('.tg-candle') === 6 && w.count('.tg-candle__flame') === 6);
  check('living: smoke + steam puffs built (5+5 smoke, 4+4 steam)', w.count('.tg-puff') === 18);
  check('living: embers built (14 ambient + 20 burst)', w.count('.tg-ember') === 34);
  check('living: 22 fireflies built', w.count('.tg-fly') === 22);
  check('living: leaves built in three depth classes (20/24/10)',
        w.overlay.querySelector('.tg-leaves--far').children.length === 20 &&
        w.overlay.querySelector('.tg-leaves--mid').children.length === 24 &&
        w.overlay.querySelector('.tg-leaves--near').children.length === 10);
  const g = w.greet();
  check('greeting: built at show time (DOM layer)', g.children.length === 18);
  check('greeting: switched on', g.classList.contains('is-on'));
  const letters = g.children.filter(c => c._classes.has('tg-greet__ch'));
  check('greeting: 17 letter spans spell the greeting', letters.map(s => s.textContent).join('') === 'HAPPYTHANKSGIVING');
  check('geometry: greeting lives INSIDE the scene (bottom-center band, owner spec)',
        g.parent === w.scene());
  const f = w.flash();
  check('geometry: flash lives inside the scene, over it (front and center layer)',
        !!f && f.parent === w.scene());
  const fimgs = f ? f.querySelectorAll('img') : [];
  check('flash: the controller assigns the canonical logo source at show time (data-logo pattern)',
        fimgs.length === 3 && fimgs.every(img => img.src === '/assets/sentinel-safeguard-logo.jpg'));
  check('flash: not fired before its beat', !f.classList.contains('is-flash'));
  check('flash: the 4.5s flash timer fires', w.fire(4500));
  check('flash: is-flash applied by the timer alone', f.classList.contains('is-flash'));
  check('flash: the scene dimmer rides the same timer (tg-flash-on)', w.scene().classList.contains('tg-flash-on'));
  check('zero-interaction: 9.8s fade fires on timers alone', w.fire(9800) && w.overlay.classList.contains('is-exiting'));
  check('zero-interaction: removal completes hands-free', w.fire(450) && w.overlay.detached === true);
}
/* 3. hard release + watchdog stand behind the fade */
{
  const w = makeWorld(D(2026, 10, 26), false, false);
  check('hard release: 10.6s timer armed', w.hasTimer(10600));
  check('watchdog: 12s timer armed', w.hasTimer(12000));
  check('hard release: fires and removes the overlay', w.fire(10600) && w.overlay.detached === true);
}
/* 4. session repeat */
{
  const w = makeWorld(D(2026, 10, 26), false, true);
  check('session repeat: overlay removed, no replay', w.overlay.detached === true);
  check('session repeat: bands never sourced', w.bands().every(b => !b.src));
}
/* 5. reduced motion */
{
  const w = makeWorld(D(2026, 10, 26), true, false);
  check('reduced: overlay carries the still treatment', w.overlay.classList.contains('is-reduced'));
  check('reduced: the feast poster is sourced as the still', w.poster().src === '/assets/thanksgiving-feast-poster.jpg');
  check('reduced: bands never sourced', w.bands().every(b => !b.src));
  const g = w.greet();
  check('reduced: greeting shows as a still line', g.classList.contains('tg-greet--still') && g.children.length === 18);
  check('reduced: NO flash timer is armed', w.hasTimer(4500) === false);
  check('reduced: flash never fires', !w.flash().classList.contains('is-flash'));
  check('reduced: no particles are built', w.count('.tg-leaf') === 0 && w.count('.tg-ember') === 0 && w.count('.tg-candle') === 0);
  check('reduced: 1.4s fade fires', w.fire(1400) && w.overlay.classList.contains('is-exiting'));
  check('reduced: prompt removal', w.fire(90) && w.overlay.detached === true);
}
/* 6. owner preview */
{
  const w = makeWorld(D(2026, 10, 24), false, false, '?preview=thanksgiving');
  check('preview: out-of-window date + ?preview=thanksgiving shows the splash', w.overlay.hidden === false && !w.overlay.detached);
  check('preview: the v4 scene runs (band plates sourced)', w.bands().every(b => !!b.src));
  check('preview: cadence flag is NOT written (a preview never suppresses the real showing)', w.storage.v === null);
  check('preview: welcome splash removed for the season', w.welcome.detached === true);
  check('preview: halloween overlay steps aside (the seasons never stack)', w.halloween.detached === true);
  check('preview: greeting still builds', w.greet().children.length === 18);
  check('preview: living layers still build', w.count('.tg-candle') === 6 && w.count('.tg-leaf') === 54);
  check('preview: flash timer still armed', w.hasTimer(4500));
  check('preview: release still timer-driven', w.fire(9800) && w.overlay.classList.contains('is-exiting'));
}
{
  const w = makeWorld(D(2026, 10, 24), false, true, '?preview=thanksgiving');
  check('preview: an earlier real showing does NOT suppress the preview', w.overlay.hidden === false && !w.overlay.detached);
  check('preview: cadence flag left exactly as it was', w.storage.v === '1');
}
{
  const w = makeWorld(D(2026, 9, 31), false, false, '?preview=thanksgiving');
  check("preview: on Halloween's own day the preview still shows Thanksgiving (v4)", w.overlay.hidden === false && !w.overlay.detached);
  check("preview: on Halloween's day the halloween overlay is the one that steps aside", w.halloween.detached === true);
}
{
  const w = makeWorld(D(2026, 10, 26), false, false, '?preview=halloween');
  check('preview=halloween: thanksgiving steps aside even inside its own window', w.overlay.detached === true);
  check('preview=halloween: welcome splash untouched (the door belongs to Halloween)', w.welcome.detached === false);
  check('preview=halloween: bands never sourced', w.bands().every(b => !b.src));
}
{
  const w = makeWorld(D(2026, 10, 24), false, false, '?preview=bogus');
  check('preview=<unknown>: natural behavior — overlay removes itself out of window', w.overlay.detached === true);
  check('preview=<unknown>: welcome splash untouched', w.welcome.detached === false);
}
{
  const w = makeWorld(D(2026, 10, 26), false, false);
  check('natural in-window load still consumes the cadence flag exactly as before', w.storage.v === '1');
}

console.log(failures === 0 ? 'THANKSGIVING_LIVING_OK' : 'THANKSGIVING_LIVING_FAILED');
process.exit(failures === 0 ? 0 : 1);
