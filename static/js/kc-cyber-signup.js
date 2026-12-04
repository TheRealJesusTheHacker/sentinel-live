(function(){
  var form=document.getElementById('kc-cyber-form');
  if(!form)return;
  var status=document.getElementById('kc-cyber-status');
  var button=document.getElementById('kc-cyber-submit');
  var lang=form.getAttribute('data-lang')||'en';
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent=(lang==='es')?'Enviando…':'Sending…';
    button.disabled=true;
    var payload={
      email:document.getElementById('kc-cyber-email').value.trim(),
      lang:lang,
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/kc-cyber-alerts/signup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        status.textContent=(lang==='es')
          ?'Revisa tu correo: abre el enlace de confirmación para terminar la suscripción. Nada queda suscrito hasta que se abre ese enlace.'
          :'Check your email — open the confirmation link in it to finish signing up. Nothing is subscribed until that link is opened.';
      }else{
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':'')+((lang==='es')
          ?'Algo salió mal con esa suscripción. También puedes leer KC Cyber Week en el sitio.'
          :'Something went wrong with that signup. You can also read KC Cyber Week on the site.');
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      status.textContent=(lang==='es')
        ?'Eso no se envió. También puedes leer KC Cyber Week en el sitio.'
        :'That did not go through. You can also read KC Cyber Week on the site.';
    });
  });
})();
