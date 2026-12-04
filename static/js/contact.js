(function(){
  var form=document.getElementById('contact-form');
  if(!form)return;
  var status=document.getElementById('cf-status');
  var button=document.getElementById('cf-submit');
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  // GROWTH-2026-11-07 (Lane SITE-A, Item S4-iii): the form's
  // feedback strings in Spanish — the ES contact page loads
  // this same script. The English strings are unchanged.
  var ES=(document.documentElement.lang||'en').toLowerCase().indexOf('es')===0;
  var S=ES?{sending:'Enviando…',
    got:'Listo: tu mensaje está dentro. Te responderemos al correo que nos diste.',
    went:'Algo salió mal al enviar eso. ',
    also:'También puedes escribir a sentinel@sentinelsafeguard.net o llamar al 816-533-8418.',
    failed:'Eso no se envió. Escribe a sentinel@sentinelsafeguard.net o llama al 816-533-8418 y lo resolvemos.'}
   :{sending:'Sending…',
    got:'Got it — your message is in. We’ll get back to you at the email you gave us.',
    went:'Something went wrong sending that. ',
    also:'You can also email sentinel@sentinelsafeguard.net or call 816-533-8418.',
    failed:'That did not go through. Email sentinel@sentinelsafeguard.net or call 816-533-8418 and we’ll take it from there.'};
  // R4-13: optional fields are read tolerantly — a form carrying
  // only some of them (the /ask-a-hacker form carries a preset
  // category and no service/date fields) submits the rest as ''.
  function val(id){var e=document.getElementById(id);return e?e.value:'';}
  function valTrim(id){var e=document.getElementById(id);return e?e.value.trim():'';}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent=S.sending;
    button.disabled=true;
    var payload={
      name:valTrim('cf-name'),
      email:valTrim('cf-email'),
      subject:valTrim('cf-subject'),
      service:val('cf-service'),
      pref_date:val('cf-pref-date'),
      pref_window:val('cf-pref-window'),
      category:val('cf-category'),
      message:valTrim('cf-message'),
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/contact',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        status.textContent=S.got;
      }else{
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':S.went)+S.also;
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      status.textContent=S.failed;
    });
  });
})();
