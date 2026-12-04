/* GROWTH-2026-11-07 (Lane SITE-A, Item 2): the ballpark
   estimator. Every figure comes from the published starting
   prices the server rendered into the <option> data
   attributes — the same _load_published_prices() source as
   the price list on the page; this script holds NO prices of
   its own. Units are the price book's own phrases ("per
   camera", "per hour", "per engagement", ...), shown as
   published. The range mirrors the server's rule
   (_estimator_estimate): low = published rate x quantity,
   high = low + a 50% planning cushion, stated in plain words
   on the page. A ballpark only — the written quote after the
   free assessment is the real number. */
(function(){
  var sel=document.getElementById('est-service');
  if(!sel)return;
  var qty=document.getElementById('est-qty');
  var qtyWrap=document.getElementById('est-qty-wrap');
  var qtyLabel=document.getElementById('est-qty-label');
  var out=document.getElementById('est-out');
  var es=(document.documentElement.lang||'en').toLowerCase().indexOf('es')===0;
  var STR={
    en:{perHour:'Hours you estimate',
        qtyUnit:function(u){return 'Quantity ('+u+')';},
        flat:'This service is a flat starting price, so quantity does not change the ballpark.',
        suffix:function(q,u){return ' for '+q+' × '+u;},
        suffixHours:function(q){return ' for about '+q+' hours';},
        range:function(suffix,lo,hi,q){return 'Ballpark: about '+lo+' to '+hi+suffix+'. The low end is the published starting price'+(q>1?' times your quantity':'')+'; the top adds a 50% planning cushion. A ballpark only — your written quote follows the free assessment.';}},
    es:{perHour:'Horas que estimas',
        qtyUnit:function(u){return 'Cantidad ('+u+')';},
        flat:'Este servicio tiene un precio inicial fijo, así que la cantidad no cambia la estimación.',
        suffix:function(q,u){return ' para '+q+' × '+u;},
        suffixHours:function(q){return ' para unas '+q+' horas';},
        range:function(suffix,lo,hi,q){return 'Estimación: entre '+lo+' y '+hi+' aproximadamente'+suffix+'. El extremo bajo es el precio inicial publicado'+(q>1?' por tu cantidad':'')+'; el extremo alto añade un margen de planificación del 50%. Es solo una estimación: tu cotización por escrito viene tras la evaluación gratuita.';}}
  };
  var S=es?STR.es:STR.en;
  /* ELEVATION-2026-11-07 (Lane FEAT-F1): the booking link
     carries the visitor's choice as deep-link state ONLY —
     the service's slug and the quantity, never a figure: the
     booking page validates the slug against the price book
     and recomputes the ballpark itself from the published
     prices. No storage, no cookies. */
  var bookLink=document.getElementById('est-book-link');
  var bookBase=es?'/es/reservar':'/book';
  function carry(q){
    if(!bookLink)return;
    var opt=sel.options[sel.selectedIndex];
    var slug=opt?opt.getAttribute('data-slug'):'';
    bookLink.setAttribute('href',slug
      ?bookBase+'?svc='+encodeURIComponent(slug)+'&qty='+q
      :bookBase);
  }
  /* FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 15): "copy my
     estimate link". The share link carries ONLY the service's
     slug and the quantity in the page URL itself (?est=slug:qty)
     — STATELESS: no server storage, no new endpoint, nothing
     written anywhere. Opening the link restores the estimate:
     the server validates the slug and quantity against the
     published price book and marks the choice, and the restore
     below applies the same rules client-side against the
     rendered <option data-slug> set (which the server built
     from that same price book). An unknown slug or a bad
     quantity is ignored whole — the plain estimator renders —
     and no figure ever comes from the link: render() recomputes
     from the options' published data-rate values as always. */
  var shareBtn=document.getElementById('est-share-btn');
  var shareStatus=document.getElementById('est-share-status');
  var shareFallback=document.getElementById('est-share-fallback');
  var shareUrl=document.getElementById('est-share-url');
  var SHARE_STR=es
    ?{copied:'Enlace copiado: quien lo abra verá esta misma estimación.',
      manual:'Copia el enlace de abajo para compartir esta estimación.'}
    :{copied:'Link copied — anyone opening it sees this same estimate.',
      manual:'Copy the link below to share this estimate.'};
  function shareLinkFor(q){
    var opt=sel.options[sel.selectedIndex];
    var slug=opt?opt.getAttribute('data-slug'):'';
    if(!slug)return '';
    return location.origin+location.pathname
      +'?est='+encodeURIComponent(slug)+':'+q+'#estimator';
  }
  var currentQty=1;
  if(shareBtn){
    shareBtn.addEventListener('click',function(){
      var url=shareLinkFor(currentQty);
      if(!url)return;
      function fallback(){
        if(shareFallback&&shareUrl){
          shareFallback.hidden=false;
          shareUrl.value=url;
          shareUrl.focus();
          shareUrl.select();
        }
        if(shareStatus)shareStatus.textContent=SHARE_STR.manual;
      }
      if(navigator.clipboard&&navigator.clipboard.writeText){
        navigator.clipboard.writeText(url).then(function(){
          if(shareStatus)shareStatus.textContent=SHARE_STR.copied;
        },fallback);
      }else{fallback();}
    });
  }
  function restoreFromUrl(){
    var raw=null;
    try{raw=new URLSearchParams(location.search).get('est');}
    catch(e){return;}
    if(!raw)return;
    var pairs=raw.split(',');
    for(var i=0;i<pairs.length;i++){
      var bits=pairs[i].split(':');
      var slug=(bits[0]||'').trim().toLowerCase();
      var idx=-1;
      for(var j=0;j<sel.options.length;j++){
        if(sel.options[j].getAttribute('data-slug')===slug){idx=j;break;}
      }
      if(idx<0)continue;
      var q=1;
      if(bits.length>1){
        q=parseInt(bits[1],10);
        if(!(q>=1)||q>999)continue;
      }
      var unit=(sel.options[idx].getAttribute('data-unit')||'').trim();
      if(!unit||unit==='flat')q=1;
      sel.selectedIndex=idx;
      qty.value=String(q);
      return;
    }
  }
  restoreFromUrl();
  function money(cents){
    var d=Math.round(cents/100);
    return '$'+d.toString().replace(/\B(?=(\d{3})+(?!\d))/g,',');
  }
  function render(){
    var opt=sel.options[sel.selectedIndex];
    if(!opt)return;
    var rate=parseInt(opt.getAttribute('data-rate')||'0',10);
    var unit=(opt.getAttribute('data-unit')||'').trim();
    var q=parseInt(qty.value||'1',10);
    if(!(q>=1))q=1; if(q>999)q=999;
    if(!unit||unit==='flat'){
      qtyWrap.style.display='none';
      var lo1=rate, hi1=rate+Math.floor(rate*50/100);
      out.textContent=S.range('',money(lo1),money(hi1),1)+' '+S.flat;
      currentQty=1;
      carry(1);
      return;
    }
    qtyWrap.style.display='';
    var hourly=unit.toLowerCase().indexOf('hour')>=0;
    qtyLabel.textContent=hourly?S.perHour:S.qtyUnit(unit);
    var lo=rate*q, hi=lo+Math.floor(lo*50/100);
    var suffix='';
    if(q>1)suffix=hourly?S.suffixHours(q):S.suffix(q,unit);
    out.textContent=S.range(suffix,money(lo),money(hi),q);
    currentQty=q;
    carry(q);
  }
  sel.addEventListener('change',render);
  qty.addEventListener('input',render);
  qty.addEventListener('change',render);
  render();
})();
