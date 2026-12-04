(function(){
  var form=document.getElementById('newsletter-form');
  if(!form)return;
  var status=document.getElementById('nl-status');
  var button=document.getElementById('nl-submit');
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent='Sending…';
    button.disabled=true;
    var payload={
      email:document.getElementById('nl-email').value.trim(),
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/newsletter/signup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        status.textContent='Check your email — open the confirmation link in it to finish signing up. Nothing is subscribed until that link is opened.';
      }else{
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':'Something went wrong with that signup. ')+'You can also follow Sentinel News by RSS at /sentinel-news/feed.xml.';
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      status.textContent='That did not go through. You can also follow Sentinel News by RSS at /sentinel-news/feed.xml.';
    });
  });
})();
