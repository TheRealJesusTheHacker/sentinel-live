#!/usr/bin/env node
/* CHRISTMAS-2026-11-25 (C3 "Hearth & Tree", owner pick
   2026-11-25): DOM rehearsal for the public homepage's Christmas
   controller + the shared Christmas engine. Executes the REAL
   static/js/christmas-splash.js (engine) and the REAL
   static/js/home-christmas.js (controller), in the page's load
   order, against a stub DOM whose dormant tree mirrors
   site/index.html's shipped markup (empty Christmas mount,
   welcome / Thanksgiving / Halloween overlays), with a fixture
   clock and recording timers, and proves:
     1. the FIXED-DATE gate: Dec 24–26 IN (2025/2026/2027),
        Dec 23 / Dec 27 OUT; Thanksgiving Day 2026 (Nov 26),
        Halloween (Oct 31) and New Year (Jan 1) are OUT;
     2. disjointness: sweeping every day of 1900–2100, the
        Christmas window never overlaps the Halloween,
        Thanksgiving or New Year windows (engine's inWindow);
     3. out-of-window: the overlay removes itself, the welcome
        splash is untouched, the mount stays empty (nothing
        seasonal is built or sourced);
     4. in-window: the engine builds the C3 scene — three band
        plates sourced from /assets/christmas/, the keyed logo
        in the flash (3 imgs), 14 hearth embers, window snow
        clipped to the panes (24 flakes), 3 anchored glows
        (2 warm = the approved firelight exception, 1 soft);
     5. the greeting is a DOM layer: spans spell MERRY
        CHRISTMAS, built by the engine at show time; with an
        es page lang the same build spells FELIZ NAVIDAD;
     6. the logo flash: its 4.5s timer adds is-flash + the
        stage's xm-flash-on by timer alone;
     7. release is zero-interaction: the 9.8s fade, the engine
        removal, the controller's onDone cleanup (splash-lock
        off, overlay gone); the 12s watchdogs stand behind;
     8. session repeat: no replay, mount never built;
     9. reduced motion: the poster still is sourced instead,
        the bands are NOT, NO flash element exists, prompt
        1.4s release;
    10. owner preview: ?preview=christmas forces the season for
        one load on any date — full sequence, the Thanksgiving
        + Halloween overlays step aside, and the cadence flag
        is neither read nor written; ?preview=thanksgiving /
        ?preview=halloween step aside; unknown values follow
        the natural gate.
   Exit 0 = all assertions pass; prints CHRISTMAS_LIVING_OK. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const engineJs = fs.readFileSync(path.join(ROOT, 'static', 'js', 'christmas-splash.js'), 'utf8');
const ctrlJs = fs.readFileSync(path.join(ROOT, 'static', 'js', 'home-christmas.js'), 'utf8');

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
  const christmas = el('div', 'sentinel-christmas'); christmas.id = 'sentinel-christmas';
  christmas.hidden = true;
  const mount = el('div', 'sentinel-christmas__mount'); mount.id = 'sentinel-christmas-mount';
  christmas.appendChild(mount);
  const tg = el('div', 'sentinel-thanksgiving'); tg.id = 'sentinel-thanksgiving';
  const hw = el('div', 'sentinel-halloween'); hw.id = 'sentinel-halloween';
  return { welcome, christmas, mount, tg, hw };
}

function makeWorld(fixedMs, reduced, seen, search, lang) {
  const T = buildTree();
  const byId = { 'sentinel-christmas': T.christmas, 'sentinel-christmas-mount': T.mount,
                 'sentinel-splash': T.welcome, 'sentinel-thanksgiving': T.tg,
                 'sentinel-halloween': T.hw };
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
  vm.runInContext(engineJs, sandbox, { filename: 'christmas-splash.js' });
  const engine = winStub.SentinelChristmasSplash;
  vm.runInContext(ctrlJs, sandbox, { filename: 'home-christmas.js' });
  return {
    ...T, storage, engine, documentElement, body,
    splashRoot: () => T.mount.querySelector('.xm-splash'),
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
  ['2026 Dec 23 (day before window)', D(2026, 11, 23), false],
  ['2026 Dec 24 (Christmas Eve)', D(2026, 11, 24), true],
  ['2026 Dec 25 (Christmas Day)', D(2026, 11, 25), true],
  ['2026 Dec 26 (day after)', D(2026, 11, 26), true],
  ['2026 Dec 27 (day after window)', D(2026, 11, 27), false],
  ['2025 Dec 24', D(2025, 11, 24), true],
  ['2025 Dec 25', D(2025, 11, 25), true],
  ['2025 Dec 26', D(2025, 11, 26), true],
  ['2027 Dec 24', D(2027, 11, 24), true],
  ['2027 Dec 27', D(2027, 11, 27), false],
  ['2026 Nov 26 (Thanksgiving — not ours)', D(2026, 10, 26), false],
  ['2026 Oct 31 (Halloween — not ours)', D(2026, 9, 31), false],
  ['2027 Jan 1 (New Year — not ours)', D(2027, 0, 1), false],
]) {
  const w = makeWorld(ms, false, false);
  check(`gate ${label}: ${inside ? 'IN window (scene builds)' : 'OUT (overlay removes itself)'}`,
        inside ? !!w.splashRoot() : w.christmas.detached === true);
  if (!inside) {
    check(`gate ${label}: welcome splash untouched`, w.welcome.detached === false);
    check(`gate ${label}: mount stays empty — nothing seasonal built`, w.mount.children.length === 0);
  }
}

/* 2. two-century disjointness sweep (engine gate vs the other
      seasonal rules, computed the way each surface computes them) */
{
  const w = makeWorld(D(2026, 11, 25), false, false);
  const inXm = w.engine.inWindow;
  const tgDay = y => { const dow = new Date(y, 10, 1).getDay(); return 1 + ((4 - dow + 7) % 7) + 21; };
  let overlap = 0, xmDays = 0;
  for (let y = 1900; y <= 2100; y++) {
    for (let m = 0; m < 12; m++) {
      for (let d = 1; d <= 31; d++) {
        const dt = new Date(y, m, d);
        if (dt.getMonth() !== m) continue;
        if (!inXm(dt)) continue;
        xmDays++;
        const hw = (m === 9 && d >= 30) || (m === 10 && d === 1);
        const tg = m === 10 && d >= tgDay(y) - 1 && d <= tgDay(y) + 1;
        const ny = (m === 11 && d >= 31) || (m === 0 && d <= 2);
        if (hw || tg || ny) overlap++;
      }
    }
  }
  check('sweep 1900–2100: Christmas window is exactly 3 days × 201 years', xmDays === 603);
  check('sweep 1900–2100: zero overlap with Halloween / Thanksgiving / New Year', overlap === 0);
}

/* 3. in-window full C3 sequence */
{
  const w = makeWorld(D(2026, 11, 25), false, false);
  check('in-window: overlay revealed', w.christmas.hidden === false && !w.christmas.detached);
  check('in-window: welcome splash removed for the season', w.welcome.detached === true);
  check('in-window: thanksgiving overlay removed (never stack)', w.tg.detached === true);
  check('in-window: halloween overlay removed (never stack)', w.hw.detached === true);
  check('in-window: splash-lock on the page while the scene plays',
        w.documentElement.classList.contains('splash-lock'));
  const bands = w.mount.querySelectorAll('.xm-band');
  check('scene: the three band plates are sourced from the christmas assets',
        bands.length === 3 && bands[0].src === '/assets/christmas/band-bg.webp' &&
        bands[1].src === '/assets/christmas/band-mid.webp' &&
        bands[2].src === '/assets/christmas/band-fg.webp');
  check('scene: poster NOT sourced in the full-motion path', !w.mount.querySelector('.xm-poster'));
  check('living: 14 hearth embers built', w.count('.xm-ember') === 14);
  check('living: window snow clipped to the panes (14 far + 10 mid flakes)',
        w.mount.querySelector('.xm-winsnow').querySelectorAll('.xm-flake').length === 24);
  const glows = w.mount.querySelectorAll('.xm-glow');
  check('living: 3 anchored glows (2 warm firelight + 1 soft tree wash)',
        glows.length === 3 && w.count('.xm-glow--warm') === 2 && w.count('.xm-glow--soft') === 1);
  check('living: the hearth glow flickers', w.count('.xm-flicker') === 1);
  const g = w.mount.querySelector('.xm-greet');
  const letters = g.children.filter(c => c._classes.has('xm-greet__ch'));
  check('greeting: 14 letter spans spell the greeting (DOM layer)',
        letters.map(s => s.textContent).join('') === 'MERRYCHRISTMAS');
  check('greeting: switched on', g.classList.contains('is-on'));
  const f = w.mount.querySelector('.xm-flash');
  const fimgs = f.querySelectorAll('img');
  check('flash: the three flash images carry the KEYED canonical logo',
        fimgs.length === 3 && fimgs.every(img => img.src === '/assets/christmas/logo-keyed.webp'));
  check('flash: not fired before its beat', !f.classList.contains('is-flash'));
  check('flash: the 4.5s flash timer fires', w.fire(4500));
  check('flash: is-flash applied by the timer alone', f.classList.contains('is-flash'));
  check('flash: the stage dim rides the same timer (xm-flash-on)',
        w.mount.querySelector('.xm-stage').classList.contains('xm-flash-on'));
  check('zero-interaction: 9.8s fade fires on timers alone',
        w.fire(9800) && w.splashRoot().classList.contains('xm-exit'));
  check('zero-interaction: engine removal completes hands-free', w.fire(820) && !w.splashRoot());
  check('cleanup: onDone removed the overlay + the splash-lock',
        w.christmas.detached === true && !w.documentElement.classList.contains('splash-lock'));
}
/* 4. hard release + watchdogs stand behind the fade */
{
  const w = makeWorld(D(2026, 11, 25), false, false);
  check('hard release: 10.6s engine timer armed', w.hasTimer(10600));
  check('watchdog: 12s timers armed (engine + controller)', w.hasTimer(12000));
  check('hard release: fires and clears the scene', w.fire(10600) && w.fire(60) && !w.splashRoot());
}
/* 5. session repeat */
{
  const w = makeWorld(D(2026, 11, 25), false, true);
  check('session repeat: overlay removed, no replay', w.christmas.detached === true);
  check('session repeat: mount never built', w.mount.children.length === 0);
}
/* 6. reduced motion */
{
  const w = makeWorld(D(2026, 11, 25), true, false);
  const root = w.splashRoot();
  check('reduced: scene root carries the still treatment', !!root && root.classList.contains('xm-reduced'));
  const poster = w.mount.querySelector('.xm-poster');
  check('reduced: the hearth poster is sourced as the still', !!poster && poster.src === '/assets/christmas/poster.jpg');
  check('reduced: bands never sourced', w.count('.xm-band') === 0);
  check('reduced: NO flash element exists', !w.mount.querySelector('.xm-flash'));
  check('reduced: no embers, no snow', w.count('.xm-ember') === 0 && w.count('.xm-flake') === 0);
  const g = w.mount.querySelector('.xm-greet');
  check('reduced: greeting present as the still line', !!g && g.children.length === 15);
  check('reduced: 1.4s fade fires', w.fire(1400) && root.classList.contains('xm-exit'));
  check('reduced: prompt removal + overlay cleanup', w.fire(820) && w.christmas.detached === true);
}
/* 7. owner preview */
{
  const w = makeWorld(D(2026, 10, 24), false, false, '?preview=christmas');
  check('preview: out-of-window date + ?preview=christmas shows the splash', !!w.splashRoot());
  check('preview: cadence flag is NOT written (a preview never suppresses the real showing)', w.storage.v === null);
  check('preview: welcome splash removed for the season', w.welcome.detached === true);
  check('preview: thanksgiving overlay steps aside (the seasons never stack)', w.tg.detached === true);
  check('preview: halloween overlay steps aside', w.hw.detached === true);
  check('preview: the scene runs (band plates sourced)', w.mount.querySelectorAll('.xm-band').length === 3);
  check('preview: release still timer-driven', w.fire(9800) && w.splashRoot().classList.contains('xm-exit'));
}
{
  const w = makeWorld(D(2026, 10, 24), false, true, '?preview=christmas');
  check('preview: an earlier real showing does NOT suppress the preview', !!w.splashRoot());
  check('preview: cadence flag left exactly as it was', w.storage.v === '1');
}
{
  const w = makeWorld(D(2026, 10, 26), false, false, '?preview=christmas');
  check("preview: on Thanksgiving's own day the preview still shows Christmas", !!w.splashRoot());
  check("preview: on Thanksgiving's day the thanksgiving overlay is the one that steps aside", w.tg.detached === true);
}
{
  const w = makeWorld(D(2026, 11, 25), false, false, '?preview=thanksgiving');
  check('preview=thanksgiving: christmas steps aside even inside its own window', w.christmas.detached === true);
  check('preview=thanksgiving: welcome splash untouched (the door belongs to Thanksgiving)', w.welcome.detached === false);
  check('preview=thanksgiving: mount never built', w.mount.children.length === 0);
}
{
  const w = makeWorld(D(2026, 11, 25), false, false, '?preview=halloween');
  check('preview=halloween: christmas steps aside even inside its own window', w.christmas.detached === true);
  check('preview=halloween: welcome splash untouched', w.welcome.detached === false);
}
{
  const w = makeWorld(D(2026, 11, 23), false, false, '?preview=bogus');
  check('preview=<unknown>: natural behavior — overlay removes itself out of window', w.christmas.detached === true);
  const w2 = makeWorld(D(2026, 11, 25), false, false, '?preview=bogus');
  check('preview=<unknown>: natural behavior — in-window load still shows', !!w2.splashRoot());
}
{
  const w = makeWorld(D(2026, 11, 25), false, false);
  check('natural in-window load still consumes the cadence flag exactly as designed', w.storage.v === '1');
}
/* 8. Spanish drop-in: the engine greeting follows the page lang */
{
  const w = makeWorld(D(2026, 11, 25), false, false, '', 'es');
  const g = w.mount.querySelector('.xm-greet');
  const letters = g.children.filter(c => c._classes.has('xm-greet__ch'));
  check('es: with an es page lang the greeting spells FELIZ NAVIDAD',
        letters.map(s => s.textContent).join('') === 'FELIZNAVIDAD');
}

console.log(failures === 0 ? 'CHRISTMAS_LIVING_OK' : 'CHRISTMAS_LIVING_FAILED');
process.exit(failures === 0 ? 0 : 1);
