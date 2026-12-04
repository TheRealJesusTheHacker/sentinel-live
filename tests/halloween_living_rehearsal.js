#!/usr/bin/env node
/* HALLOWEEN LIVING (2026-10-31): DOM rehearsal for the public
   homepage's Halloween controller. Executes the REAL
   static/js/home-halloween.js against a stub DOM whose overlay tree
   mirrors site/index.html's shipped markup (ambient layers, card,
   greeting slot, skip line), with a fixture clock and recording
   timers, and proves:
     1. out-of-window: the overlay removes itself, the welcome splash
        is untouched, the video is never sourced;
     2. in-window: the video's muted state is set as a PROPERTY (what
        mobile autoplay policy reads), the source is assigned, and a
        `playing` video cancels the greeting fallback;
     3. in-window with a stalled/blocked video: the DOM greeting
        animates in below the card at 1.1s (15 spans, letters spell
        the greeting), as a stage sibling AFTER the card;
     4. release is zero-interaction: the 6.4s fade and removal fire on
        timers alone;
     5. session repeat: no replay, video never sourced;
     6. reduced motion: no video source, the greeting shows as a
        still line, prompt 1.4s release.
   Exit 0 = all assertions pass; prints HALLOWEEN_LIVING_OK. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const ctrlJs = fs.readFileSync(path.join(ROOT, 'static', 'js', 'home-halloween.js'), 'utf8');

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
}

/* Build the overlay tree exactly as site/index.html ships it. */
function buildOverlay() {
  const overlay = new El('div');
  overlay.id = 'sentinel-halloween';
  overlay.className = 'sentinel-halloween';
  overlay.hidden = true;
  for (const cls of ['hw-base', 'hw-moon', 'hw-fog hw-fog--a', 'hw-fog hw-fog--b']) {
    const d = new El('div'); d.className = cls; overlay.appendChild(d);
  }
  const embers = new El('div'); embers.className = 'hw-embers';
  for (let i = 0; i < 12; i++) { const s = new El('span'); s.className = 'hw-ember'; embers.appendChild(s); }
  overlay.appendChild(embers);
  const stage = new El('div'); stage.className = 'sentinel-halloween__stage';
  const card = new El('div'); card.className = 'hw-card';
  const video = new El('video');
  video.className = 'sentinel-halloween__video';
  video.setAttribute('data-src', '/assets/halloween-night-watch.mp4');
  video.setAttribute('data-poster', '/assets/halloween-night-watch-poster.jpg');
  video.setAttribute('muted', ''); video.setAttribute('playsinline', '');
  video.setAttribute('autoplay', ''); video.setAttribute('loop', '');
  video.play = () => ({ catch() { return this; } });
  video.pause = () => {};
  card.appendChild(video);
  const greet = new El('p'); greet.className = 'hw-greet';
  const skip = new El('p'); skip.className = 'sentinel-halloween__skip';
  stage.appendChild(card); stage.appendChild(greet); stage.appendChild(skip);
  overlay.appendChild(stage);
  return overlay;
}

function makeWorld(fixedMs, reduced, seen, search) {
  const overlay = buildOverlay();
  const welcome = new El('div'); welcome.id = 'sentinel-splash';
  const byId = { 'sentinel-halloween': overlay, 'sentinel-splash': welcome };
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
      getElementById: id => { const el = byId[id]; return el && !el.detached ? el : null; },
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
  vm.runInContext(ctrlJs, sandbox, { filename: 'home-halloween.js' });
  return {
    overlay, welcome, storage,
    video: () => overlay.querySelector('video'),
    greet: () => overlay.querySelector('.hw-greet'),
    fire: delay => {
      for (const [id, t] of [...timers.entries()]) {
        if (t.delay === delay) { timers.delete(id); t.fn(); return true; }
      }
      return false;
    },
  };
}
const D = (y, m, d) => new Date(y, m, d, 12, 0, 0).getTime();

/* 1. out-of-window */
{
  const w = makeWorld(D(2026, 10, 2), false, false);
  check('out-of-window Nov 2: overlay removes itself', w.overlay.detached === true);
  check('out-of-window Nov 2: welcome splash untouched', w.welcome.detached === false);
  check('out-of-window Nov 2: video never sourced', !w.video().src);
}
/* 2. in-window, video plays */
{
  const w = makeWorld(D(2026, 9, 31), false, false);
  const v = w.video();
  check('in-window: overlay revealed', w.overlay.hidden === false && !w.overlay.detached);
  check('in-window: welcome splash removed for the season', w.welcome.detached === true);
  check('in-window: muted set as a PROPERTY', v.muted === true && v.defaultMuted === true);
  check('in-window: canonical source assigned', v.src === '/assets/halloween-night-watch.mp4');
  check('in-window: poster set as backdrop', v.poster === '/assets/halloween-night-watch-poster.jpg');
  v.dispatch('playing');
  check('in-window: playing cancels the greeting fallback timer', w.fire(1100) === false);
  check('in-window: DOM greeting stays unbuilt while the video plays', w.greet().children.length === 0);
  check('zero-interaction: 6.4s fade fires on timers alone', w.fire(6400) && w.overlay.classList.contains('is-exiting'));
  check('zero-interaction: removal completes hands-free', w.fire(450) && w.overlay.detached === true);
}
/* 3. in-window, video stalls -> greeting fallback + geometry */
{
  const w = makeWorld(D(2026, 9, 31), false, false);
  check('fallback: 1.1s fallback timer fires', w.fire(1100));
  const g = w.greet();
  check('fallback: greeting built with 15 spans', g.children.length === 15);
  check('fallback: greeting switched on', g.classList.contains('is-on'));
  const letters = g.children.filter(c => c._classes.has('hw-greet__ch'));
  check('fallback: letters spell the greeting', letters.map(s => s.textContent).join('') === 'HAPPYHALLOWEEN');
  const stage = g.parent;
  const card = stage.children.find(c => c._classes.has('hw-card'));
  check('geometry: greeting is a stage sibling AFTER the card (clear space below, never over the art/name)',
        !!card && stage.children.indexOf(g) > stage.children.indexOf(card));
}
/* 5. session repeat */
{
  const w = makeWorld(D(2026, 9, 31), false, true);
  check('session repeat: overlay removed, no replay', w.overlay.detached === true);
  check('session repeat: video never sourced', !w.video().src);
}
/* 6. reduced motion */
{
  const w = makeWorld(D(2026, 9, 31), true, false);
  const v = w.video();
  check('reduced: video never sourced', !v.src);
  check('reduced: poster set', v.poster === '/assets/halloween-night-watch-poster.jpg');
  const g = w.greet();
  check('reduced: greeting shows as a still line', g.classList.contains('hw-greet--still') && g.children.length === 15);
  check('reduced: 1.4s fade fires', w.fire(1400) && w.overlay.classList.contains('is-exiting'));
  check('reduced: prompt removal', w.fire(90) && w.overlay.detached === true);
}
/* 7. owner preview (2026-11-01 add-on): ?preview=halloween forces
   the season for one load on any date; the cadence flag is
   neither read nor written; ?preview=thanksgiving steps aside. */
{
  const w = makeWorld(D(2026, 11, 25), false, false, '?preview=halloween');
  check('preview: out-of-window date + ?preview=halloween shows the splash', w.overlay.hidden === false && !w.overlay.detached);
  check('preview: the video is sourced (the real sequence runs)', w.video().src === '/assets/halloween-night-watch.mp4');
  check('preview: cadence flag is NOT written (a preview never suppresses the real showing)', w.storage.v === null);
  check('preview: welcome splash removed for the season', w.welcome.detached === true);
}
{
  const w = makeWorld(D(2026, 11, 25), false, true, '?preview=halloween');
  check('preview: an earlier real showing does NOT suppress the preview', w.overlay.hidden === false && !w.overlay.detached);
  check('preview: cadence flag left exactly as it was', w.storage.v === '1');
}
{
  const w = makeWorld(D(2026, 9, 31), false, false, '?preview=thanksgiving');
  check('preview=thanksgiving: halloween steps aside even inside its own window', w.overlay.detached === true);
  check('preview=thanksgiving: welcome splash untouched (the door belongs to Thanksgiving)', w.welcome.detached === false);
  check('preview=thanksgiving: video never sourced', !w.video().src);
}
{
  const w = makeWorld(D(2026, 9, 31), false, false);
  check('natural in-window load still consumes the cadence flag exactly as before', w.storage.v === '1');
}

console.log(failures === 0 ? 'HALLOWEEN_LIVING_OK' : 'HALLOWEEN_LIVING_FAILED');
process.exit(failures === 0 ? 0 : 1);
