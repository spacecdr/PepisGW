'use strict';
(()=>{
let importing=false,submitting=false;
function lock(on){
  submitting=on;
  for(const id of ['credentials','archive']){
    $(id).querySelectorAll('input,button').forEach(el=>el.disabled=on);
    $(id).oncancel=e=>{if(submitting)e.preventDefault();};
  }
  syncControls();
}
window.syncSystem=locked=>{
  const busy=locked||submitting;
  $('openPassword').disabled=$('openArchive').disabled=busy;
  const password=$('newPass').value;
  const warning=password.length<12?tr('Usa almeno 12 caratteri.'):password===$('currentPass').value?tr('Scegli una password diversa.'):
    password!==$('repeatPass').value?tr('Le password non coincidono.'):'';
  $('passHelp').textContent=warning;
  $('savePassword').disabled=busy||!$('currentPass').value||!!warning;
  const secret=$('archivePass').value;
  const reason=dirtyNetwork()||forms.some(f=>f.dataset.dirty)?tr('Salva o annulla le modifiche in sospeso.'):
    importing&&networkBlock('restore')||(!importing&&secret.length>=12&&secret!==$('archiveRepeat').value?tr('Le passphrase non coincidono.'):
    secret.length<12?tr('Usa almeno 12 caratteri.'):importing&&!$('archiveFile').files.length?tr('Scegli un archivio PepisGW.'):'');
  $('archiveHelp').textContent=reason||(!importing?tr('Conserva la passphrase. Senza di essa il backup non è recuperabile.'):tr('Prima del ripristino vedrai un riepilogo.'));
  $('archiveAction').disabled=busy||!!reason;
};
for(const id of ['changePassword','archiveForm'])$(id).oninput=()=>window.syncSystem(working||sending||disconnected);
$('openPassword').onclick=()=>{$('credentials').showModal();syncControls();};
$('cancelPassword').onclick=()=>$('credentials').close();
$('credentials').onclose=()=>{$('changePassword').reset();dismiss('password-error');};
$('changePassword').onsubmit=async e=>{
  e.preventDefault();
  if($('savePassword').disabled)return;
  lock(true);dismiss('password-error');
  notify('account',tr('Verifica della password…'),'progress');
  try{
    await request('password',{current:$('currentPass').value,new:$('newPass').value});
    $('credentials').close();
    notify('account',tr('Password admin aggiornata. Altre sessioni chiuse.'),'ok');
  }catch(error){dismiss('account');notify('password-error',error.message,'error');}
  finally{lock(false);}
};
function tab(restore){
  importing=restore;
  $('archiveForm').reset();
  $('importFields').hidden=!restore;
  $('repeatLabel').hidden=restore;
  $('fileName').textContent='';
  $('archiveAction').textContent=restore?tr('Verifica backup'):tr('Scarica backup');
  $('exportTab').setAttribute('aria-pressed',String(!restore));
  $('importTab').setAttribute('aria-pressed',String(restore));
  dismiss('archive-error');syncControls();
}
$('exportTab').onclick=()=>tab(false);
$('importTab').onclick=()=>tab(true);
$('openArchive').onclick=()=>{tab(false);$('archive').showModal();};
$('cancelArchive').onclick=()=>$('archive').close();
$('archive').onclose=()=>{$('archiveForm').reset();dismiss('archive-error');};
$('chooseFile').onclick=()=>$('archiveFile').click();
$('archiveFile').onchange=()=>{
  $('fileName').textContent=$('archiveFile').files[0]?.name||'';
  syncControls();
};
window.afterRestore=ok=>{if(ok){window.gwDnsSaved?.(true);resetNetworks();}};
$('archiveForm').onsubmit=async e=>{
  e.preventDefault();
  if($('archiveAction').disabled)return;
  const data={password:$('archivePass').value,includeUSB:$('includeUSB').checked};
  const file=$('archiveFile').files[0];
  lock(true);dismiss('archive-error');
  notify('archive-action',importing?tr('Verifica dell’archivio…'):tr('Creazione del backup cifrato…'),'progress');
  try{
    if(!importing){
      const backup=await request('backup',data);
      const link=document.createElement('a');
      link.href=URL.createObjectURL(new Blob([backup.archive],{type:'application/octet-stream'}));
      link.download='PepisGW-'+state.hostname+'-'+new Date().toISOString().slice(0,10)+'.pepisgw';
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000);
      $('archive').close();
      notify('archive-action',tr('Backup cifrato creato. Download avviato.'),'ok');
      return;
    }
    if(!file?.size||file.size>480000)throw Error(tr('Dimensione dell’archivio non valida.'));
    data.archive=(await file.text()).trim();
    const p=data.preview=await request('preview',data);
    dismiss('archive-action');
    const info=[p.host+' · v'+p.version+' · '+new Date(p.created*1000).toLocaleString(gwLocale),
      (p.ap?'Hotspot':'Client')+' · '+p.network+' · '+p.profiles+tr(' profili Wi-Fi'),
      p.zones+tr(' zone · ')+p.records+tr(' record · ')+p.leases+tr(' prenotazioni'),
      tr('USB · gateway ')+(p.usb?tr('attivo'):tr('spento'))+' · DNS '+(p.usbDNS?tr('distribuiti'):tr('disattivati')),
      p.bindAccess?tr('Accesso BIND dal client autorizzato.'):tr('Accesso BIND dal client disattivato.')].join('\n');
    if(!p.changes.length){
      notify('archive-action',tr('Archivio verificato. La configurazione è già aggiornata.'),'ok');
      return;
    }
    if(!await askUser(tr('Ripristinare la configurazione?'),info+tr('\n\nModifiche · ')+p.changes.map(tr).join(', ')+
      tr('\n\nLa connessione può interrompersi. Mantieni alimentata la chiavetta. In caso di difficoltà usa la porta USB.'),tr('Ripristina'),true))return;
    if(working||disconnected||networkBlock('restore'))throw Error(tr('Stato cambiato. Controlla la rete e riprova.'));
    $('archive').close();
    await apply({kind:'restore',data,notice:tr('Ripristino in corso. Mantieni la chiavetta alimentata. Accesso USB su 192.168.5.1.')});
  }catch(error){dismiss('archive-action');notify('archive-error',error.message,'error');}
  finally{lock(false);}
};
if(state)syncControls();
})();

(()=>{
let pendingOTA=false,reloading=false;
let retryMessage='';
let offlineSince=0;
window.gwOTARetry=()=>{
  const ota=state?.ota;
  if(!ota?.busy||(ota.phase==='checking'&&!ota.requested&&!sessionStorage.getItem('pepis-update')))return false;
  if(!offlineSince)offlineSince=performance.now();
  const slow=performance.now()-offlineSince>90000;
  const detail=slow?tr('Il pannello non risponde da oltre 90 secondi. Riprovo automaticamente. Mantieni alimentata la chiavetta.'):
    tr('Aggiornamento in corso. Attendo la risposta del pannello. Mantieni alimentata la chiavetta.');
  retryMessage=$('otaMessage').textContent=detail;
  notify('ota',detail,slow?'warning':'progress',true);
  return true;
};
let last=0;
const dirty=()=>dirtyNetwork()||forms.some(f=>f.dataset.dirty);
window.syncOTA=()=>{
  const u=state?.ota||{};
  const locked=!!(pendingOTA||sending||working||disconnected||u.busy||state?.taskBusy||window.gwTaskBusy?.());
  $('checkOTA').disabled=locked;
  $('installOTA').hidden=!u.available;
  $('installOTA').disabled=locked||u.phase!=='ready'||dirty()||!!networkBlock('restore');
  $('openOTA').disabled=!state?.ota;
  $('otaMessage').textContent=u.busy?(retryMessage||serviceText(u.detail)):dirty()?tr('Salva o annulla le modifiche prima di installare.'):
    (u.available&&networkBlock('restore'))||serviceText(u.detail)||tr('Verifica la disponibilità di una nuova versione.');
};
window.drawOTA=s=>{
  const u=s.ota;
  if(!u)return;
  offlineSince=0;retryMessage='';
  $('otaCurrent').textContent='v'+s.version;
  $('otaLatest').textContent=u.latest?'v'+u.latest:'—';
  $('otaWhen').textContent=u.checked?tr('Ultimo controllo riuscito · ')+new Date(u.checked*1000).toLocaleString(gwLocale):tr('Nessun controllo completato');
  $('otaDot').hidden=!u.available||u.busy;
  const completed=sessionStorage.getItem('pepis-ota-completed');
  if(completed)sessionStorage.removeItem('pepis-ota-completed');
  if(u.busy){
    dismiss('link');
    notify('ota',serviceText(u.detail),'progress');last=u.updated||1;
  }else if(u.phase==='error'){
    sessionStorage.removeItem('pepis-update');last=0;
    notify('ota',serviceText(u.detail),'error');
  }else if(u.available){
    last=0;
    notify('ota',tr('È disponibile PepisGW ')+u.latest+tr('. Apri Sistema → Aggiornamenti.'),'info',true);
    const box=document.querySelector('[data-key="ota"] .bubbleText');
    if(box&&!box.querySelector('button')){
      const button=document.createElement('button');
      button.textContent=tr('Vedi aggiornamento →');button.className='text';
      button.onclick=()=>{dismiss('ota',true);location.hash='clock';if(!$('updates').open)$('updates').showModal();};
      box.append(button);
    }
  }else{
    // A restart may skip intermediate polls or end the original admin session.
    const changed=s.version!==pageVersion;
    if((completed===s.version&&u.phase==='done')||last||sessionStorage.getItem('pepis-update')||(u.phase==='done'&&bubbles.get('ota')?.kind==='error')){
      notify('ota',serviceText(u.detail)||tr('Controllo completato.'),'ok');
      last=0;
      sessionStorage.removeItem('pepis-update');
    }
    if(!reloading&&changed&&!dirty()&&!document.querySelector('dialog[open]:not(#updates)')){
      reloading=true;
      setTimeout(()=>{
        if(dirty()||document.querySelector('dialog[open]:not(#updates)')||state?.ota?.busy){
          reloading=false;
          return;
        }
        if(u.phase==='done')sessionStorage.setItem('pepis-ota-completed',s.version);
        location.reload();
      },1800);
    }
  }
  window.syncOTA();
};
async function run(action){
  const version=state.ota.latest;
  if(action==='install'){
    if(!await askUser(tr('Installare PepisGW ')+version+'?',tr('Il pannello e i servizi di rete verranno riavviati. Mantieni alimentata la chiavetta. Si consiglia di salvare un backup prima di procedere.'),tr('Installa')))return;
    if($('installOTA').disabled||version!==state.ota.latest)return;
    sessionStorage.setItem('pepis-update',state.version);
  }
  pendingOTA=true;window.syncOTA();
  notify('ota',tr('Contatto GitHub…'),'progress');
  try{
    state.ota=await request('ota',{action,version});
    last=Date.now();
    drawOTA(state);
    setTimeout(()=>read(),1600);
  }catch(e){sessionStorage.removeItem('pepis-update');notify('ota',e.message,'error');}
  finally{pendingOTA=false;syncControls();}
}
$('openOTA').onclick=()=>{$('updates').showModal();window.syncOTA();};
$('closeOTA').onclick=()=>$('updates').close();
$('checkOTA').onclick=()=>run('check');
$('installOTA').onclick=()=>run('install');
if(state)drawOTA(state);
})();

(()=>{
const dialog=$('powerStatus');
const buttons={reboot:$('restartDevice'),poweroff:$('stopDevice')};
const failed=tr('Richiesta non riuscita. Controlla il registro di sistema.');
let submitting=false;
function blocked(){
  if(!state?.power?.boot||disconnected)return connectionHint();
  if(restartingServices(state.ota))return tr('Aggiornamento in corso');
  if(working||sending||submitting||window.gwPowerWatching||state.job?.status==='busy'||
     state.taskBusy||state.ota?.busy||window.gwTaskBusy?.())return tr('Attendi la fine delle operazioni in corso.');
  if(dirtyNetwork()||forms.some(f=>f.dataset.dirty))return tr('Salva o annulla le modifiche in sospeso.');
  return '';
}
window.syncPower=()=>{
  const reason=blocked();
  for(const button of Object.values(buttons)){
    button.disabled=!!reason;
    explain(button,reason);
  }
  $('powerHint').hidden=!reason;
  $('powerHint').textContent=reason;
};
$('powerReload').onclick=()=>location.reload();
dialog.oncancel=e=>e.preventDefault();

async function watch({action,boot}){
  if(window.gwPowerWatching)return;
  window.gwPowerWatching=true;
  const reboot=action==='reboot';
  dialog.dataset.action=action;
  dialog.querySelector('use').setAttribute('href','/icons.svg#'+(reboot?'restart':'power'));
  $('powerTitle').textContent=reboot?tr('Riavvio in corso…'):tr('Spegnimento richiesto');
  const message=$('powerMessage');
  message.textContent=reboot?tr('Mantieni alimentata la chiavetta. Il pannello proverà a riconnettersi.'):
    tr('Richiesta accettata. Attendi che la chiavetta si spenga prima di scollegarla.');
  $('powerReload').hidden=true;
  dialog.showModal();
  dismiss('power');
  dismiss('link');
  const start=Date.now();
  let misses=0;
  while(Date.now()-start<150000){
    await new Promise(resolve=>setTimeout(resolve,3000));
    if(Date.now()-start>12000)$('powerReload').hidden=false;
    try{
      const response=await fetch('/api/status',{cache:'no-store',signal:AbortSignal.timeout(4500)});
      // A restart ends Wi-Fi and Tailscale sessions. Return to the sign-in screen.
      if(response.status===401){location.reload();return;}
      if(!response.ok)throw Error();
      const next=(await response.json()).power;
      if(!next?.boot)throw Error();
      if(next.boot!==boot){
        sessionStorage.setItem('pepis-restarted',next.boot);
        location.reload();
        return;
      }
      if(!next.action){
        window.gwPowerWatching=false;
        dialog.close();
        notify('power',failed,'error');
        read();
        return;
      }
      misses=0;
    }catch{
      if(++misses>=2&&!reboot){
        message.textContent=tr('Collegamento interrotto. Verifica lo spegnimento della chiavetta prima di scollegarla.');
        $('powerReload').hidden=false;
        return;
      }
    }
  }
  $('powerTitle').textContent=tr('Stato da verificare');
  message.textContent=tr('La chiavetta non risponde. Controlla il collegamento e l’indirizzo IP, oppure usa la porta USB.');
  $('powerReload').hidden=false;
}
window.gwObservePower=power=>{
  if(power?.action){watch(power);return true;}
  if(power?.boot&&sessionStorage.getItem('pepis-restarted')===power.boot){
    sessionStorage.removeItem('pepis-restarted');
    notify('power',tr('Riavvio completato. Chiavetta di nuovo online.'),'ok');
  }
  return false;
};
for(const [action,button] of Object.entries(buttons)){
  button.onclick=async()=>{
    if(blocked())return;
    const reboot=action==='reboot',boot=state.power.boot;
    const question=reboot?tr('Riavviare la chiavetta?'):tr('Spegnere la chiavetta?');
    const consequence=reboot?tr('Mantieni alimentata la chiavetta. Al termine potrebbe essere necessario accedere di nuovo.'):
      tr('Per riaccenderla dovrai scollegare e ricollegare l’alimentazione.');
    const detail=state.hostname+' · '+tr('Si interromperanno la rete, il pannello e i container in esecuzione.')+'\n\n'+consequence;
    if(!await askUser(question,detail,reboot?tr('Riavvia'):tr('Spegni'),true))return;
    const reason=blocked();
    if(reason||state.power.boot!==boot){
      notify('power',reason||tr('La chiavetta è stata riavviata. Ricarica il pannello.'),'warning');
      return;
    }
    submitting=true;
    window.syncPower();
    notify('power',tr('Invio della richiesta…'),'progress');
    try{
      const ack=await request('power',{action,confirm:action,boot});
      watch(ack);
    }catch(e){
      const uncertain=e.name==='TimeoutError'||e.name==='TypeError';
      notify('power',uncertain?tr('Esito incerto. Controlla lo stato prima di riprovare.'):e.message,'error');
      read();
    }finally{
      submitting=false;
      window.syncPower();
    }
  };
}
if(state)window.syncPower();
})();
