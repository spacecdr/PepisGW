'use strict';
const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const titles = {home:tr('Panoramica'), wan:'Internet / WAN', wifi:'Wi-Fi', local:tr('Rete locale'), dns:'DNS', lte:tr('Rete mobile'), clock:tr('Sistema'),
  traffic:tr('Statistiche'),journal:tr('Registro eventi'),history:tr('Analisi avvii'),tailnet:'Tailscale',tools:tr('Diagnostica'),containers:tr('Container Docker')};
const icon = name => '<svg aria-hidden="true"><use href="/icons.svg#'+name+'"></use></svg>';
const forms = all('form[data-kind]');
let state, page, lastSync, working, reading=false, sending=false, pending=null, lastActivity=Date.now();
let jobId=sessionStorage.getItem('job');
let lastJob=sessionStorage.getItem('lastJob');
let nearby=[], choices=[], networkState='', scanId='';
function icons(){
  all('[data-icon]').forEach(node=>node.outerHTML=icon(node.dataset.icon));
}
// Preserve the version of the loaded scripts separately from the live badges.
const pageVersion=document.querySelector('.topmeta .version').textContent.trim().slice(1);
const restartingServices=u=>!!u?.busy&&['installing','verifying','rollback'].includes(u.phase);
let disconnected=false,offlineDuringOTA=false;
const connectionHint=()=>offlineDuringOTA?tr('Aggiornamento in corso'):tr('Collegamento interrotto. Ultimo stato noto.');
const bytesOf=text=>new TextEncoder().encode(text).length;
const dirtyNetwork=()=>window.gwDNSDirty?.()||forms.some(f=>f.dataset.dirty&&['lan','wifi'].includes(f.dataset.kind));
function networkBlock(kind){
  if(!['client','wifi','mode','scan','lte','lan','wan','hotdns','restore'].includes(kind))return '';
  return serviceText(state?.blocked?.[kind])||((window.gwTaskBusy?.()||state?.taskBusy)?tr('Attendi la fine dell’operazione Docker o diagnostica.'):'');
}
window.gwLanguageBusy=()=>!!(working||sending||state?.ota?.busy||state?.taskBusy||window.gwTaskBusy?.());
function syncControls(){
  if(!state)return;
  const locked=!!(working||sending||disconnected||state.ota?.busy);
  const reason=networkBlock('mode')||(dirtyNetwork()?tr('Salva o annulla prima le modifiche a Wi-Fi, DHCP e DNS.'):'');
  $('apMode').disabled=locked||!!reason||!!(state.apMode&&state.wifi&&!state.clientSSID);
  for(const id of ['homeAP','homeClient']){
    const client=id==='homeClient',active=state.wifi&&(client!==state.apMode);
    $(id).setAttribute('aria-pressed',String(active));
    $(id).disabled=locked||!!reason||active||(client&&!state.clientSSID);
  }
  const block=disconnected?connectionHint():reason||(!state.clientSSID?tr('Scegli una rete in «Rete client» per collegarti.'):'');
  $('radioBlock').textContent=block;
  $('radioBlock').hidden=!block;
  $('wifiBlocked').textContent=reason;
  $('wifiBlocked').hidden=!reason;
  $('usbGateway').disabled=$('gatewayLocal').disabled=locked;
  joinControls();
  forms.forEach(form=>{
    const why=networkBlock(form.dataset.kind);
    const save=form.querySelector('footer .primary');
    if(!save)return;
    for(const field of form.elements) field.disabled=locked||!!why;
    const valid=[...form.elements].every(el=>el.validity?.valid!==false);
    const changed=[...form.elements].some(e=>e.name&&(e.type==='checkbox'?e.checked!==state[e.name]:e.value!==String(state[e.name]??'')));
    const kind=form.dataset.kind,v=k=>form.elements.namedItem(k).value;
    const problem=kind==='lan'&&!!v('start')!==!!v('end')?tr('Compila entrambi gli indirizzi DHCP o lasciali vuoti.'):
      kind==='wifi'&&(bytesOf(v('ssid'))>32||v('ssid')!==v('ssid').trim())?tr('Nome Wi-Fi non valido. Usa al massimo 32 byte senza spazi alle estremità.'):
      kind==='wifi'&&v('password')&&!/^[ -~]{8,63}$/.test(v('password'))?tr('Usa da 8 a 63 caratteri ASCII stampabili.'):
      kind==='lte'&&(!/^[a-z0-9][a-z0-9.-]{0,99}$/i.test(v('apn'))||v('apn').split('.').some(x=>!x||x.length>63||x.startsWith('-')||x.endsWith('-')))?tr('Controlla il formato dell’APN.'):'';
    save.disabled=locked||!!why||!form.dataset.dirty||!valid||!changed||!!problem;
    form.querySelector('.reset').disabled=locked||!form.dataset.dirty;
    let hint=form.querySelector('.lockReason');
    if(!hint){hint=document.createElement('small');hint.className='lockReason';form.querySelector('footer').before(hint);}
    hint.textContent=why||(form.dataset.dirty?problem:'');hint.hidden=!hint.textContent;
  });
  window.syncSystem?.(locked);
  window.syncPower?.(locked);
  window.syncOTA?.();
  window.syncWan?.();
  window.syncDns?.(locked||!!networkBlock('hotdns'));
  window.syncTools?.(locked||!!state.taskBusy);
  window.syncSupport?.(locked||!!state.taskBusy||!!window.gwTaskBusy?.());
  $('apply').disabled=locked||!!networkBlock(pending?.kind)||(pending?.kind==='wan'&&!window.allowWan(pending.data.mode));
}
function busy(value){
  working=value;
  syncControls();
}
$('joinForm').addEventListener('input',joinControls);
$('confirm').addEventListener('beforetoggle',e=>{if(e.newState==='open')syncControls();});
function login(){
  if(state){location.reload();return;}
  $('app').hidden=true;
  $('login').hidden=false;
  $('loading').hidden=true;
  state=null;
  nearby=[]; choices=[]; networkState=''; scanId='';
  for(const key of bubbles.keys())dismiss(key);
  $('joinForm').reset();
  $('networks').replaceChildren();
  $('confirm').close();
  forms.forEach(form=>{form.reset();delete form.dataset.dirty;});
  $('auth').elements.password.focus();
}
async function request(path,data){
  const headers={'X-Pepis':'1'};
  const options={headers,signal:AbortSignal.timeout(['backup','preview','restore'].includes(path)?65000:path==='status'&&working?5500:22000)};
  if(Date.now()-lastActivity<15000) headers['X-Pepis-Active']='1';
  if(data){
    headers['Content-Type']='application/json';
    options.method='POST';
    options.body=JSON.stringify(data);
  }
  const response=await fetch('/api/'+path,options);
  const result=await response.json();
  if(response.status===401 && path!=='login') login();
  if(!response.ok) throw new Error(serviceText(result.error)||tr('Accedi per continuare.'));
  return result;
}
function show(next){
  const panes=new Map([['lan','lan'],['offers','offersCard'],['leases','leasesCard'],['join','joinForm'],['hotspot','hotSettings']]);
  const sub=panes.get(next);
  if(sub)next=['join','hotspot'].includes(next)?'wifi':'local';
  page=Object.hasOwn(titles,next)?next:'home';
  $('title').textContent=titles[page];
  $('wanQuick').hidden=page!=='home';
  $('updated').hidden=page==='home';
  Object.keys(titles).forEach(id=>$(id).hidden=page!==id);
  all('nav button').forEach(button=>{
    if(button.dataset.go===(page==='history'?'journal':page)) button.setAttribute('aria-current','page');
    else button.removeAttribute('aria-current');
  });
  syncControls();
  if(sub)document.querySelector('[data-pane="'+sub+'"]').click();
  window.gwPage?.(page);
  window.supportPage?.(page);
  window.scrollTo(0,0);
}
function mask(){
  const n=Number($('prefix').value);
  $('mask').textContent=[0,8,16,24].map(offset=>256-2**(8-Math.max(0,Math.min(8,n-offset)))).join('.');
}
$('prefix').onchange=mask;
function fill(form){
  for(const field of form.elements){
    if(!field.name) continue;
    if(field.type==='checkbox') field.checked=state[field.name];
    else field.value=state[field.name]??'';
  }
  delete form.dataset.dirty;
  if(form.dataset.kind==='lan') mask();
  syncControls();
}
function option(id,value,label){
  $(id).add(new Option(label,value));
}
function setClock(){
  if(!state) return;
  const time=new Date(state.timestamp*1000+Date.now()-lastSync);
  const opts={timeZone:state.zone,hour:'2-digit',minute:'2-digit'};
  $('localtime').textContent=time.toLocaleTimeString(gwLocale,opts);
  $('clockread').textContent=time.toLocaleString(gwLocale,{...opts,day:'numeric',month:'long',year:'numeric',second:'2-digit'});
}
function meter(symbol,label,amount,text){
  const node=document.createElement('div');
  node.innerHTML='<div class="metric"><span>'+icon(symbol)+label+'</span><span></span></div><div class="track"><div></div></div>';
  node.querySelector('span:last-child').textContent=text;
  node.querySelector('.track div').style.width=Math.min(100,Math.max(0,amount))+'%';
  return node;
}
function mobile(s){
  if(s.sim==='sim-missing') return [tr('SIM assente'),tr('Inserisci una SIM per il 4G.')];
  if(s.state==='locked') return [tr('SIM bloccata'),tr('Verifica il PIN della SIM.')];
  if(s.state==='connected') return [tr('4G connesso'),(s.operator==='--'?tr('Rete mobile'):s.operator)+(s.signal===null?'':tr(' · Segnale ')+s.signal+'%')];
  if(s.state==='failed') return [tr('Errore del modem'),s.sim==='--'?tr('Verifica la SIM.'):s.sim];
  if(s.state==='unknown') return [tr('Modem non rilevato'),tr('In attesa del modem.')];
  return [({registered:tr('Registrato'),searching:tr('Ricerca rete'),connecting:tr('Connessione…'),disabled:tr('Disattivato')})[s.state]||tr('Dati inattivi'),'APN · '+s.apn];
}
function drawRouter(s){
  const router=s.usbRouter;
  $('usbGateway').checked=$('gatewayLocal').checked=router.enabled;
  if(router.suspended||!router.port){
    $('usbSource').textContent=router.suspended?tr('USB sospesa'):tr('USB scollegata');
    $('usbDetail').textContent=tr('Nessun collegamento dati USB. Impostazioni conservate.');
    return;
  }
  if(!router.applied || !router.enabled){
    $('usbSource').textContent=!router.applied?tr('Stato da verificare'):tr('Solo gestione');
    $('usbDetail').textContent=!router.applied?tr('Impostazione non confermata. Controlla il servizio del gateway USB.'):
      (router.dnsOffered?tr('DHCP con DNS, senza gateway.'):tr('DHCP locale senza gateway né DNS.'));
    return;
  }
  const via=router.upstream==='wifi'?'Wi-Fi · '+s.clientSSID:router.upstream==='mobile'?'4G':router.upstream;
  const ready=router.port&&router.dhcp&&router.forwarding;
  $('usbSource').textContent=!ready?tr('In attesa di DHCP e inoltro'):via?tr('Uscita · ')+via:tr('Solo rete locale');
  $('usbDetail').textContent=!ready?tr('Verifica il collegamento USB e la configurazione della chiavetta.'):
    !via?tr('Per navigare attiva il 4G o il Wi-Fi client.'):
    (router.dnsOffered?tr('Condivisione attiva con DNS via DHCP.'):tr('Gateway attivo. DNS automatici USB disattivati.'));
}
function draw(s){
  const [title,detail]=mobile(s);
  $('exit').hidden=s.usb;
  $('rescue').hidden=!s.usb;
  document.querySelector('.topmeta .dot').style.background='';
  $('access').textContent=s.usb?tr('Accesso USB'):s.remote?'Tailscale · admin':'Wi-Fi · admin';
  for(const badge of all('.topmeta .version,.brand .version'))badge.textContent='v'+s.version;
  $('debian').textContent='Debian '+s.debian;
  const ap=s.apMode&&s.wifi;
  for(const [id,name] of [['homeClientName',s.clientSSID||tr('Da configurare')],['homeAPName',s.ssid]]){
    explain($(id),$(id).textContent=name);
  }
  $('hotstatus').textContent=!s.wifi?tr('Disconnesso'):ap?tr('Hotspot attivo'):tr('Client connesso');
  $('wlanip').textContent=s.wifiNet||tr('Nessun IP Wi-Fi');
  $('radioDhcp').textContent=!s.wifi?tr('DHCP Wi-Fi inattivo'):!ap?tr('DHCP dal router'):s.apDhcp?tr('Server DHCP attivo'):tr('DHCP da verificare');
  $('radioDhcp').classList.toggle('warn',ap&&!s.apDhcp);
  $('count').hidden=!ap;
  $('count').textContent=s.clients.length+(s.clients.length===1?' lease →':tr(' lease →'));
  if(ap&&!s.apDhcp&&s.job.status!=='busy')notify('ap-dhcp',tr('Hotspot attivo. Verifica il servizio DHCP prima di collegare i dispositivi.'),'warning');
  else dismiss('ap-dhcp');
  $('apMode').checked=s.apMode&&s.wifi;
  $('modeBadge').textContent=!s.wifi?tr('Disconnesso'):s.apMode?'Access point':'Client';
  $('modeInfo').textContent=!s.wifi?tr('Riattiva l’hotspot oppure scegli una rete client qui sotto.'):!s.clientSSID?tr('Nessuna rete client salvata. Usa «Connetti» qui sotto per il primo collegamento.'):s.apMode?tr('Disattiva per tornare alla rete Wi-Fi salvata.'):tr('Attiva per creare una rete Wi-Fi e condividere il 4G quando disponibile.');
  $('clientName').textContent=s.clientSSID||tr('Da configurare');
  $('apName').textContent=s.ssid;
  $('clientAddress').textContent=s.clientIP?((s.apMode || !s.wifi?tr('Ultimo IP · '):'')+s.clientIP):tr('IP automatico');
  $('apAddress').textContent=s.gateway;
  if(s.usbRouter.suspended&&!s.usb&&s.usbRouter.port)notify('usb-suspended',tr('Il collegamento dati USB risulta sospeso. Controllo automatico in corso.'),'warning');
  else dismiss('usb-suspended');
  drawRouter(s);
  window.drawWan?.(s);
  const savedState=JSON.stringify([s.apMode,s.clientSSID,s.savedNetworks]);
  if(networkState!==savedState || (s.scan && s.scan.id!==scanId)){
    networkState=savedState;
    resetNetworks();
  }
  if(!s.scan && scanId && !$('networkPass').value && !$('network').value) resetNetworks();
  const searching=s.job.kind==='scan'&&s.job.status==='busy';
  $('scan').classList.toggle('scanning',searching);
  $('scanInfo').textContent=searching?s.job.progress:scanDescription(s);
  all('.paths>div').forEach((el,i)=>el.classList.toggle('active',s.wifi && i===Number(s.apMode)));
  const saved=tr('Le modifiche saranno attive al prossimo avvio dell’hotspot. La connessione client rimane invariata.');
  $('wifiHint').textContent=s.apMode?tr('Il salvataggio riavvia l’hotspot. Ricollegati con il nome e la password scelti.'):saved;
  $('lanHint').textContent=(s.apMode && s.wifi?tr('Il salvataggio riavvia l’hotspot.'):tr('Attive al prossimo avvio dell’hotspot.'))+tr(' USB invariata · 192.168.5.1');
  document.querySelector('.eyebrow .dot').style.background=s.wifi?'':'var(--amber)';


  $('mobileState').textContent=title;
  $('mobileState').style.color=s.state==='connected'?'var(--green)':'';
  $('mobileInfo').textContent=detail;
  $('sim').textContent=title+' · '+detail;
  $('uptime').textContent=tr('Attivo da ')+Math.floor(s.uptime/3600)+' h '+Math.floor(s.uptime%3600/60)+' min';
  $('meters').replaceChildren(
    meter('cpu',tr('Memoria'),100*s.used/s.ram,s.used+' / '+s.ram+' MiB'),
    meter('server','Swap',s.swap?100*s.swapUsed/s.swap:0,s.swapUsed+' / '+s.swap+' MiB'),
    meter('hard-drive',tr('Disco libero'),100*s.free/s.disk,s.free+' / '+s.disk+' GiB'),
    meter('thermometer',tr('Temperatura'),s.temp??0,s.temp===null?tr('N/D'):s.temp+' °C'));
  $('ntp').textContent=!s.ntp?tr('Disattivata'):s.synced?tr('Orologio sincronizzato.'):tr('In attesa di sincronizzazione. Serve accesso a Internet.');
  $('systeminfo').replaceChildren();
  for(const [label,value] of [['PepisGW','v'+s.version],[tr('Controllo energia e USB'),s.awake?tr('Attivo'):tr('Da verificare')],[tr('Nome host'),s.hostname],[tr('Modello'),'UZ801'],[tr('Sistema'),'Debian '+s.debian],['Kernel',s.kernel],['USB','192.168.5.1'],['Wi-Fi',s.wifiIP||tr('Disconnesso')]]){
    const row=document.createElement('div');
    row.className='metric';
    row.innerHTML='<span></span><span></span>';
    row.firstChild.textContent=label;
    row.lastChild.textContent=value;
    $('systeminfo').append(row);
  }
  $('updated').textContent=tr('Lettura locale · ')+new Date(lastSync).toLocaleTimeString(gwLocale);
  setClock();
}
function handleJob(job){
  if(job.status==='busy'){
    const target=sessionStorage.getItem('target');
    busy(true);
    message([serviceText(job.progress),sessionStorage.getItem('notice')].filter(Boolean).join(' '));
    if(target) reconnectLink(target);
    return;
  }
  busy(false);
  if(job.id && job.id!==lastJob && (job.id===jobId || (job.recent && location.protocol==='https:'))){
    const ok=job.status==='done';
    const success=job.id===jobId&&sessionStorage.getItem('success');
    message(ok&&success?success:serviceText(job.message),ok?'ok':'error');
    if(job.kind==='hotdns'&&job.id===jobId)window.gwDnsSaved?.(ok);
    if(job.kind==='restore'&&job.id===jobId)window.afterRestore?.(ok);
    if(ok) forms.filter(f=>f.dataset.kind===sessionStorage.getItem('section')).forEach(fill);
    lastJob=job.id;
    sessionStorage.setItem('lastJob',job.id);
  } else if(jobId && job.id!==jobId){
    message(tr('La sessione è cambiata. Verifica le impostazioni rileggendo lo stato.'),'error');
  }
  jobId=null;
  for(const key of ['notice','job','section','target','success']) sessionStorage.removeItem(key);
}
async function read(manual=false){
  if(reading || sending || window.gwPowerWatching) return;
  reading=true;
  $('refresh').classList.add('spin');
  try{
    const requestedJob=jobId,priorOTA=state?.ota;
    const s=await request('status');
    if(sending || requestedJob!==jobId || window.gwPowerWatching) return;
    // A status request started before the install acknowledgement may still report 'ready'.
    if(priorOTA!==state?.ota&&state?.ota?.busy)return;
    if(window.gwObservePower?.(s.power))return;
    if(!$('zone').options.length){
      const zones=await request('zones');
      for(const zone of zones) option('zone',zone,zone.replaceAll('_',' '));
    }
    state=s;
    lastSync=Date.now();
    if(disconnected&&!offlineDuringOTA)notify('link',tr('Collegamento ristabilito.'),'ok');
    offlineDuringOTA=false;
    disconnected=false;
    $('loading').hidden=$('login').hidden=true;
    $('app').hidden=false;
    if(!page) show(location.hash.slice(1));
    draw(s);
    window.drawOTA?.(s);
    forms.filter(form=>!form.dataset.dirty).forEach(fill);
    if(manual&&!working&&!s.ota?.busy)notify('refresh',tr('Stato aggiornato.'),'ok');
    handleJob(s.job);
  }catch(e){
    if(!$('login').hidden) return;
    if(state){
      disconnected=true;
      offlineDuringOTA=!!window.gwOTARetry?.();
      syncControls();
      if(offlineDuringOTA){
        dismiss('link');
        $('access').textContent=tr('Aggiornamento in corso');
        document.querySelector('.topmeta .dot').style.background='var(--amber)';
        return;
      }
      const paused=sessionStorage.getItem('section')==='scan'&&state.apMode&&!state.usb;
      notify('link',(paused?tr('Hotspot in pausa per la scansione. Riprovo automaticamente. '):tr('Connessione interrotta. Riprovo automaticamente. '))+(sessionStorage.getItem('notice')||tr('I dati mostrati risalgono all’ultima lettura.')),'error');
      $('access').textContent='Offline';
      document.querySelector('.topmeta .dot').style.background='var(--amber)';
    }else $('loading').textContent=tr('Chiavetta non raggiungibile. Nuovo tentativo in corso…');
  }finally{
    reading=false;
    $('refresh').classList.remove('spin');
  }
}
function confirmForm(form){
  dismiss('form-draft');
  const kind=form.dataset.kind;
  const data=Object.fromEntries(new FormData(form));
  for(const el of form.elements){
    if(el.type==='checkbox') data[el.name]=el.checked;
    if(el.tagName==='SELECT' && el.name!=='zone') data[el.name]=Number(el.value);
  }
  const changes=Object.keys(data).filter(k=>k==='password'?data[k]:data[k]!==state[k]);
  if(!changes.length){
    message(tr('Nessuna modifica da salvare.'));
    window.scrollTo(0,0);
    return;
  }
  const labels={ssid:tr('Nome rete'),channel:tr('Canale'),gateway:tr('IP router'),prefix:tr('Prefisso'),start:tr('Inizio DHCP'),end:tr('Fine DHCP'),dns1:tr('DNS primario'),dns2:tr('DNS secondario'),auto:tr('Connessione automatica'),apn:'APN',ntp:'NTP',zone:tr('Fuso orario')};
  const lines=changes.map(k=>{
    if(k==='password') return tr('La password Wi-Fi verrà sostituita.');
    return labels[k]+' → '+(typeof data[k]==='boolean'?(data[k]?tr('Sì'):'No'):data[k]||tr('Automatico'));
  });
  let notice=tr('Applicazione in corso…');
  if(kind==='wifi'||kind==='lan'){
    const address=data.gateway||state.gateway;
    notice=state.apMode?tr('Riconnettiti a ')+(data.ssid||state.ssid)+tr(' e apri https://')+address+tr('/ oppure usa la porta USB.'):tr('Le modifiche saranno usate al prossimo avvio dell’hotspot. La rete client resta attiva.');
    lines.push('\n'+notice);
  }
  if(state.remote&&kind!=='clock')lines.push(tr('La sessione Tailscale potrebbe interrompersi. Assicurati di avere una seconda via di accesso.'));
  if(kind==='lte') lines.push(tr('\nLa connessione dati può interrompersi.'));
  $('summary').textContent=lines.join('\n');
  $('question').textContent=tr('Applicare le modifiche?');
  pending={data,kind,notice};
  $('confirm').showModal();
}
function selectedNetwork(){
  const value=$('networks').value;
  if(value==='manual') return {ssid:$('network').value,kind:$('security').value,manual:true};
  return value?choices[Number(value)]:null;
}
function joinControls(){
  const n=selectedNetwork();
  const disabled=working||sending||disconnected||state.ota?.busy;
  for(const field of $('joinForm').elements) field.disabled=!!disabled;
  for(const opt of $('networks').options)opt.disabled=opt.value!==''&&opt.value!=='manual'&&choices[Number(opt.value)]?.kind==='unsupported';
  const key=$('networkPass').value;
  const validKey=(!key && n?.saved)||['open'].includes(n?.kind)||(bytesOf(key)>=8&&bytesOf(key)<=63)||(n?.kind==='psk'&&/^[a-f0-9]{64}$/i.test(key));
  $('connect').disabled=!!disabled||forms.some(f=>f.dataset.dirty)||!n||n.kind==='unsupported'||!n.ssid||bytesOf(n.ssid)>32||!validKey||!!networkBlock('client')||!!dirtyNetwork();
  $('scan').disabled=!!disabled||!!networkBlock('scan');
  explain($('connect'),networkBlock('client')||(dirtyNetwork()||forms.some(f=>f.dataset.dirty)?tr('Salva o annulla prima le modifiche.'):''));
  explain($('scan'),networkBlock('scan'));
  all('#manualFields input,#manualFields select').forEach(el=>el.disabled=!!disabled||!n?.manual);
  all('#joinKey input,#joinKey button').forEach(el=>el.disabled=!!disabled||$('joinKey').hidden);
  $('network').required=!!n?.manual;
  $('networkPass').required=!!n && ['psk','sae'].includes(n.kind)&&!n.saved;
}
function networkChanged(){
  const n=selectedNetwork();
  $('manualFields').hidden=!n?.manual;
  $('manualJoin').hidden=!!n?.manual;
  $('joinKey').hidden=!n||!['psk','sae'].includes(n.kind);
  $('networkPass').value='';
  $('networkPass').type='password';
  const eye=$('networkPass').nextElementSibling;
  eye.innerHTML=icon('eye');
  eye.setAttribute('aria-label',tr('Mostra password'));
  $('keyHelp').textContent=n?.saved?tr('Lascia vuoto per usare la password salvata. Inseriscine una nuova per aggiornarla.'):tr('Inserisci la password del Wi-Fi a cui vuoi collegarti.');
  $('joinHelp').hidden=!n;
  if(n) $('joinHelp').textContent=n.kind==='unsupported'?tr('Tipo di sicurezza non supportato. Scegli una rete personale.'):
    n.kind==='open'?tr('Rete aperta senza cifratura. Collegati solo se conosci la rete.'):
    state?.apMode?tr('La connessione disattiverà l’hotspot e passerà alla modalità client.'):tr('La chiavetta proverà la rete scelta. Se non riesce a collegarsi, tenterà di tornare alla rete precedente.');
  joinControls();
}
function listNetworks(){
  const saved=state.savedNetworks;
  choices=nearby.map(n=>({...n,saved:saved.some(s=>s.ssid===n.ssid && s.secure===(n.kind!=='open'))}));
  for(const s of saved){
    if(!choices.some(n=>n.ssid===s.ssid)) choices.push({...s,saved:true,kind:s.secure?'psk':'open'});
  }
  $('networks').replaceChildren();
  option('networks','',tr('Scegli una rete…'));
  choices.forEach((n,i)=>{
    const note=n.ssid===state.clientSSID && !state.apMode && state.wifi?tr('Connessa'):n.saved?tr('Salvata'):'';
    const signal=n.signal==null?'':n.signal+'%';
    option('networks',String(i),[n.ssid,note,signal,n.kind==='open'?tr('Aperta'):n.security].filter(Boolean).join(' · '));
  });
  option('networks','manual',tr('Inserisci il nome manualmente…'));
  $('networks').value=choices.length?'':'manual';
  networkChanged();
}
function resetNetworks(){
  nearby=state.scan?.networks||[];
  scanId=state.scan?.id||'';
  $('firstJoin').hidden=true;
  $('network').value='';
  $('security').value='psk';
  $('hiddenSSID').checked=false;
  $('scanInfo').className='';
  $('scanInfo').textContent=scanDescription(state);
  listNetworks();
}
$('networks').onchange=$('security').onchange=networkChanged;
$('joinForm').onreset=e=>{e.preventDefault();if(state){resetNetworks();notify('join-reset',tr('Scelta della rete annullata.'),'ok');}else $('networkPass').value='';};
function scanDescription(s){
  const count=nearby.length;
  const age=s.scan?.age||0;
  const when=age<60?tr('meno di un minuto fa'):Math.floor(age/60)+tr(' min fa');
  const recent=s.scan?(count===1?tr('Una rete rilevata '):count+tr(' reti rilevate '))+when+'. ':'';
  return recent+(s.apMode?tr('Puoi scegliere una rete o inserirla a mano senza interrompere l’hotspot. Una nuova scansione lo sospende per qualche secondo.'):tr('Seleziona una rete o inserisci il nome manualmente.'));
}
$('manualJoin').onclick=()=>{
  $('networks').value='manual';
  networkChanged();
  $('network').focus();
};
$('scan').onclick=()=>{
  if(working||sending||!state) return;
  const pauseAP=state.apMode && state.wifi;
  const notice=pauseAP&&!state.usb?
    tr('Ricollegati a «')+state.ssid+tr('» se necessario. Lascia aperta la pagina oppure torna su https://')+state.gateway+tr('/#wifi per vedere le reti.'):
    tr('Ricerca in corso. I risultati appariranno in Rete client.');
  pending={kind:'scan',data:{pauseAP},notice};
  if(!pauseAP) return apply();
  $('question').textContent=tr('Aggiornare le reti Wi-Fi?');
  $('summary').textContent=tr('La chiavetta sospenderà «')+state.ssid+tr('» per alcuni secondi e lo riattiverà dopo la ricerca. I dispositivi collegati perderanno temporaneamente il Wi-Fi.\n\n')+notice+tr('\n\nI risultati restano disponibili per 15 minuti. Per evitare la pausa, annulla e inserisci la nuova rete a mano.');
  $('confirm').showModal();
};
$('joinForm').onsubmit=e=>{
  e.preventDefault();
  const n=selectedNetwork();
  if(!n||$('connect').disabled||working||sending||n.kind==='unsupported') return;
  if(forms.some(f=>f.dataset.dirty)){
    message(tr('Salva o annulla le altre modifiche prima di cambiare rete.'),'error');
    window.scrollTo(0,0);
    return;
  }
  const password=n.kind==='open'?'':$('networkPass').value;
  const security=n.saved&&!password?'saved':n.kind;
  const data={network:n.ssid,security,password,hidden:!!n.manual&&$('hiddenSSID').checked};
  const notice=state.remote?tr('Tailscale potrebbe disconnettersi. Verifica di avere un accesso locale.'):state.usb?tr('Resta collegato via USB per seguire la connessione e leggere il nuovo IP.'):
    tr('Collegati a «')+n.ssid+tr('» e cerca ')+state.hostname+tr(' tra i dispositivi del router per conoscere il nuovo IP.')+(state.apMode?tr(' Se il tentativo fallisce, ricollegati a «')+state.ssid+tr('» e riapri https://')+state.gateway+'/#wifi.':'');
  $('question').textContent=tr('Collegare la chiavetta a «')+n.ssid+tr('»?');
  $('summary').textContent=(state.apMode?tr('L’hotspot verrà spento. '):'')+(n.kind==='open'?tr('Rete aperta senza cifratura. '):'')+notice+tr('\n\nLa rete sarà salvata dopo la connessione. Se il tentativo fallisce, la chiavetta proverà a ripristinare la rete precedente.');
  pending={kind:'client',data,notice};
  $('confirm').showModal();
};
$('usbGateway').onchange=$('gatewayLocal').onchange=e=>{
  const enabled=e.target.checked;
  $('usbGateway').checked=$('gatewayLocal').checked=state.usbRouter.enabled;
  const notice=tr('Rinnova il DHCP sul computer o ricollega la chiavetta per aggiornare la rete.');
  $('question').textContent=enabled?tr('Attivare il gateway USB?'):tr('Disattivare il gateway USB?');
  const effect=enabled?tr('Il computer potrà usare la chiavetta come gateway anche in assenza di Internet.'):
    tr('La chiavetta interromperà subito il traffico Internet via USB. Le impostazioni DNS rimangono invariate.');
  $('summary').textContent=effect+'\n\n'+notice+tr(' Il pannello resta su 192.168.5.1. La scelta vale per tutti i computer e resta salvata dopo il riavvio.');
  pending={kind:'usb',data:{enabled},notice};
  $('confirm').showModal();
};
$('homeClient').onclick=()=>requestWifiMode(false);
$('homeAP').onclick=()=>requestWifiMode(true);
$('apMode').onchange=()=>requestWifiMode($('apMode').checked);
function requestWifiMode(apMode){
  $('apMode').checked=state.apMode&&state.wifi;
  if(!apMode&&!state.clientSSID){
    const n=selectedNetwork();
    if(n?.ssid && n.kind!=='unsupported' && (!$('networkPass').required||$('networkPass').value)){
      $('joinForm').requestSubmit($('connect'));
      return;
    }
    document.querySelector('[data-pane="joinForm"]').click();
    $('firstJoin').textContent=tr('Scegli una rete dall’elenco, premi «Cerca reti» o inserisci il nome Wi-Fi. Compila la password e premi «Connetti» per passare in modalità client.');
    $('firstJoin').hidden=false;
    $('joinForm').scrollIntoView({block:'center'});
    const field=n?.ssid&&$('networkPass').required?'networkPass':$('networks').value==='manual'?'network':'networks';
    $(field).focus({preventScroll:true});
    return;
  }
  if(window.gwDNSDirty?.() || forms.some(f=>f.dataset.dirty && ['wifi','lan'].includes(f.dataset.kind))){
    message(tr('Salva o annulla le modifiche a Wi-Fi, Rete locale e DNS prima di cambiare modalità.'),'error');
    window.scrollTo(0,0);
    return;
  }
  const dhcp=apMode?tr('La chiavetta assegnerà gli IP via DHCP ai dispositivi Wi-Fi.'):tr('Il router assegnerà l’IP alla chiavetta. Si fermerà il DHCP dell’hotspot.');
  const address=apMode?state.gateway:state.clientIP;
  const network=apMode?state.ssid:state.clientSSID;
  const url=address?'https://'+address+'/':'';
  const next=apMode?tr('Apri ')+url:(url?tr('Ultimo indirizzo · ')+url+tr(' Il router può assegnarne uno diverso.'):tr('Controlla nel router l’indirizzo assegnato.'));
  const notice=state.remote?tr('Il cambio può interrompere la sessione Tailscale. Verifica prima di avere un accesso locale.'):state.usb?tr('Resta collegato via USB per seguire il cambio.'):tr('Il Wi-Fi si disconnetterà. Collegati a «')+network+tr('». ')+next;
  const sim=apMode?(state.sim==='sim-missing'?tr('\nSenza SIM l’hotspot funzionerà solo in locale.'):tr('\nIn hotspot l’unica uscita è il 4G. Se collegato, consumerà dati anche se in modalità client usi solo Wi-Fi.')):tr('\nVerrà ripristinata la preferenza Internet della modalità client.');
  $('question').textContent=apMode?tr('Attivare l’access point?'):tr('Tornare in modalità client?');
  $('summary').textContent=tr('Rete di destinazione · ')+network+'\n'+dhcp+tr(' Il DHCP USB resta invariato.\n')+notice+sim+tr('\n\nLa scelta resta attiva dopo il riavvio. Se la connessione fallisce, la chiavetta proverà a ripristinare la rete precedente.');
  pending={kind:'mode',data:{apMode},notice,target:state.usb?'':url};
  $('confirm').showModal();
}
function reconnectLink(target){
  if(!/^https:\/\/[0-9.]+\/$/.test(target)) return;
  const link=document.createElement('a');
  link.href=target;
  link.textContent=tr('Apri il nuovo indirizzo');
  const box=document.querySelector('#bubbles [data-key="settings"] .bubbleText');
  if(box&&!box.querySelector('a'))box.append(link);
}
async function apply(action=pending){
  if(!action) return;
  const {kind,data,notice,target,success}=action;
  if(disconnected||working||sending||state.ota?.busy||networkBlock(kind)||(kind==='wan'&&!window.allowWan(data.mode))){
    $('confirm').close();
    message(tr('Stato cambiato. Controlla la disponibilità e riprova.'),'error');
    return;
  }
  $('confirm').close();
  if(kind!=='scan'&&kind!=='hotdns') window.scrollTo(0,0);
  sending=true;
  busy(true);
  message(tr('Invio e controllo dei valori…'));
  try{
    const job=await request(kind,data);
    if(kind==='client') $('networkPass').value='';
    jobId=job.id;
    if(success)sessionStorage.setItem('success',success);else sessionStorage.removeItem('success');
    sessionStorage.setItem('job',jobId);
    sessionStorage.setItem('notice',notice);
    sessionStorage.setItem('section',kind);
    message(notice);
    if(kind==='scan'){
      $('scanInfo').textContent=notice;
      $('scan').classList.add('scanning');
    }
    const destination=state.remote?'':target||(!state.usb && state.apMode && kind==='lan' && state.gateway!==data.gateway?'https://'+data.gateway+'/':'');
    if(destination){
      sessionStorage.setItem('target',destination);
      reconnectLink(destination);
    }
    setTimeout(()=>read(),1500);
    return true;
  }catch(e){
    busy(false);
    message(e.message==='Failed to fetch'?tr('Esito da verificare. ')+notice:e.message,'error');
    if(kind==='scan') $('scanInfo').textContent=e.message;
    return false;
  }finally{sending=false;syncControls();}
}
for(const form of forms){
  form.querySelector('footer').innerHTML='<button type="button" class="reset">' + tr('Annulla') + '</button><button class="primary">'+icon('save')+tr('Salva modifiche')+'</button>';
  form.oninput=()=>{if(!form.dataset.dirty)notify('form-draft',tr('Modifiche in attesa. Premi «Salva modifiche» per applicarle.'));form.dataset.dirty='yes';syncControls();};
  form.querySelector('.reset').onclick=()=>{dismiss('form-draft');fill(form);message(tr('Valori ripristinati.'),'ok');window.scrollTo(0,0);};
  form.onsubmit=e=>{e.preventDefault();confirmForm(form);};
}
for(let n=0;n<=11;n++) option('channel',n,n||tr('Automatico'));
for(let n=16;n<=28;n++) option('prefix',n,'/'+n);
all('[data-go]').forEach(button=>button.onclick=()=>location.hash=button.dataset.go);
all('.eye').forEach(button=>button.onclick=()=>{
  const input=button.previousElementSibling;
  const show=input.type==='password';
  input.type=show?'text':'password';
  button.innerHTML=icon(show?'eye-off':'eye');
  button.setAttribute('aria-label',show?tr('Nascondi password'):tr('Mostra password'));
});
$('cancel').onclick=()=>$('confirm').close();
$('confirm').onclose=()=>pending=null;
$('apply').onclick=()=>apply();
$('refresh').onclick=()=>{read(true);window.gwPage?.(page);window.supportPage?.(page);};
$('exit').onclick=async()=>{
  try{await request('logout',{});location.reload();}
  catch{message(tr('Disconnessione non riuscita. Riprova.'),'error');}
};
$('auth').onsubmit=async e=>{
  e.preventDefault();
  const button=$('auth').querySelector('.primary');
  button.disabled=true;
  $('authmsg').textContent=tr('Verifica in corso…');
  try{
    await request('login',Object.fromEntries(new FormData($('auth'))));
    $('authmsg').textContent='';
    dismiss('login');
    $('auth').reset();
    $('login').hidden=true;
    $('loading').hidden=false;
    await read();
    if(state)notify('login',tr('Accesso effettuato.'),'ok');
  }catch(error){$('authmsg').textContent=error.message;notify('login',error.message,'error');}
  finally{button.disabled=false;}
};
window.onhashchange=()=>show(location.hash.slice(1));
for(const event of ['pointerdown','keydown']) document.addEventListener(event,()=>lastActivity=Date.now());
icons();
read();
setInterval(setClock,1000);
setInterval(()=>{if($('login').hidden && (working || state?.ota?.busy || !state || (!document.hidden && Date.now()-lastSync>9000))) read();},2500);
