/* SWEEP9 (S6A-H1) rehearsal: runs static/js/defcon.js in a vm
   sandbox with stubbed document/fetch and proves the F-M1 stale
   presentation survives the JS data path — a payload whose stale
   field is true renders "last computed … — treat as out of date"
   in the band, the board levels and the panels; a fresh payload
   renders the standing "updated …" stamp and no stale wording. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SRC = fs.readFileSync(
  path.join(__dirname, '..', 'static', 'js', 'defcon.js'), 'utf8');

function isoAgo(ms) { return new Date(Date.now() - ms).toISOString(); }

function payloads(stale) {
  const at = isoAgo(stale ? 3 * 3600 * 1000 : 5 * 60 * 1000);
  const cyber = {
    defcon: 4, name: 'GUARDED', score: 3, stale: stale,
    computed_at: at,
    parts: { kev_points: 1, news_points: 1, feed_points: 1 },
    inputs: { kev_added_7d: 9, news_threat_watch_7d: 20,
              news_patch_alert_7d: 5, dshield_sources_today: 190000 },
    history: []
  };
  const geo = {
    defcon: 4, name: 'GUARDED', pressure: 3, stale: stale,
    computed_at: at,
    families: { A: 1, B: 1, C: 0, D: 1, E: null }, elevated: [],
    inputs: { counts: { A: 1, B: 1, C: 0 }, gdelt: 'unavailable',
              clock_seconds: 100, clock_source: 'last-known' },
    clock_seconds: 100, clock_source: 'last-known',
    gdelt: 'unavailable', history: [], changes: []
  };
  return { cyber, geo };
}

function runScenario(stale) {
  const els = {};
  const { cyber, geo } = payloads(stale);
  const sandbox = {
    console,
    document: {
      getElementById(id) {
        if (!els[id]) els[id] = { innerHTML: '', textContent: '' };
        return els[id];
      }
    },
    fetch(url) {
      const body = url.indexOf('cyber') !== -1 ? cyber : geo;
      return Promise.resolve({ json: () => Promise.resolve(body) });
    }
  };
  vm.runInNewContext(SRC, sandbox, { filename: 'defcon.js' });
  return new Promise((resolve) => setTimeout(() => resolve(els), 30));
}

function assert(cond, msg) {
  if (!cond) { console.error('FAIL: ' + msg); process.exit(1); }
}

(async () => {
  const staleEls = await runScenario(true);
  const band = staleEls['tl-band'].innerHTML;
  assert(band.indexOf('last computed') !== -1,
    'stale band carries "last computed"');
  assert(band.indexOf('treat as out of date') !== -1,
    'stale band carries the out-of-date wording');
  assert(band.indexOf('updated') === -1,
    'stale band never says "updated"');
  for (const id of ['dc-cyber-level', 'cyber-panel-level',
                    'dc-geo-level', 'geo-panel-level']) {
    assert(staleEls[id].innerHTML.indexOf('treat as out of date') !== -1,
      'stale ' + id + ' carries the out-of-date wording');
    assert(staleEls[id].innerHTML.indexOf('updated') === -1,
      'stale ' + id + ' never says "updated"');
  }
  const freshEls = await runScenario(false);
  const fband = freshEls['tl-band'].innerHTML;
  assert(fband.indexOf('updated') !== -1,
    'fresh band keeps the "updated" stamp');
  assert(fband.indexOf('treat as out of date') === -1,
    'fresh band has no stale wording');
  assert(freshEls['dc-cyber-level'].innerHTML.indexOf('updated') !== -1,
    'fresh board level keeps the "updated" stamp');
  console.log('defcon stale rehearsal: PASS');
})();
