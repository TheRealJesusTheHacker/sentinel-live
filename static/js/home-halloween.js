/* Sentinel Live — Halloween splash controller (owner order 2026-10-31;
   LIVING rebuild, owner order 2026-10-31 18:50 CDT).

   Seasonal front door for the public homepage: the Night Watch video
   (an animated HAPPY HALLOWEEN greeting is composited into the video
   itself, below the art's own name block). The window is October 30,
   October 31 and November 1 in the VISITOR's local time, every year —
   computed from the visitor's clock at runtime, no network involved.

   Inside the window the seasonal splash replaces the welcome splash
   (the welcome element is removed before it can run) and shows once
   per browser session. Outside the window this script removes its own
   overlay and steps aside completely, so home-splash.js runs the
   normal welcome splash exactly as before. Skippable on any pointer
   or key input; release is timer-driven with zero interaction
   required; hard fallbacks guarantee no visitor is ever blocked;
   with JavaScript unavailable the overlay simply stays hidden.

   LIVING stage: the overlay's own layers (breathing field, moon
   glow, drifting fog, rising embers, card sheen — see
   halloween-splash.css) animate from first paint whether or not the
   video plays. The video's muted state is also set as a property
   (autoplay policy reads the property), and if playback has not
   begun within ~1.1s — blocked, stalled or errored — the DOM
   greeting below the card animates in letter by letter, so the
   greeting is animated for every visitor exactly once: in the video
   when it plays, beneath it when it cannot. The DOM greeting is a
   stage sibling after the card, in clear space — never over the art
   or its name block.

   OWNER PREVIEW (2026-11-01 add-on): ?preview=halloween forces
   this season for THIS page load only, so the owner can see the
   real shipped splash on demand, on any date — a pure per-load
   read of the URL that neither reads nor writes the
   once-per-session flag, so a preview can neither suppress nor
   be suppressed by the real in-window showing.
   ?preview=thanksgiving hands the front door to the Thanksgiving
   controller, which runs before this one. Any other value (or no
   parameter) leaves the natural gate untouched. */
(function(){
  var overlay=document.getElementById('sentinel-halloween');
  if(!overlay)return;
  var now=new Date();
  var month=now.getMonth();
  var day=now.getDate();
  /* The owner preview parameter (see the header). Guarded: any
     environment without a readable URL simply has no preview. */
  var pv=null;
  try{
    var pvm=/[?&]preview=([^&#]*)/.exec((window.location&&window.location.search)||'');
    pv=pvm?pvm[1]:null;
  }catch(e){}
  if(pv==='thanksgiving'){overlay.remove();return;}
  var previewForced=(pv==='halloween');
  var inWindow=(month===9&&day>=30)||(month===10&&day===1)||previewForced;
  if(!inWindow){overlay.remove();return;}

  /* In the window, the seasonal splash takes the front door: the
     welcome splash steps aside for the season. */
  var welcome=document.getElementById('sentinel-splash');
  if(welcome)welcome.remove();

  var storageKey='sentinel-splash-halloween-v1';
  var alreadySeen=false;
  /* A preview load neither reads nor writes the cadence flag. */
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
  var video=overlay.querySelector('video');
  var greet=overlay.querySelector('.hw-greet');
  var finished=false;
  var dismissTimer=0;
  var removeTimer=0;
  var hardTimer=0;
  var fallbackTimer=0;

  function detach(){
    window.clearTimeout(dismissTimer);
    window.clearTimeout(removeTimer);
    window.clearTimeout(hardTimer);
    window.clearTimeout(fallbackTimer);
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
    try{if(video)video.pause();}catch(e){}
    overlay.remove();
  }
  function dismiss(){
    if(finished)return;
    overlay.classList.add('is-exiting');
    removeTimer=window.setTimeout(removeSplash,reduced?90:450);
  }

  /* The DOM greeting (fallback layer): one span per letter, delays
     baked into the stylesheet — built only when the video is not
     delivering its own greeting. `still` = settled line, no motion. */
  function buildGreeting(still){
    if(!greet||greet.getAttribute('data-built')==='1')return;
    greet.setAttribute('data-built','1');
    var text='HAPPY HALLOWEEN';
    for(var i=0;i<text.length;i++){
      var ch=text.charAt(i);
      var span=document.createElement('span');
      if(ch===' '){span.className='hw-greet__sp';span.textContent='\u00A0';}
      else{span.className='hw-greet__ch';span.textContent=ch;}
      greet.appendChild(span);
    }
    if(still)greet.classList.add('hw-greet--still');
    greet.classList.add('is-on');
  }
  function activateGreeting(){buildGreeting(false);}

  overlay.hidden=false;
  root.classList.add('splash-lock');
  if(body)body.classList.add('splash-lock');
  overlay.addEventListener('pointerdown',dismiss,{passive:true});
  overlay.addEventListener('click',dismiss);
  window.addEventListener('keydown',dismiss,true);

  if(video){
    var poster=video.getAttribute('data-poster');
    if(poster)video.poster=poster;
    if(reduced){
      /* Reduced motion: no video playback and no video download. The
         poster frame carries the settled greeting as a still, shown
         briefly, then the visitor is released. */
      try{video.removeAttribute('src');}catch(e){}
      buildGreeting(true);
    }else{
      /* Autoplay policy reads the muted PROPERTY — set it directly,
         not just the markup attribute — before assigning the source. */
      video.muted=true;
      video.defaultMuted=true;
      video.addEventListener('playing',function(){
        window.clearTimeout(fallbackTimer);
        fallbackTimer=0;
      });
      video.addEventListener('ended',dismiss);
      video.addEventListener('error',activateGreeting);
      fallbackTimer=window.setTimeout(activateGreeting,1100);
      var src=video.getAttribute('data-src');
      if(src)video.src=src;
      try{
        var played=video.play();
        if(played&&played.catch)played.catch(activateGreeting);
      }catch(e){activateGreeting();}
    }
  }
  /* The greeting settles at ~3.6s into the video; the fade begins at
     6.4s so the completed scene holds for a premium beat first. */
  dismissTimer=window.setTimeout(dismiss,reduced?1400:6400);
  /* Independent of every animation and transition: if anything in
     the visual sequence stalls, the visitor is released anyway. */
  hardTimer=window.setTimeout(removeSplash,reduced?2100:7300);
})();

/* Last-resort splash watchdog: this separate timer still runs if the
   entry controller above is interrupted after revealing the overlay. */
window.setTimeout(function(){
  var overlay=document.getElementById('sentinel-halloween');
  if(overlay&&!overlay.hidden){
    document.documentElement.classList.remove('splash-lock');
    if(document.body)document.body.classList.remove('splash-lock');
    overlay.remove();
  }
},9000);
