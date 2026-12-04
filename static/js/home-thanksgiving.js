/* Sentinel Live — Thanksgiving splash controller (owner order
   2026-11-01; V4 creative approved 2026-11-01, "Perfect").

   Seasonal front door for the public homepage. The window is a
   FLOATING holiday, computed at runtime from the visitor's clock:
   Thanksgiving is the FOURTH THURSDAY OF NOVEMBER (US), and the
   splash plays Wednesday through Friday of that week, every year —
   no hardcoded dates, no network. (The window can never collide
   with Halloween's Oct 30 – Nov 1: the earliest possible
   Thanksgiving Wednesday is November 21.)

   Inside the window the seasonal splash replaces the welcome splash
   (the welcome element is removed before it can run) and shows once
   per browser session. Outside the window this script removes its
   own overlay and steps aside completely, so home-splash.js runs
   the normal welcome splash exactly as before. This script loads
   BEFORE home-halloween.js: whichever season's window is open
   claims the front door first; the two windows are disjoint by
   construction. Skippable on any pointer or key input; release is
   timer-driven with zero interaction required; hard fallbacks
   guarantee no visitor is ever blocked; with JavaScript unavailable
   the overlay simply stays hidden.

   THE V4 SCENE (no video — the rejected T-N1 AI video is gone):
   the owner-approved feast-hero art as three parallax band plates
   under a slow push-in that tracks the approved composite's camera,
   with layered DOM/CSS living animation alive in every region from
   first paint: an exposure ramp, fire-flicker glow with embers and
   curling smoke, six candle flames on the table, steam off the
   dishes, leaves falling in three depth classes, fireflies,
   moon-glow shimmer, ridge-mist drift. Anchored effects sit inside
   wrappers that share their band's push transform, so they track
   the painting.

   THE TWO OWNER-LOCKED BEATS:
   1. THE SENTINEL LOGO FLASH — FRONT AND CENTER at ~4.5s: the full
      Sentinel Safeguard LLC lockup (the canonical logo asset) lands
      big and centered — glitch sear, bloom, twin shockwave rings,
      scale punch, shimmer hold — over the scene dimmed behind it,
      then dissolves into light. Screen-blended, never a paste.
   2. "HAPPY THANKSGIVING" — CENTER BOTTOM: a DOM greeting (the art
      carries no baked-in text) that builds letter by letter into
      the scene's bottom-center band from ~7.25s, gold serif on a
      soft scrim, and holds through the calm end beat.

   TIMING follows the approved composite (a recorded change from
   the v1 family): flash 4.5s, greeting from 7.25s, fade 9.8s,
   hard release 10.6s, watchdog 12s. Reduced motion: the feast
   plate as a still + the static greeting, NO flash, released
   promptly (1.4s / 2.1s).

   OWNER PREVIEW (2026-11-01 add-on): ?preview=thanksgiving forces
   this season for THIS page load only, so the owner can see the
   real shipped splash on demand, on any date. It is a pure
   per-load read of the URL: it sets nothing, stores nothing, and
   consumes nothing — the once-per-session flag is neither read
   nor written on a preview load, so a preview can neither
   suppress nor be suppressed by the real in-window showing.
   ?preview=halloween hands the front door to the Halloween
   controller instead. Any other value (or no parameter) leaves
   this controller on its natural behavior, unchanged. */
(function(){
  var overlay=document.getElementById('sentinel-thanksgiving');
  if(!overlay)return;

  /* Thanksgiving Day (US) = the fourth Thursday of November.
     Nov 1's weekday (0=Sunday..6=Saturday; Thursday=4) gives the
     first Thursday; +21 days lands the fourth. The play window is
     that Thursday -1 .. +1 (Wednesday–Friday), visitor-local. */
  function thanksgivingDay(year){
    var dow=new Date(year,10,1).getDay();
    var firstThursday=1+((4-dow+7)%7);
    return firstThursday+21;
  }
  function thanksgivingInWindow(d){
    if(d.getMonth()!==10)return false;
    var t=thanksgivingDay(d.getFullYear());
    var day=d.getDate();
    return day>=t-1&&day<=t+1;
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
  var previewForced=(preview==='thanksgiving');
  if(preview==='halloween'){overlay.remove();return;}

  /* The natural gate, exactly as shipped: out of window the
     overlay removes itself and steps aside. A preview load skips
     the gate for this load only. */
  if(!previewForced){
    if(!thanksgivingInWindow(new Date())){overlay.remove();return;}
  }

  /* In the window, the seasonal splash takes the front door: the
     welcome splash steps aside for the season. */
  var welcome=document.getElementById('sentinel-splash');
  if(welcome)welcome.remove();

  /* Preview loads only: the Halloween overlay steps aside too, so
     its controller (loaded next) finds no element and returns —
     the two seasons never stack. In the natural window this never
     fires: Halloween removes its own overlay when out of window. */
  if(previewForced){
    var hwOverlay=document.getElementById('sentinel-halloween');
    if(hwOverlay)hwOverlay.remove();
  }

  var storageKey='sentinel-splash-thanksgiving-v1';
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
  var reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var scene=overlay.querySelector('.tg-scene');
  var greet=overlay.querySelector('.tg-greet');
  var flash=overlay.querySelector('.tg-flash');
  var finished=false;
  var dismissTimer=0;
  var removeTimer=0;
  var hardTimer=0;
  var flashTimer=0;

  function detach(){
    window.clearTimeout(dismissTimer);
    window.clearTimeout(removeTimer);
    window.clearTimeout(hardTimer);
    window.clearTimeout(flashTimer);
    overlay.removeEventListener('pointerdown',dismiss);
    overlay.removeEventListener('click',dismiss);
    window.removeEventListener('keydown',dismiss,true);
  }
  function removeSplash(){
    if(finished)return;
    finished=true;
    detach();
    root.classList.remove('splash-lock');
    if(body)body.classList.remove('splash-lock');
    overlay.remove();
  }
  function dismiss(){
    if(finished)return;
    overlay.classList.add('is-exiting');
    removeTimer=window.setTimeout(removeSplash,reduced?90:450);
  }

  /* The DOM greeting: one span per letter so the stylesheet's
     nth-child table can stagger the rise into center bottom from
     ~7.25s. `still` = the settled line, no motion (reduced). */
  function buildGreeting(still){
    if(!greet||greet.getAttribute('data-built')==='1')return;
    greet.setAttribute('data-built','1');
    var text='HAPPY THANKSGIVING';
    for(var i=0;i<text.length;i++){
      var ch=text.charAt(i);
      var span=document.createElement('span');
      if(ch===' '){span.className='tg-greet__sp';span.textContent='\u00A0';}
      else{span.className='tg-greet__ch';span.textContent=ch;}
      greet.appendChild(span);
    }
    if(still)greet.classList.add('tg-greet--still');
    greet.classList.add('is-on');
  }

  /* Deterministic PRNG (mulberry32): the particle layout is the
     same on every load and pinnable in the rehearsal. */
  function rng(seed){
    var a=seed>>>0;
    return function(){
      a|=0;a=(a+0x6D2B79F5)|0;
      var t=Math.imul(a^(a>>>15),1|a);
      t=(t+Math.imul(t^(t>>>7),61|t))^t;
      return((t^(t>>>14))>>>0)/4294967296;
    };
  }
  function span(cls,style){
    var s=document.createElement('span');
    s.className=cls;
    if(style)s.setAttribute('style',style);
    return s;
  }
  function rnd(rand,min,max){return min+rand()*(max-min);}

  /* Effect anchors, in PLATE fractions (the composite's pinned
     layout): candles (x, y, flame scale), puff sources. */
  var CANDLES=[[30.4,63.5,.88],[32.0,64.8,.82],[33.2,63.8,.88],
               [37.5,66.8,1.0],[51.3,68.8,1.53],[52.7,70.7,1.41]];
  var PUFF_ANCHORS={'smoke-fire':[12.2,62.9],'smoke-chimney':[22.9,35.2],
                    'steam-turkey':[49.7,80.3],'steam-bread':[36.1,77.7]};

  /* Build the living layers: candles, smoke + steam puffs,
     embers (ambient + the ignition burst), fireflies, and the
     three leaf classes. Pure decoration (aria-hidden containers);
     a failure here must never block the release timers, so the
     caller wraps this in try/catch. */
  function buildLiving(){
    var rand=rng(20261125);
    var i,s,st;
    /* candles on the table */
    var candleBox=overlay.querySelector('.tg-candles');
    if(candleBox){
      for(i=0;i<CANDLES.length;i++){
        var c=document.createElement('span');
        c.className='tg-candle';
        c.setAttribute('style','left:'+CANDLES[i][0]+'%;top:'+CANDLES[i][1]+'%;--cs:'+CANDLES[i][2]);
        var halo=document.createElement('i');halo.className='tg-candle__halo';
        var flame=document.createElement('i');flame.className='tg-candle__flame';
        c.appendChild(halo);c.appendChild(flame);
        candleBox.appendChild(c);
      }
    }
    /* smoke + steam puffs at their anchored sources */
    var puffBoxes=overlay.querySelectorAll('.tg-puffs');
    for(var p=0;p<puffBoxes.length;p++){
      var box=puffBoxes[p];
      var anchor=PUFF_ANCHORS[box.getAttribute('data-anchor')];
      if(anchor){box.style.left=anchor[0]+'%';box.style.top=anchor[1]+'%';}
      var steam=box.className.indexOf('tg-puffs--steam')>=0;
      var count=steam?4:5;
      for(i=0;i<count;i++){
        st='--cx:'+rnd(rand,-1.6,2.6).toFixed(2)+'cqw;--ry:'+(steam?rnd(rand,-7.5,-5.5):rnd(rand,-16,-12)).toFixed(2)+'cqw;--po:'+(steam?.4:.32)+';animation-duration:'+rnd(rand,steam?2.2:4.2,steam?3.4:6.4).toFixed(2)+'s;animation-delay:-'+rnd(rand,0,5).toFixed(2)+'s';
        box.appendChild(span('tg-puff',st));
      }
    }
    /* embers: a steady ambient rise + the ignition burst group */
    var emberBoxes=overlay.querySelectorAll('.tg-embers');
    for(var e=0;e<emberBoxes.length;e++){
      var ebox=emberBoxes[e];
      var burst=ebox.className.indexOf('tg-embers--burst')>=0;
      var n=burst?20:14;
      for(i=0;i<n;i++){
        st='left:'+rnd(rand,18,82).toFixed(1)+'%;--dx:'+rnd(rand,-2.4,2.4).toFixed(2)+'cqw;--ry:'+(burst?rnd(rand,-30,-20):rnd(rand,-24,-13)).toFixed(2)+'cqw;animation-duration:'+rnd(rand,burst?.9:2.2,burst?1.7:3.8).toFixed(2)+'s;animation-delay:-'+rnd(rand,0,3.4).toFixed(2)+'s';
        ebox.appendChild(span('tg-ember',st));
      }
    }
    /* fireflies over the midground */
    var fxMid=overlay.querySelector('.tg-fx--mid');
    if(fxMid){
      for(i=0;i<22;i++){
        st='left:'+rnd(rand,7,93).toFixed(1)+'%;top:'+rnd(rand,42,76).toFixed(1)+'%;--fx:'+rnd(rand,-2.4,2.4).toFixed(2)+'cqw;--fy:'+rnd(rand,-1.1,1.1).toFixed(2)+'cqw;animation-duration:'+rnd(rand,5,10).toFixed(2)+'s;animation-delay:-'+rnd(rand,0,6).toFixed(2)+'s';
        fxMid.appendChild(span('tg-fly',st));
      }
    }
    /* leaves in three depth classes */
    var leafSpecs=[['.tg-leaves--far',20],['.tg-leaves--mid',24],['.tg-leaves--near',10]];
    for(var l=0;l<leafSpecs.length;l++){
      var lbox=overlay.querySelector(leafSpecs[l][0]);
      if(!lbox)continue;
      for(i=0;i<leafSpecs[l][1];i++){
        st='left:'+rnd(rand,-2,100).toFixed(1)+'%;--sw:'+rnd(rand,-2.6,2.6).toFixed(2)+'cqw;animation-duration:'+rnd(rand,6.5,13).toFixed(2)+'s;animation-delay:-'+rnd(rand,0,12).toFixed(2)+'s';
        lbox.appendChild(span('tg-leaf',st));
      }
    }
  }

  overlay.hidden=false;
  root.classList.add('splash-lock');
  if(body)body.classList.add('splash-lock');
  overlay.addEventListener('pointerdown',dismiss,{passive:true});
  overlay.addEventListener('click',dismiss);
  window.addEventListener('keydown',dismiss,true);

  if(reduced){
    /* Reduced motion: the feast plate as a still (the poster img,
       sourced only in this branch) + the static greeting line,
       shown briefly, then released. No flash, no particles, and
       the bands are never sourced. */
    overlay.classList.add('is-reduced');
    var poster=overlay.querySelector('.tg-poster');
    if(poster){
      var psrc=poster.getAttribute('data-poster');
      if(psrc)poster.src=psrc;
    }
    buildGreeting(true);
  }else{
    /* The scene plates are assigned only now, in-window, so the
       dormant markup downloads nothing seasonal out-of-window. */
    var bands=overlay.querySelectorAll('.tg-band');
    for(var b=0;b<bands.length;b++){
      var bsrc=bands[b].getAttribute('data-band');
      if(bsrc)bands[b].src=bsrc;
    }
    try{buildLiving();}catch(e){}
    buildGreeting(false);
    /* Beat one: the Sentinel logo flash, FRONT AND CENTER at
       ~4.5s (the composite's impact beat). The flash images carry
       their source in data-logo and are assigned only now; the
       scene dim rides on the same timer via .tg-flash-on. */
    if(flash){
      var flashImgs=flash.querySelectorAll('img');
      for(var fi=0;fi<flashImgs.length;fi++){
        var logoSrc=flashImgs[fi].getAttribute('data-logo');
        if(logoSrc)flashImgs[fi].src=logoSrc;
      }
      flashTimer=window.setTimeout(function(){
        flash.classList.add('is-flash');
        if(scene)scene.classList.add('tg-flash-on');
      },4500);
    }
  }
  /* Release family, following the approved composite's beats:
     the greeting completes ~8.35s and holds; the fade begins at
     9.8s; hard release and the watchdog stand behind it. */
  dismissTimer=window.setTimeout(dismiss,reduced?1400:9800);
  hardTimer=window.setTimeout(removeSplash,reduced?2100:10600);
})();

/* Last-resort splash watchdog: this separate timer still runs if the
   entry controller above is interrupted after revealing the overlay. */
window.setTimeout(function(){
  var overlay=document.getElementById('sentinel-thanksgiving');
  if(overlay&&!overlay.hidden){
    document.documentElement.classList.remove('splash-lock');
    if(document.body)document.body.classList.remove('splash-lock');
    overlay.remove();
  }
},12000);
