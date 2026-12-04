(function(){
  var form=document.getElementById('refer-form');
  if(!form)return;
  // FEATURE-WAVE-2026-11-09 (Item 19): a shared referral link
  // may carry the referrer's name as ?ref=<name> (the referral
  // card's share link). It prefills ONLY the referrer-name
  // field — the same attribution the paper card's handwritten
  // line carries — and changes nothing else about the intake.
  try{
    var ref=new URLSearchParams(window.location.search).get('ref');
    if(ref){
      var nameInput=document.getElementById('rf-name');
      if(nameInput&&!nameInput.value){nameInput.value=ref.slice(0,120);}
    }
  }catch(e){}
  var status=document.getElementById('rf-status');
  var button=document.getElementById('rf-submit');
  function tsToken(){var i=form.querySelector('input[name="cf-turnstile-response"]');return i?i.value:'';}
  function tsReset(){if(window.turnstile){try{turnstile.reset();}catch(e){}}}
  form.addEventListener('submit',function(ev){
    ev.preventDefault();
    status.textContent='Sending…';
    button.disabled=true;
    var payload={
      referrer_name:document.getElementById('rf-name').value.trim(),
      referrer_contact:document.getElementById('rf-contact').value.trim(),
      business:document.getElementById('rf-business').value.trim(),
      details:document.getElementById('rf-details').value.trim(),
      'cf-turnstile-response':tsToken()
    };
    fetch('/api/refer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    .then(function(res){return res.json().catch(function(){return{};}).then(function(data){return{ok:res.ok,data:data};});})
    .then(function(r){
      button.disabled=false;
      tsReset();
      if(r.ok&&r.data.ok){
        form.reset();
        status.textContent='Got it — your referral is in. Thank you for pointing them our way.';
      }else{
        status.textContent=((r.data&&r.data.detail)?r.data.detail+' ':'Something went wrong sending that. ')+'You can also email sentinel@sentinelsafeguard.net or call 816-533-8418.';
      }
    })
    .catch(function(){
      button.disabled=false;
      tsReset();
      status.textContent='That did not go through. Email sentinel@sentinelsafeguard.net or call 816-533-8418 and we’ll take it from there.';
    });
  });
})();
