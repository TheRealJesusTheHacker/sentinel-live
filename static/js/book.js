(function(){
  var form=document.getElementById('book-form');
  if(!form)return;
  var status=document.getElementById('bk-status');
  var button=document.getElementById('bk-submit');
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  // GROWTH-2026-11-07 (Lane SITE-A, Item S4-iii): the form's
  // feedback strings in Spanish — the ES booking page loads
  // this same script, and its readers get feedback in the
  // page's language. The English strings are unchanged.
  var ES=(document.documentElement.lang||'en').toLowerCase().indexOf('es')===0;
  var S=ES?{sending:'Enviando…',
    got:function(id){return 'Listo: tu solicitud de cita está dentro'+(id?' (solicitud #'+id+')':'')+'.';},
    next:'Qué sigue: esto es una solicitud, no una cita confirmada — Sentinel confirma cada cita por teléfono o por correo electrónico.',
    nextInline:' Esto es una solicitud, no una cita confirmada: Sentinel confirma cada cita por teléfono o por correo electrónico.',
    went:'Algo salió mal al enviar eso. ',
    also:'También puedes escribir a sentinel@sentinelsafeguard.net o llamar al 816-533-8418.',
    failed:'Eso no se envió. Escribe a sentinel@sentinelsafeguard.net o llama al 816-533-8418 y lo resolvemos.'}
   :{sending:'Sending…',
    got:function(id){return 'Got it — your appointment request is in'+(id?' (request #'+id+')':'')+'.';},
    next:'What happens next: this is a request, not a confirmed appointment — Sentinel confirms every appointment by phone or email.',
    nextInline:' This is a request, not a confirmed appointment: Sentinel confirms every appointment by phone or email.',
    went:'Something went wrong sending that. ',
    also:'You can also email sentinel@sentinelsafeguard.net or call 816-533-8418.',
    failed:'That did not go through. Email sentinel@sentinelsafeguard.net or call 816-533-8418 and we’ll take it from there.'};
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent=S.sending;
    button.disabled=true;
    if(window.SSG&&SSG.morphStart)SSG.morphStart(button);
    var payload={
      name:document.getElementById('bk-name').value.trim(),
      email:document.getElementById('bk-email').value.trim(),
      phone:document.getElementById('bk-phone').value.trim(),
      service:document.getElementById('bk-service').value,
      pref_date:document.getElementById('bk-pref-date').value,
      pref_window:document.getElementById('bk-pref-window').value,
      details:document.getElementById('bk-details').value.trim(),
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/book',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        status.textContent=S.got(r.data.ticket_id);
        if(window.SSG&&SSG.morphDone)SSG.morphDone(button,status,S.next);
        else status.textContent+=S.nextInline;
      }else{
        if(window.SSG&&SSG.morphFail)SSG.morphFail(button);
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':S.went)+S.also;
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      if(window.SSG&&SSG.morphFail)SSG.morphFail(button);
      status.textContent=S.failed;
    });
  });
})();
