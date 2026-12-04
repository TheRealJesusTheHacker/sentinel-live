/* Sentinel Live — Christmas splash controller (owner order
   2026-11-25; creative C3 "Hearth & Tree", picked by the owner
   2026-11-25 from four rendered directions, WITH its labeled
   off-palette exception: a restrained amber confined to the
   fireplace, its reflection, and the flicker/ember layer —
   everything else black / emerald / white).

   Seasonal front door for the public homepage. Christmas is a
   FIXED date, so the window is a direct calendar test computed
   at runtime from the visitor's clock: December 24–26 (the day
   before / day of / day after Christmas Day, mirroring the
   Thanksgiving 3-day pattern) — no hardcoded years, no network.
   The window is disjoint from Halloween's (Oct 30 – Nov 1) and
   Thanksgiving's (Nov 21–29 in every year, two-century sweep in
   the Thanksgiving record) by construction: Dec 24 > Nov 29,
   always.

   This script loads BEFORE home-thanksgiving.js and
   home-halloween.js: Christmas is checked first. Inside the
   window the seasonal splash replaces the welcome splash (the
   welcome, Thanksgiving and Halloween elements are removed
   before their controllers can run) and shows once per browser
   session. Outside the window this script removes its own
   overlay and steps aside completely, so the Thanksgiving /
   Halloween / welcome controllers run exactly as before. The
   scene itself is built by the shared Christmas engine
   (static/js/christmas-splash.js) into the dormant mount below
   — the mount ships EMPTY, so out-of-window the page downloads
   nothing seasonal and the dormant markup carries no logo src=
   (the welcome splash's logo pins are untouched).

   THE C3 SCENE: a dark stone hearth with a real fire, a tall
   tree lit strictly in emerald and white, candles and garland
   on the mantel, snow falling outside the frosted window
   (clipped to the panes) — the approved art as three parallax
   band plates under a slow push-in, with the engine's DOM
   living layer (hearth glow flicker, rising embers, candle
   halo, window snow). THE TWO OWNER-LOCKED BEATS ride on top:
   1. THE SENTINEL LOGO FLASH — FRONT AND CENTER at 4.5s: the
      full lockup lands big and centered, bloomed, ringed, and
      shimmer-swept over the dimmed scene. The flash artwork is
      the canonical logo (sha256 a4465126…) with its black
      ground luminance-keyed to alpha offline — the same keying
      mix-blend:screen performs, baked into the asset, so the
      flash can never render as a pasted rectangle.
   2. "MERRY CHRISTMAS" — CENTER BOTTOM: a DOM greeting that
      builds letter by letter from 7.25s (45ms stagger). The
      greeting is a locale string in the engine ("MERRY
      CHRISTMAS" / "FELIZ NAVIDAD"), selected from this page's
      own lang attribute; the Spanish homepage carries no splash
      wiring today, so the drop-in is armed but dormant there.

   TIMING follows the approved v4 family: flash 4.5s, greeting
   from 7.25s, fade 9.8s, hard release 10.6s, watchdog 12s.
   Skippable on any pointer or key input; release is
   timer-driven with zero interaction required; hard fallbacks
   guarantee no visitor is ever blocked; with JavaScript
   unavailable the mount simply stays empty and hidden.

   OWNER PREVIEW (2026-11-25, same semantics as the
   Thanksgiving add-on): ?preview=christmas forces this season
   for THIS page load only, so the owner can see the real
   shipped splash on demand, on any date. It is a pure per-load
   read of the URL: it sets nothing, stores nothing, and
   consumes nothing — the once-per-session flag is neither read
   nor written on a preview load, so a preview can neither
   suppress nor be suppressed by the real in-window showing.
   ?preview=thanksgiving and ?preview=halloween hand the front
   door to those controllers instead (this layer steps aside).
   Any other value (or no parameter) leaves this controller on
   its natural behavior, unchanged. */
(function(){
  var overlay=document.getElementById('sentinel-christmas');
  if(!overlay)return;
  var mount=document.getElementById('sentinel-christmas-mount');
  if(!mount||!window.SentinelChristmasSplash){overlay.remove();return;}

  /* The gate: Christmas Day is a FIXED date (December 25); the
     window mirrors the Thanksgiving 3-day pattern — the day
     before, the day of, the day after — visitor-local. */
  function christmasInWindow(d){
    return d.getMonth()===11&&d.getDate()>=24&&d.getDate()<=26;
  }

  /* The owner preview parameter, read once per load (see the
     header). Guarded: any environment without a readable URL
     simply has no preview. */
  function previewSeason(){
    try{
      var s=(window.location&&window.location.search)||'';
      var m=/[?&]preview=([^&#]*)/.exec(s);
      return m?m[1]:null;
    }catch(e){return null;}
  }
  var preview=previewSeason();
  var previewForced=(preview==='christmas');
  if(preview==='thanksgiving'||preview==='halloween'){overlay.remove();return;}

  /* The natural gate, exactly as designed: out of window the
     overlay removes itself and steps aside. A preview load
     skips the gate for this load only. */
  if(!previewForced){
    if(!christmasInWindow(new Date())){overlay.remove();return;}
  }

  /* In the window, the seasonal splash takes the front door:
     the welcome splash steps aside for the season, and the
     Thanksgiving + Halloween overlays are removed too, so
     their controllers (loaded next) find no element and
     return — the seasons never stack. In the natural window
     those layers would remove themselves anyway (disjoint
     windows); under a Christmas preview inside another
     season's window this removal is what hands the door over. */
  var welcome=document.getElementById('sentinel-splash');
  if(welcome)welcome.remove();
  var tgOverlay=document.getElementById('sentinel-thanksgiving');
  if(tgOverlay)tgOverlay.remove();
  var hwOverlay=document.getElementById('sentinel-halloween');
  if(hwOverlay)hwOverlay.remove();

  var storageKey='sentinel-splash-christmas-v1';
  var alreadySeen=false;
  /* A preview load neither reads nor writes the cadence flag: it
     must not suppress the real showing later in the session, and
     an earlier real showing must not suppress the preview. */
  if(!previewForced){
    try{
      alreadySeen=window.sessionStorage.getItem(storageKey)==='1';
      if(!alreadySeen)window.sessionStorage.setItem(storageKey,'1');
    }catch(e){}
  }
  if(alreadySeen){overlay.remove();return;}

  var root=document.documentElement;
  var body=document.body;
  overlay.hidden=false;
  root.classList.add('splash-lock');
  if(body)body.classList.add('splash-lock');

  function unlock(){
    root.classList.remove('splash-lock');
    if(body)body.classList.remove('splash-lock');
  }

  /* The C3 direction's engine configuration, exactly as the
     owner previewed it (seed, anchored glows, hearth embers,
     window snow clipped to the panes). */
  var lang='en';
  try{
    lang=((root.getAttribute('lang')||'en').slice(0,2)==='es')?'es':'en';
  }catch(e){}
  var cfg={
    assets:'/assets/christmas/',
    lang:lang,
    seed:20261227,
    glows:[
      {x:28.4,y:68.5,size:30,cls:'warm',flicker:true},
      {x:26,y:25,size:36,cls:'warm'},
      {x:63,y:44,size:42,cls:'soft'}
    ],
    embers:{x:28.4,y:66,n:14},
    winsnow:'inset(0% 6% 21% 56%)',
    onDone:function(){
      unlock();
      overlay.remove();
    }
  };
  try{
    window.SentinelChristmasSplash.build(mount,cfg);
  }catch(e){
    unlock();
    overlay.remove();
  }
})();

/* Last-resort splash watchdog: this separate timer still runs if
   the entry controller above is interrupted after revealing the
   overlay. */
window.setTimeout(function(){
  var overlay=document.getElementById('sentinel-christmas');
  if(overlay&&!overlay.hidden){
    document.documentElement.classList.remove('splash-lock');
    if(document.body)document.body.classList.remove('splash-lock');
    overlay.remove();
  }
},12000);
