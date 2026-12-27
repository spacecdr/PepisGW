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
let pendingOTA=false;
let last=0;
const dirty=()=>dirtyNetwork()||forms.some(f=>f.dataset.dirty);
window.syncOTA=()=>{
  const u=state?.ota||{};
  const locked=!!(pendingOTA||sending||working||disconnected||u.busy||state?.taskBusy||window.gwTaskBusy?.());
  $('checkOTA').disabled=locked;
  $('installOTA').hidden=!u.available;
  $('installOTA').disabled=locked||u.phase!=='ready'||dirty()||!!networkBlock('restore');
  $('openOTA').disabled=!state?.ota;
  $('otaMessage').textContent=u.busy?serviceText(u.detail):dirty()?tr('Salva o annulla le modifiche prima di installare.'):
    (u.available&&networkBlock('restore'))||serviceText(u.detail)||tr('Verifica la disponibilità di una nuova versione.');
};
window.drawOTA=s=>{
  const u=s.ota;
  if(!u)return;
  $('otaCurrent').textContent='v'+s.version;
  $('otaLatest').textContent=u.latest?'v'+u.latest:'—';
  $('otaWhen').textContent=u.checked?tr('Ultimo controllo riuscito · ')+new Date(u.checked*1000).toLocaleString(gwLocale):tr('Nessun controllo completato');
  $('otaDot').hidden=!u.available;
  if(u.busy){
    notify('ota',serviceText(u.detail),'progress');last=u.updated;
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
  }else if(last||sessionStorage.getItem('pepis-update')){
    notify('ota',serviceText(u.detail)||tr('Controllo completato.'),'ok');last=0;
    const before=sessionStorage.getItem('pepis-update');
    sessionStorage.removeItem('pepis-update');
    if(before&&before!==s.version&&u.phase==='done')setTimeout(()=>location.reload(),1800);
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
