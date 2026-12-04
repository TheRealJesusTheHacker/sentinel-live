/* GROWTH-2026-11-07 (Lane SITE-A, Item 1): the Security
   Scorecard's client flow. One tap per answer; the teaser grade
   below is computed locally with the SAME bands the server
   pins (90/75/60/40 — _scorecard_grade in app.py), but the
   full scorecard (breakdown + top three fixes) is rendered
   ONLY from the server's response to /api/scorecard, which
   recomputes the grade itself. The client's math is a preview,
   never the record. */
(function(){
  var form=document.getElementById('scorecard-form');
  if(!form)return;
  var lang=form.getAttribute('data-lang')||'en';
  var max=parseInt(form.getAttribute('data-max')||'20',10);
  var teaser=document.getElementById('sc-teaser');
  var results=document.getElementById('sc-results');
  var status=document.getElementById('sc-status');
  var button=document.getElementById('sc-submit');
  var STR={
    en:{sending:'Sending…',
        error:'Something went wrong sending that. ',
        fallback:'You can also email sentinel@sentinelsafeguard.net or call 816-533-8418.',
        failed:'That did not go through. Email sentinel@sentinelsafeguard.net or call 816-533-8418 and we’ll take it from there.',
        needEmail:'Please enter your email so we can send the full scorecard.',
        prevLine:function(pct,grade,date){return 'Last time you scored '+pct+'% (grade '+grade+') on '+date+'. That score was stored only in this browser.';},
        deltaUp:function(n){return 'That is '+n+' points higher than last time — progress, measured from your own answers.';},
        deltaDown:function(n){return 'That is '+n+' points lower than last time. Scores move as setups change — the fixes below are the place to start.';},
        deltaSame:'That is the same score as last time — the fixes below are still the place to start.'},
    es:{sending:'Enviando…',
        error:'Algo salió mal al enviar eso. ',
        fallback:'También puedes escribir a sentinel@sentinelsafeguard.net o llamar al 816-533-8418.',
        failed:'Eso no se envió. Escribe a sentinel@sentinelsafeguard.net o llama al 816-533-8418 y lo resolvemos.',
        needEmail:'Escribe tu correo electrónico para poder enviarte la evaluación completa.',
        prevLine:function(pct,grade,date){return 'La vez anterior sacaste '+pct+'% (nota '+grade+') el '+date+'. Esa puntuación se guardó solo en este navegador.';},
        deltaUp:function(n){return 'Son '+n+' puntos más que la vez anterior: progreso, medido con tus propias respuestas.';},
        deltaDown:function(n){return 'Son '+n+' puntos menos que la vez anterior. Las puntuaciones se mueven cuando cambia la configuración: las mejoras de abajo son el lugar por donde empezar.';},
        deltaSame:'Es la misma puntuación que la vez anterior: las mejoras de abajo siguen siendo el lugar por donde empezar.'}
  };
  /* ELEVATION-2026-11-07 (Lane FEAT-F2): the re-check memory
     is ON-DEVICE ONLY (the lane's recorded mechanism choice):
     the previous run's score + grade + date live in this
     browser's localStorage and nowhere else — no server
     state, no token, no lookup by email. The stored value is
     read defensively: anything malformed, out of range, or
     unparseable is treated as "no previous run" and is
     overwritten by the next completed run. */
  var SC_KEY='ssg-scorecard-history-v1';
  function readPrev(){
    try{
      var raw=window.localStorage.getItem(SC_KEY);
      if(!raw)return null;
      var v=JSON.parse(raw);
      if(!v||typeof v!=='object')return null;
      var pct=Number(v.pct);
      if(!isFinite(pct)||pct<0||pct>100)return null;
      if('ABCDF'.indexOf(String(v.grade||''))<0)return null;
      var d=new Date(String(v.date||'')+'T12:00:00');
      if(isNaN(d.getTime()))return null;
      return {pct:Math.round(pct),grade:String(v.grade),date:d};
    }catch(e){return null;}
  }
  function saveRun(pct,grade){
    try{
      window.localStorage.setItem(SC_KEY,JSON.stringify({
        pct:pct,grade:grade,
        date:new Date().toISOString().slice(0,10)}));
    }catch(e){/* storage full/blocked: the re-check memory
      is a convenience, never a blocker */}
  }
  function showPrev(prev,newPct){
    var box=document.getElementById('sc-prev');
    if(!box||!prev)return;
    var when;
    try{when=prev.date.toLocaleDateString(
      lang==='es'?'es':'en-US',
      {year:'numeric',month:'long',day:'numeric'});}
    catch(e){when=prev.date.toISOString().slice(0,10);}
    document.getElementById('sc-prev-text').textContent=
      S.prevLine(prev.pct,prev.grade,when);
    var delta=newPct-prev.pct;
    document.getElementById('sc-prev-delta').textContent=
      delta>0?S.deltaUp(delta)
      :delta<0?S.deltaDown(-delta):S.deltaSame;
    box.hidden=false;
  }
  var S=STR[lang]||STR.en;
  function letter(pct){return pct>=90?'A':pct>=75?'B':pct>=60?'C':pct>=40?'D':'F';}
  function answers(){
    var out={},total=0,done=0;
    form.querySelectorAll('fieldset.sc-q').forEach(function(fs){
      var qid=fs.getAttribute('data-qid');
      var checked=fs.querySelector('input[type="radio"]:checked');
      if(checked){done++;out[qid]=parseInt(checked.value,10);
        total+=parseInt(checked.getAttribute('data-points')||'0',10);}
    });
    return {map:out,total:total,done:done};
  }
  function refresh(){
    var a=answers();
    if(a.done<10){teaser.hidden=true;return;}
    var pct=Math.round(100*a.total/max);
    document.getElementById('sc-grade-letter').textContent=letter(pct);
    document.getElementById('sc-grade-pct').textContent=pct+'%';
    teaser.hidden=false;
  }
  form.addEventListener('change',refresh);
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    var a=answers();
    if(a.done<10){teaser.scrollIntoView();return;}
    var email=document.getElementById('sc-email').value.trim();
    if(!email||email.indexOf('@')<0){status.textContent=S.needEmail;return;}
    status.textContent=S.sending;
    button.disabled=true;
    var payload={answers:a.map,email:email,lang:lang,
      name:document.getElementById('sc-name').value.trim(),
      business:document.getElementById('sc-business').value.trim(),
      website:document.getElementById('sc-website').value,
      'cf-turnstile-response':tsToken()};
    fetch('/api/scorecard',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        document.getElementById('sc-final-letter').textContent=r.data.grade;
        document.getElementById('sc-final-pct').textContent=r.data.score_pct+'%';
        /* F2: show the previous run (read BEFORE this run
           overwrites it), then save this run as the memory
           for the next re-check. First run: no previous
           block, exactly as before. */
        showPrev(readPrev(),r.data.score_pct);
        saveRun(r.data.score_pct,r.data.grade);
        var areas=document.getElementById('sc-areas');
        areas.innerHTML='';
        r.data.areas.forEach(function(x){
          var li=document.createElement('li');
          li.textContent=x.name+': '+x.pct+'%';
          areas.appendChild(li);});
        var fixes=document.getElementById('sc-fixes');
        fixes.innerHTML='';
        r.data.top_fixes.forEach(function(x){
          var li=document.createElement('li');
          li.textContent='['+x.area_name+'] '+x.fix;
          fixes.appendChild(li);});
        results.hidden=false;
        status.textContent='';
        results.scrollIntoView();
      }else{
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':S.error)+S.fallback;
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      status.textContent=S.failed;
    });
  });
  var printBtn=document.getElementById('sc-print');
  if(printBtn)printBtn.addEventListener('click',function(){window.print();});
  refresh();
})();
