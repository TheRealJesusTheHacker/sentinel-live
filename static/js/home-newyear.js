/* Sentinel Live — New Year splash controller (owner order
   2026-11-25; creative N4B "Champagne Watch, Enhanced", picked
   by the owner 2026-11-25 from the four rendered New Year
   directions as N4 and then enhanced at his order — "make it
   better and more new years themed" — and approved AS SHOWN
   2026-11-25, WITH its labeled off-palette exception: a
   restrained champagne gold confined to the bottle foil and
   glasses in the art, the DOM glow/flare/cork/bubbles anchored
   to them, and firework accents — everything else black /
   emerald / white; the warm-windows widening was offered and
   NOT chosen, so the far-city party windows stay emerald and
   white).

   Seasonal front door for the public homepage. New Year is a
   FIXED turn of the year, so the window is a direct calendar
   test computed at runtime from the visitor's clock: December
   31 – January 2 (the day before / day of / day after New
   Year's Day, mirroring the Thanksgiving 3-day pattern) — no
   hardcoded years, no network. The window is disjoint from
   Halloween's (Oct 30 – Nov 1), Thanksgiving's (Nov 21–29 in
   every year) and Christmas's (Dec 24–26) by construction:
   Dec 26 < Dec 31 and Jan 2 < every other season's earliest
   day; the two-century sweep is pinned in the tests.

   This script loads BEFORE home-christmas.js,
   home-thanksgiving.js and home-halloween.js: New Year is
   checked first. Inside the window the seasonal splash
   replaces the welcome splash (the welcome, Christmas,
   Thanksgiving and Halloween elements are removed before
   their controllers can run) and shows once per browser
   session. Outside the window this script removes its own
   overlay and steps aside completely, so the Christmas /
   Thanksgiving / Halloween / welcome controllers run exactly
   as before. The scene itself is built by the shared New Year
   engine (static/js/newyear-splash.js) into the dormant mount
   below — the mount ships EMPTY, so out-of-window the page
   downloads nothing seasonal and the dormant markup carries
   no logo src= (the welcome splash's logo pins are untouched).

   THE N4B SCENE: a snow-covered rooftop at midnight — the
   lone watchman leaning on the parapet over a whole city
   glowing emerald below, a full moon high, and on a crate
   beside him a champagne bottle and two filled glasses
   waiting for the hour — the approved art as three parallax
   band plates under a slow push-in, with the engine's DOM
   living layer (three-class snowfall, moon halo, searchlight
   sweeps, party-window twinkles, confetti motes, ambient
   fireworks). THE MIDNIGHT STRUCTURE rides on top: "2026"
   rests ghosted in the sky from the open; at 6.6s it
   glitch-slices out and "2027" punches in grand in emerald
   light, holds, and dissolves; a clock-strike pulse rolls
   rings out over the skyline; an eight-burst choreographed
   finale volley (build — crescendo — falloff) fires with the
   city glow swelling beneath it; and the toast beat lands at
   the strike — the gold glow on the bottle and glasses flares
   warm, a cork-pop sparkle fans off the neck, bubbles shimmer
   up both glasses. The watchman never moves: celebration kept
   on duty. THE TWO OWNER-LOCKED BEATS frame it:
   1. THE SENTINEL LOGO FLASH — FRONT AND CENTER at 4.5s: the
      full lockup lands big and centered, bloomed, ringed, and
      shimmer-swept over the dimmed scene. The flash artwork
      is the canonical logo (sha256 a4465126…) with its black
      ground luminance-keyed to alpha offline — the same
      keying mix-blend:screen performs, baked into the asset,
      so the flash can never render as a pasted rectangle.
   2. "HAPPY NEW YEAR" — CENTER BOTTOM: a DOM greeting that
      builds letter by letter from 7.25s (45ms stagger),
      landing as the finale resolves. The greeting is a locale
      string in the engine ("HAPPY NEW YEAR" / "FELIZ AÑO
      NUEVO"), selected from this page's own lang attribute;
      the Spanish homepage carries no splash wiring today, so
      the drop-in is armed but dormant there.

   TIMING follows the approved v4 family: flash 4.5s, greeting
   from 7.25s, fade 9.8s, hard release 10.6s, watchdog 12s.
   Skippable on any pointer or key input; release is
   timer-driven with zero interaction required; hard fallbacks
   guarantee no visitor is ever blocked; with JavaScript
   unavailable the mount simply stays empty and hidden.

   OWNER PREVIEW (2026-11-25, same semantics as the
   Thanksgiving / Christmas add-ons): ?preview=newyear forces
   this season for THIS page load only, so the owner can see
   the real shipped splash on demand, on any date. It is a
   pure per-load read of the URL: it sets nothing, stores
   nothing, and consumes nothing — the once-per-session flag
   is neither read nor written on a preview load, so a preview
   can neither suppress nor be suppressed by the real
   in-window showing. ?preview=christmas, ?preview=
   thanksgiving and ?preview=halloween hand the front door to
   those controllers instead (this layer steps aside). Any
   other value (or no parameter) leaves this controller on its
   natural behavior, unchanged. */
(function(){
  var overlay=document.getElementById('sentinel-newyear');
  if(!overlay)return;
  var mount=document.getElementById('sentinel-newyear-mount');
  if(!mount||!window.SentinelNewYearSplash){overlay.remove();return;}

  /* The gate: the turn of the year is a FIXED date (January
     1); the window mirrors the Thanksgiving 3-day pattern —
     the day before (Dec 31), the day of, the day after —
     visitor-local. */
  function newYearInWindow(d){
    return (d.getMonth()===11&&d.getDate()===31)||(d.getMonth()===0&&d.getDate()>=1&&d.getDate()<=2);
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
  var previewForced=(preview==='newyear');
  if(preview==='christmas'||preview==='thanksgiving'||preview==='halloween'){overlay.remove();return;}

  /* The natural gate, exactly as designed: out of window the
     overlay removes itself and steps aside. A preview load
     skips the gate for this load only. */
  if(!previewForced){
    if(!newYearInWindow(new Date())){overlay.remove();return;}
  }

  /* In the window, the seasonal splash takes the front door:
     the welcome splash steps aside for the season, and the
     Christmas + Thanksgiving + Halloween overlays are removed
     too, so their controllers (loaded next) find no element
     and return — the seasons never stack. In the natural
     window those layers would remove themselves anyway
     (disjoint windows); under a New Year preview inside
     another season's window this removal is what hands the
     door over. */
  var welcome=document.getElementById('sentinel-splash');
  if(welcome)welcome.remove();
  var xmOverlay=document.getElementById('sentinel-christmas');
  if(xmOverlay)xmOverlay.remove();
  var tgOverlay=document.getElementById('sentinel-thanksgiving');
  if(tgOverlay)tgOverlay.remove();
  var hwOverlay=document.getElementById('sentinel-halloween');
  if(hwOverlay)hwOverlay.remove();

  var storageKey='sentinel-splash-newyear-v1';
  var alreadySeen=false;
  /* A preview load neither reads nor writes the cadence flag:
     it must not suppress the real showing later in the
     session, and an earlier real showing must not suppress
     the preview. */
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

  /* The N4B direction's engine configuration, exactly as the
     owner previewed and approved it (seed, moon halo, the
     champagne anchor glow + the soft city wash, the two
     ambient bursts, three-class snowfall, the year turn, the
     searchlight beams, the party-window clusters, the
     confetti motes, the eight-burst finale, the city pulse,
     the clock strike, and the toast). */
  var lang='en';
  try{
    lang=((root.getAttribute('lang')||'en').slice(0,2)==='es')?'es':'en';
  }catch(e){}
  var cfg={
    assets:'/assets/newyear/',
    lang:lang,
    seed:20270103,
    moon:{x:74,y:12,size:20},
    glows:[
      {x:26,y:78,size:30,cls:'gold',flicker:true},
      {x:50,y:52,size:70,cls:'soft'}
    ],
    fireworks:[
      {x:14,y:40,r:60,cls:'gold',delay:1.8},
      {x:87,y:38,r:70,delay:3.9}
    ],
    snow:{far:22,mid:16,near:7},
    yearTurn:true,
    beams:[
      {x:24,y:56,tilt:-30,dur:10.5},
      {x:76,y:54,tilt:-30,dur:12,flip:true}
    ],
    citylights:[
      {x:16,y:60,w:16,h:7,n:8},
      {x:55,y:64,w:22,h:8,n:10},
      {x:84,y:59,w:14,h:6,n:7}
    ],
    confetti:{n:15,top:33,band:22},
    finale:[
      {x:30,y:30,r:70,at:6.78},
      {x:64,y:24,r:82,cls:'white',at:6.98},
      {x:46,y:35,r:98,cls:'gold',at:7.18,sparks:22},
      {x:77,y:33,r:86,at:7.34},
      {x:52,y:19,r:118,cls:'white',at:7.5,sparks:24},
      {x:21,y:21,r:74,at:7.66},
      {x:85,y:25,r:54,cls:'white',at:8.15},
      {x:37,y:27,r:50,at:8.55}
    ],
    cityPulse:true,
    strike:{x:55,y:47},
    toast:{x:26,y:78,size:30,corkX:19.4,corkY:56.5,glasses:[20.8,24.1],bubbleTop:74.5},
    onDone:function(){
      unlock();
      overlay.remove();
    }
  };
  try{
    window.SentinelNewYearSplash.build(mount,cfg);
  }catch(e){
    unlock();
    overlay.remove();
  }
})();

/* Last-resort splash watchdog: this separate timer still runs
   if the entry controller above is interrupted after revealing
   the overlay. */
window.setTimeout(function(){
  var overlay=document.getElementById('sentinel-newyear');
  if(overlay&&!overlay.hidden){
    document.documentElement.classList.remove('splash-lock');
    if(document.body)document.body.classList.remove('splash-lock');
    overlay.remove();
  }
},12000);
