/* ICON-MORPH-2026-11-07 — M-18 icon state-morphs, SITE lane.
   (a) Play/pause morph for the Sentinel News Audio Cyber Brief
   player (/sentinel-news): the button rendered beside each
   episode's native <audio> element drives that element's real
   playback state and mirrors its play/pause/ended events, so
   the morphing icon (CSS in motion.css, 300 ms) always shows
   the true state — including when the visitor uses the native
   controls, which stay in place for seek and volume. Aria
   semantics are the state change itself (aria-pressed +
   Play:/Pause: label); the morph is decoration on it, and
   under prefers-reduced-motion the CSS collapses the morph
   to an instant swap. No other M-18 sub-pattern has a genuine
   control on the public site (honest-fit record:
   ICON-MORPH-PROGRAM-2026-11-07/LANE-B-SITE.md). */
(function () {
  function wire(btn) {
    var wrap = btn.closest('.m18-episode');
    var audio = wrap ? wrap.querySelector('audio') : null;
    if (!audio) return;
    var label = btn.querySelector('.m18-pp-label');
    var title = (btn.getAttribute('aria-label') || '')
      .replace(/^(Play|Pause):\s*/, '');
    function render() {
      var playing = !audio.paused && !audio.ended;
      btn.classList.toggle('is-playing', playing);
      btn.setAttribute('aria-pressed', playing ? 'true' : 'false');
      btn.setAttribute('aria-label',
        (playing ? 'Pause: ' : 'Play: ') + title);
      if (label) label.textContent = playing ? 'Pause' : 'Play';
    }
    btn.addEventListener('click', function () {
      if (audio.paused || audio.ended) {
        var p = audio.play();
        if (p && p.catch) p.catch(function () { render(); });
      } else {
        audio.pause();
      }
    });
    ['play', 'pause', 'ended'].forEach(function (ev) {
      audio.addEventListener(ev, render);
    });
    render();
  }
  function init() {
    Array.prototype.forEach.call(
      document.querySelectorAll('[data-m18-playpause]'), wire);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else { init(); }
})();
