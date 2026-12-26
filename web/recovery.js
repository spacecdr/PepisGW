'use strict';
const statusBox=document.querySelector('#state'),buttons=document.querySelectorAll('button');
async function act(action,manual=false){
  let ready=false;
  buttons.forEach(b=>b.disabled=true);
  if(action!=='status')notify('recovery','Operazione di recupero in corso…','progress');
  statusBox.textContent='Verifica in corso…';
  try{
    const response=await fetch('/api/recovery',{method:'POST',headers:{'X-Pepis':'1','Content-Type':'application/json'},body:JSON.stringify({action}),signal:AbortSignal.timeout(32000)});
    const d=await response.json();
    if(!response.ok)throw Error(d.error||'Stato non disponibile.');
    statusBox.textContent='PepisGW '+d.version+' · Gateway USB '+(d.gateway?'attivo':'disattivato')+'\nServizio WAN · '+d.wan+'\nServizio DNS · '+d.dns+'\nArchivio Docker · '+(d.archive||'nessuno attivo')+(action==='stopStorage'?'\nArresto richiesto. Aggiorna per verificare.':'');
    document.querySelector('#remote').hidden=!d.archive;
    ready=true;
    if(action==='status'&&manual)notify('recovery','Stato dei servizi aggiornato.','ok');
    if(action!=='status')notify('recovery',action==='stopStorage'?'Arresto richiesto. Aggiorna per verificare.':'Operazione completata. Verifica lo stato dei servizi.','ok');
  }catch(e){statusBox.textContent=e.message;notify('recovery',e.message,'error');}
  finally{buttons.forEach(b=>b.disabled=!ready&&b.dataset.op!=='status');}
}
buttons.forEach(b=>b.onclick=async()=>{if(b.dataset.op==='status'||await askUser(b.textContent+'?',b.previousElementSibling.textContent,'Procedi',true))act(b.dataset.op,true);});
act('status');
