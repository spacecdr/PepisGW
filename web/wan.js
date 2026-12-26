'use strict';
(()=>{
const labels={'prefer-wifi':'Preferisci Wi-Fi','prefer-mobile':'Preferisci 4G',wifi:'Solo Wi-Fi',mobile:'Solo 4G'};
const names={wifi:'Wi-Fi',mobile:'4G'};
const detail={
  'prefer-wifi':'Usa il Wi-Fi. Se manca Internet, passa al 4G quando disponibile.',
  'prefer-mobile':'Usa il 4G. Se manca Internet, passa al Wi-Fi quando disponibile.',
  wifi:'Usa il Wi-Fi senza passare al 4G, anche se la rete perde Internet.',
  mobile:'Usa il 4G senza passare al Wi-Fi. Il Wi-Fi resta accessibile in rete locale.'
};
const selectors=[$('wanHome'),$('wanMode')];
const clock=t=>new Date(t*1000).toLocaleTimeString('it-IT');
let previous;
const isAP=s=>s.apMode||s.wan?.ap;
window.allowWan=mode=>!!state?.wan?.ready&&!isAP(state)&&!networkBlock('wan')&&
  Object.hasOwn(labels,mode)&&(mode.startsWith('prefer-')||!!state.wan.links[mode]);
window.syncWan=()=>{
  if(!state)return;
  const ap=isAP(state),s=state.wan;
  const reason=ap?'In hotspot è possibile usare solo il 4G.':networkBlock('wan')||(!s?.ready?'Servizio WAN non pronto.':'');
  for(const select of selectors){
    select.disabled=!!(reason||working||sending||disconnected||state.ota?.busy);
    explain(select,reason||'Scegli l’uscita Internet della chiavetta');
    for(const o of select.options){
      o.disabled=!allowWan(o.value);
      o.textContent=(ap&&o.value==='mobile'?'Solo 4G (AP)':labels[o.value])+(!ap&&['wifi','mobile'].includes(o.value)&&!s?.links[o.value]?' · assente':'');
    }
    select.value=ap?'mobile':s?.mode||'prefer-wifi';
  }
};
for(const select of selectors){
  for(const [key,name] of Object.entries(labels))select.add(new Option(name,key));
  select.onchange=()=>{
    const mode=select.value;
    syncWan();
    if(!allowWan(mode)||mode===state.wan.mode)return;
    $('question').textContent=labels[mode]+'?';
    $('summary').textContent=detail[mode]+(mode==='wifi'?'':' Il 4G può consumare dati mobili.')+
      '\n\nVale per la chiavetta e i container. Le connessioni in corso potrebbero interrompersi. Il gateway USB resta '+(state.usbRouter.enabled?'attivo.':'disattivato.');
    if(state.remote)$('summary').textContent+='\nIl cambio può interrompere la sessione Tailscale.';
    pending={kind:'wan',data:{mode},notice:'Verifica della nuova uscita Internet…'};
    $('confirm').showModal();
  };
}
window.drawWan=s=>{
  const w=s.wan,ap=isAP(s);
  const current=ap&&w.active==='wifi'?null:w.links[w.active];
  const label=!w.ready?'Stato incerto':!current?'Solo rete locale':
    current.online===false?(ap?'Solo rete locale':names[w.active]+' · verifica fallita'):names[w.active]+(w.backup?' · riserva':'')+(current.online===null?' · verifica':'');
  $('wanNow').textContent=label;
  $('wanActive').textContent=label;
  $('wanQuick').classList.toggle('warn',!current?.online||w.backup);
  $('wanHint').textContent=ap?'Hotspot attivo. L’unica uscita possibile è il 4G. Al ritorno in modalità client verrà ripristinata la scelta «'+labels[w.mode]+'».':
    detail[w.mode]+' Le modalità esclusive richiedono un collegamento attivo.';
  $('wanReason').textContent=w.changed?'Ultimo cambio · '+clock(w.changed)+' · '+w.reason:'';
  const warning=w.error||s.blocked?.wan||'';
  $('wanError').hidden=!warning;
  $('wanError').textContent=warning;
  $('wanShare').textContent='La scelta vale per la chiavetta, i container e i client dell’hotspot. '+(s.usbRouter.enabled?'Il gateway USB condivide questa uscita.':'Gateway USB spento. Il computer mantiene la sua uscita.');
  for(const key of ['wifi','mobile']){
    const link=w.links[key],active=w.active===key;
    const excluded=ap?key==='wifi':['wifi','mobile'].includes(w.mode)&&w.mode!==key;
    $(key+'Check').textContent=ap&&key==='wifi'?'Hotspot':!link?(key==='mobile'&&s.sim==='sim-missing'?'SIM assente':'Scollegato'):
      excluded?'Escluso':link.online===false?'Verifica fallita':active?(link.online?'In uso · online':'In verifica'):link.online?'Disponibile':'In attesa';
    $(key==='wifi'?'wifiInfo':'mobilePath').textContent=link?[link.dev,link.gateway,link.checked?clock(link.checked):''].filter(Boolean).join(' · '):
      key==='wifi'?(ap?'Radio dedicata all’hotspot':'Collegati a una rete client'):(s.auto?'In attesa di una connessione dati':'Connessione automatica disattivata');
  }
  if(previous && (previous.active!==w.active||previous.backup!==w.backup||previous.ap!==w.ap)){
    notify('wan-switch','Internet · '+label+(w.reason?' — '+w.reason:''),w.backup||!w.active?'warning':'ok');
  }
  if(w.error)notify('wan-fault',w.error,'error');else dismiss('wan-fault');
  if(current?.online===false)notify('wan-health','Verifica Internet fallita su '+names[w.active]+'. Proseguono i controlli automatici.','warning');
  else dismiss('wan-health');
  previous=w;
  syncWan();
};
if(state)drawWan(state);
})();
