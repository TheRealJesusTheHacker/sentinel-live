(function(){
  var form=document.getElementById('cmp-form');
  if(!form)return;
  var status=document.getElementById('cmp-status');
  var button=document.getElementById('cmp-submit');
  var done=document.getElementById('cmp-done');
  var ref=document.getElementById('cmp-ref');
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  // COMPLAINTS-2026-11-21: the complaints form's feedback strings,
  // EN + ES in one script like contact.js — the /es/quejas twin
  // loads this same file. On error the server's plain detail is
  // shown inline and NOTHING the visitor typed is cleared; on
  // success the form is replaced by the thank-you state carrying
  // the complaint reference.
  var ES=(document.documentElement.lang||'en').toLowerCase().indexOf('es')===0;
  var S=ES?{sending:'Enviando…',
    went:'Algo salió mal al enviar eso. ',
    also:'También puedes escribir a sentinel@sentinelsafeguard.net o llamar al 816-533-8418.',
    failed:'Eso no se envió. Escribe a sentinel@sentinelsafeguard.net o llama al 816-533-8418 y lo resolvemos.'}
   :{sending:'Sending…',
    went:'Something went wrong sending that. ',
    also:'You can also email sentinel@sentinelsafeguard.net or call 816-533-8418.',
    failed:'That did not go through. Email sentinel@sentinelsafeguard.net or call 816-533-8418 and we’ll take it from there.'};
  function val(id){var e=document.getElementById(id);return e?e.value:'';}
  function valTrim(id){var e=document.getElementById(id);return e?e.value.trim():'';}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent=S.sending;
    button.disabled=true;
    var consent=document.getElementById('cmp-consent');
    var payload={
      name:valTrim('cmp-name'),
      email:valTrim('cmp-email'),
      phone:valTrim('cmp-phone'),
      topic:val('cmp-topic'),
      service_date:val('cmp-service-date'),
      details:valTrim('cmp-details'),
      resolution:valTrim('cmp-resolution'),
      consent:consent?consent.checked:false,
      website:val('cmp-website'),
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/complaint',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        if(ref)ref.textContent=r.data.reference||'';
        form.hidden=true;
        if(done)done.hidden=false;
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
