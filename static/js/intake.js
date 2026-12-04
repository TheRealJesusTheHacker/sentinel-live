(function(){
  var form=document.getElementById('intake-form');
  if(!form)return;
  var status=document.getElementById('in-status');
  var button=document.getElementById('in-submit');
  var back=document.getElementById('in-back');
  var next=document.getElementById('in-next');
  var steps=Array.prototype.slice.call(form.querySelectorAll('.intake-step'));
  var current=0;
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  // Progressive enhancement: with JS, show one step at a time.
  // Without JS every step stays visible and the form submits whole.
  function show(n){
    current=Math.max(0,Math.min(steps.length-1,n));
    steps.forEach(function(s,i){s.hidden=(i!==current);});
    back.hidden=(current===0);
    next.hidden=(current===steps.length-1);
    button.hidden=(current!==steps.length-1);
  }
  function stepValid(){
    var fields=steps[current].querySelectorAll('[required]');
    for(var i=0;i<fields.length;i++){
      if(!fields[i].value){fields[i].focus();status.textContent='Please fill in the highlighted field to continue.';return false;}
    }
    return true;
  }
  if(steps.length>1){show(0);}
  back.addEventListener('click',function(){show(current-1);});
  next.addEventListener('click',function(){if(stepValid())show(current+1);});
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    // A submit from an earlier step (Enter key) advances instead.
    if(current<steps.length-1){if(stepValid())show(current+1);return;}
    status.textContent='Sending…';
    button.disabled=true;
    if(window.SSG&&SSG.morphStart)SSG.morphStart(button);
    var payload={
      name:document.getElementById('in-name').value.trim(),
      email:document.getElementById('in-email').value.trim(),
      phone:document.getElementById('in-phone').value.trim(),
      business:document.getElementById('in-business').value.trim(),
      service:document.getElementById('in-service').value,
      business_size:document.getElementById('in-size').value,
      urgency:document.getElementById('in-urgency').value,
      details:document.getElementById('in-details').value.trim(),
      website:document.getElementById('in-website').value,
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/intake',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        show(0);
        status.textContent='Got it — your project intake is in.';
        if(window.SSG&&SSG.morphDone)SSG.morphDone(button,status,'What happens next: Sentinel reaches out at the email or phone you gave — nothing is booked until that conversation.');
        else status.textContent+=' Sentinel will reach out at the email or phone you gave.';
      }else{
        if(window.SSG&&SSG.morphFail)SSG.morphFail(button);
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':'Something went wrong sending that. ')+'You can also email sentinel@sentinelsafeguard.net or call 816-533-8418.';
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      if(window.SSG&&SSG.morphFail)SSG.morphFail(button);
      status.textContent='That did not go through. Email sentinel@sentinelsafeguard.net or call 816-533-8418 and we’ll take it from there.';
    });
  });
})();
