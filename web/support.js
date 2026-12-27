'use strict';
(()=>{
let report,busy=false,index=0,rows=[];
const fmt=t=>t?new Date(t*1000).toLocaleString(gwLocale,{dateStyle:'short',timeStyle:'medium'}):'—';
const title=b=>b.index===0?tr('Attuale'):b.index===-1?tr('Precedente'):b.index===null?tr('Archivio'):tr('Avvio ')+b.index;
function describe(s){
  const flags=Object.entries(s.services||{}).filter(([,v])=>v.startsWith('failed')||!v.endsWith('/0')).map(([name,v])=>name+' '+v);
  return [serviceText(s.event),'USB '+s.usb,'Wi-Fi '+(s.ap?'AP':s.net.wlan0||'—'),'WAN '+s.wan,
    s.online===false?tr('verifica fallita'):s.online?'online':'',s.ramMiB+tr(' MiB liberi'),
    s.tempC!==null?s.tempC+' °C':'',...s.alerts,...flags].filter(Boolean).join(' · ');
}
function present(){
  const count=innerWidth<620?3:innerHeight<720?4:6;
  const pages=Math.max(1,Math.ceil(rows.length/count));
  index=Math.max(0,Math.min(index,pages-1));
  $('bootEvents').replaceChildren(...rows.slice(index*count,(index+1)*count).map(r=>{
    const b=document.createElement('button'),dt=document.createElement('time'),text=document.createElement('span');
    dt.textContent=fmt(r.time);text.textContent=r.text;b.append(dt,text);
    if(r.label)b.className='warn';
    b.onclick=()=>{
      $('logHeading').textContent=serviceText(r.label||r.event);
      $('logMeta').textContent=fmt(r.time);
      $('logMessage').textContent=r.label?(r.unit+tr(' · Verifica il registro di questo avvio.')):
        describe(r)+'\nUptime '+r.uptime+tr(' s · Disco libero ')+r.freeMiB+tr(' MiB · Swap libera ')+r.swapMiB+' MiB\n'+
        'DNS '+r.dns+' · Watchdog '+(r.watchdog||'—')+tr(' · File pstore ')+r.pstore+'\n'+
        tr('Pannello · ')+Object.entries(r.web||{}).map(([k,v])=>k+' '+v).join(', ')+'\n'+
        Object.entries(r.services).map(([k,v])=>k+' · '+v).join('\n')+tr('\nStato / riavvii automatici');
      $('detailLog').showModal();
    };
    return b;
  }));
  $('bootPages').hidden=pages===1;
  $('bootPages').replaceChildren();
  for(const delta of [-1,0,1]){
    const b=document.createElement(delta?'button':'span');
    b.textContent=delta<0?'‹':delta>0?'›':tr('Pagina ')+(index+1)+tr(' di ')+pages;
    if(delta){b.disabled=index+delta<0||index+delta>=pages;b.onclick=()=>{index+=delta;present();};b.setAttribute('aria-label',delta>0?tr('Pagina successiva'):tr('Pagina precedente'));}
    $('bootPages').append(b);
  }
}
async function inspect(boot='',manual=false){
  if(busy)return;
  busy=true;
  $('bootList').disabled=$('report').disabled=$('bootLogs').disabled=$('historyReload').disabled=true;
  $('bootSummary').textContent=tr('Analisi dei dati conservati…');
  $('bootLast').textContent='';$('bootEvents').replaceChildren();$('bootPages').hidden=true;
  try{
    report=await request('history',{boot});
    $('bootList').replaceChildren(...report.boots.map(b=>new Option(title(b)+' · '+fmt(b.start||b.end),b.id)));
    $('bootList').value=report.boot;
    const b=report.boots.find(x=>x.id===report.boot);
    $('bootList').disabled=report.boots.length<2;
    $('bootLogs').disabled=b.index===null;
    $('report').disabled=false;
    const last=report.samples.at(-1);
    $('bootSummary').textContent=serviceText(report.state)+' · '+report.samples.length+tr(' campioni · ')+report.findings.length+tr(' indizi');
    if(b.index===0&&(!last||state.timestamp-last.time>350))notify('recorder',tr('Nessun campione diagnostico recente. Verifica il registratore.'),'warning');
    else dismiss('recorder');
    $('bootLast').textContent=last?tr('Ultimo campione · ')+fmt(last.time)+' · '+describe(last):tr('Nessun campione dettagliato. Ultimo evento di sistema · ')+fmt(b.end);
    rows=[...report.samples.map(r=>({...r,text:describe(r)})),...report.findings.map(r=>({...r,text:serviceText(r.label)+' · '+r.unit}))].sort((a,b)=>b.time-a.time);
    index=0;present();
    dismiss('history');if(manual)notify('history-ok',tr('Analisi degli avvii aggiornata.'),'ok');
  }catch(e){$('bootSummary').textContent=e.message;notify('history',e.message,'error');report=null;}
  finally{busy=false;$('historyReload').disabled=false;}
}
$('bootList').onchange=()=>inspect($('bootList').value);
$('historyReload').onclick=()=>inspect(report?.boot,true);
$('bootLogs').onclick=()=>window.filterBoot(report.boot,title(report.boots.find(b=>b.id===report.boot)));
$('report').onclick=()=>{
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
  a.download='PepisGW-'+report.boot.slice(0,10)+'.json';
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2500);
  notify('report',tr('Esportazione diagnostica avviata.'),'ok');
};
let vpn,fetching=false,task=false,locked=false;
function controls(){
  const allowed=vpn?.local&&!state?.remote&&vpn?.installed&&!locked&&!task;
  $('tsPower').disabled=!allowed||(!vpn.running&&!vpn.enabled&&!vpn.wan);
  $('tsJoin').disabled=!allowed||!vpn.running||!vpn.wan||vpn.joining||!['NeedsLogin','NoState','Stopped'].includes(vpn.backend);
  $('tsLogout').disabled=!allowed||!vpn.running||!vpn.network||vpn.joining;
  $('tsRefresh').disabled=fetching||task;
}
window.syncSupport=flag=>{locked=flag;controls();};
function render(v){
  const labels={Off:tr('Spento'),Starting:tr('Avvio…'),Running:v.online?tr('Connesso'):tr('In attesa della rete'),NeedsLogin:tr('Account da collegare'),
    NeedsMachineAuth:tr('Approva il dispositivo nella console Tailscale'),Stopped:tr('In pausa'),NoState:tr('Pronto per l’accesso')};
  $('tsPower').checked=v.enabled||v.running;
  $('tsStatus').textContent=!v.installed?tr('Tailscale non installato'):v.enabled&&!v.running?tr('Servizio non avviato. Controlla il registro.'):
    [labels[v.backend]||v.backend,v.network,v.ip].filter(Boolean).join(' · ');
  $('tsJoin').textContent=v.backend==='Stopped'?tr('Riconnetti'):tr('Collega account');
  $('tsLogin').hidden=!v.login||!v.local;
  if(v.login&&v.local)$('tsLogin').href=v.login;else $('tsLogin').removeAttribute('href');
  $('tsInfo').textContent=!v.local?tr('Puoi gestire il collegamento Tailscale solo da USB o Wi-Fi locale.'):
    !v.wan?tr('Prima collega la chiavetta a Internet.'):
    v.joining?(v.login?tr('Apri il link temporaneo e autorizza questa chiavetta nel browser.'):tr('Preparazione del link di autorizzazione…')):
    !v.running?tr('Attiva il servizio e scegli «Collega account». La disattivazione conserva l’associazione.'):
    v.network?tr('Disattiva per sospendere l’accesso o scollega l’account per rimuovere l’associazione locale.'):tr('Autorizza il dispositivo sul sito Tailscale. Le credenziali rimangono nel browser.');
  $('tsAddress').hidden=!v.ip;
  $('tsURL').textContent=v.ip?'https://'+v.ip+'/':'';
  if(v.ip)$('tsURL').href=$('tsURL').textContent;
  $('tsSSH').textContent=v.ip?'ssh root@'+v.ip:'';
}
async function refresh(op='',manual=false){
  if(task||(!op&&fetching)||!state)return;
  if(op){
    const text={on:tr('Abilitare Tailscale anche al riavvio? I dispositivi autorizzati nella rete potranno raggiungere il pannello e SSH con chiave.'),off:tr('Interrompere il collegamento Tailscale conservando l’account?'),join:tr('Avviare il collegamento alla rete Tailscale?'),logout:tr('Scollegare l’account e disattivare Tailscale? Per tornare online dovrai autorizzare di nuovo il dispositivo.')};
    if(!await askUser('Tailscale',text[op],({on:tr('Abilita'),off:tr('Disattiva'),join:tr('Collega'),logout:tr('Scollega')})[op],op==='logout'))return;
    task=true;notify('vpn',tr('Operazione Tailscale in corso…'),'progress');
  }
  fetching=true;controls();
  try{
    const v=await request('tailnet',op?{op}:{});
    if(!op&&task)return;
    if(v.backend==='Running'&&vpn?.backend!=='Running'&&vpn)notify('vpn',tr('Tailscale connesso.'),'ok');
    else if(vpn?.joining&&!v.joining&&!v.network)notify('vpn',tr('Autorizzazione scaduta o interrotta. Puoi riprovare.'),'warning');
    else if(op)notify('vpn',({on:tr('Servizio Tailscale attivato.'),off:tr('Tailscale disattivato.'),join:tr('Attendi il link di autorizzazione.'),logout:tr('Account scollegato.')})[op],'ok');
    else if(manual)notify('vpn',tr('Stato Tailscale aggiornato.'),'ok');
    vpn=v;render(v);
  }catch(e){notify('vpn',e.message,'error');$('tsStatus').textContent=e.message;vpn=null;}
  finally{fetching=false;if(op)task=false;controls();}
}
$('tsPower').onchange=()=>{const on=$('tsPower').checked;$('tsPower').checked=!on;refresh(on?'on':'off');};
$('tsJoin').onclick=()=>refresh('join');
$('tsLogout').onclick=()=>refresh('logout');
$('tsRefresh').onclick=()=>refresh('',true);
window.supportPage=view=>{
  if(view==='history')inspect();
  if(view==='tailnet')refresh();
  else {$('tsLogin').removeAttribute('href');$('tsLogin').hidden=true;}
};
setInterval(()=>{if(state&&page==='tailnet'&&!document.hidden&&!restartingServices(state.ota))refresh();},5000);
if(state)window.supportPage(page);
})();
