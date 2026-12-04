(function(){
  var form=document.getElementById('kc-sub-form');
  if(!form)return;
  var status=document.getElementById('kc-sub-status');
  var button=document.getElementById('kc-sub-submit');
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent='Sending…';
    button.disabled=true;
    var payload={
      email:document.getElementById('kc-sub-email').value.trim(),
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/kc-alerts/subscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        status.textContent='Almost done — check your inbox for a confirmation email from noreply@sentinelsafeguard.net and click its link. The subscription is not active until you do.';
      }else{
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':'Something went wrong with that. ')+'You can also read alerts right here on this page or by RSS.';
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      status.textContent='That did not go through. Alerts are also posted right here on this page, and by RSS.';
    });
  });
})();
