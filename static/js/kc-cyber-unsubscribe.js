(function(){
  var form=document.getElementById('nl-unsub-form');
  if(!form)return;
  var status=document.getElementById('nl-unsub-status');
  var button=document.getElementById('nl-unsub-submit');
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent='Sending…';
    button.disabled=true;
    var payload={
      email:document.getElementById('nl-unsub-email').value.trim(),
      'cf-turnstile-response':tsToken()
    };
    fetch('/kc-cyber-alerts/unsubscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        status.textContent='If that address is subscribed to KC Cyber Alerts, an email with a one-click unsubscribe link is on its way to it. If no email arrives, the address was not subscribed.';
      }else{
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':'Something went wrong. ')+'You can also call 816-533-8418 and ask to be unsubscribed.';
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      status.textContent='That did not go through. You can also call 816-533-8418 and ask to be unsubscribed.';
    });
  });
})();
