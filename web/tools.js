'use strict';
(()=>{
const el=(tag,text,cls)=>{
  const node=document.createElement(tag);
  if(text!==undefined) node.textContent=text;
  if(cls) node.className=cls;
  return node;
};
const get=id=>$(id).value;
const say=(id,text,bad=false)=>{
  const node=$(id);
  node.textContent=text;
  node.classList.toggle('error',bad);
  node.hidden=!text;
  if(bad&&text&&id!=='newLimits')notify('tool-'+id,text,'error');
  else if(!bad)dismiss('tool-'+id);
};
function units(n,labels,base=1000){
  let i=0;
  while(n>=base && i<labels.length-1){n/=base;i++;}
  return n.toLocaleString(gwLocale,{maximumFractionDigits:i?2:0})+' '+labels[i];
}
const rate=n=>units(n,['bit/s','kbit/s','Mbit/s','Gbit/s']);
const bytes=n=>units(n,['B','KiB','MiB','GiB','TiB'],1024);
const stamp=t=>new Date(t*1000).toLocaleString(gwLocale,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});
function metrics(id,list){
  $(id).replaceChildren(...list.map(([name,value])=>{
    const item=el('div');
    item.append(el('small',name),el('strong',value));
    return item;
  }));
}
function options(id,rows){
  const node=$(id), current=node.value;
  if(node.dataset.options===JSON.stringify(rows)) return;
  node.dataset.options=JSON.stringify(rows);
  node.replaceChildren(...rows.map(([value,label])=>new Option(label,value)));
  if(rows.some(([v])=>v===current)) node.value=current;
}
const menu=open=>$('more').setAttribute('aria-expanded',String(open));
$('more').onclick=()=>menu($('more').getAttribute('aria-expanded')!=='true');
document.addEventListener('click',e=>{if(!e.target.closest('#more')) menu(false);});
document.addEventListener('keydown',e=>{if(e.key==='Escape') menu(false);});

function pane(id){
  const button=document.querySelector('[data-pane="'+id+'"]');
  for(const tab of button.parentNode.querySelectorAll('button')){
    const yes=tab===button;
    tab.setAttribute('aria-pressed',String(yes));
    $(tab.dataset.pane).hidden=!yes;
  }
  window.scrollTo(0,0);
  window.gwDNS?.(id);
  if(id.startsWith('docker')) $('storeRow').hidden=id==='dockerVolumes';
  if(['invCard','socketCard'].includes(id)) inventory();
  if(['graphCard','trendCard'].includes(id) && series) renderSeries(series);
  if(['dockerState','dockerImages','dockerVolumes','dockerNew'].includes(id) && !executing) engine();
}
all('[data-pane]').forEach(btn=>btn.onclick=()=>pane(btn.dataset.pane));
function pager(node,index,count,select){
  const prev=action('‹',()=>select(index-1)),next=action('›',()=>select(index+1));
  prev.disabled=index===0;next.disabled=index>=count-1;
  prev.setAttribute('aria-label',tr('Pagina precedente'));
  next.setAttribute('aria-label',tr('Pagina successiva'));
  node.replaceChildren(prev,el('span',tr('Pagina ')+(index+1)+tr(' di ')+count),next);
  node.hidden=count<2;
}
let sparkPage=0;
let series, graphEnd=0, focus='', generation=0, graphBusy=false;
const span=()=>Number(get('range'));
function chart(canvas,points,start,end,big=false,cursor){
  const ratio=window.devicePixelRatio||1;
  const w=canvas.clientWidth,h=canvas.clientHeight;
  if(!w) return;
  canvas.width=w*ratio;
  canvas.height=h*ratio;
  const c=canvas.getContext('2d');
  c.scale(ratio,ratio);
  const x0=big?6:0,y0=big?22:5,bottom=h-(big?22:4);
  const max=Math.max(1,...points.map(p=>Math.max(p[1],p[2])));
  const x=t=>x0+(w-x0*2)*(t-start)/Math.max(1,end-start);
  const y=v=>bottom-v*(bottom-y0)/max;
  c.lineWidth=1;
  c.font='11px system-ui';
  c.fillStyle='#9baaba';
  c.strokeStyle='#293748';
  for(let i=0;i<=(big?4:0);i++){
    const py=y(max*i/4);
    c.beginPath();c.moveTo(x0,py);c.lineTo(w-x0,py);c.stroke();
  }
  if(big){
    c.fillText(rate(max),x0,14);
    c.fillText(stamp(start),x0,h-4);
    c.textAlign='right';
    c.fillText(stamp(end),w-x0,h-4);
    if(!points.length){c.textAlign='center';c.fillText(tr('Nessun dato per questo intervallo'),w/2,h/2);}
  }
  for(const [index,color] of [[1,'#61e5c4'],[2,'#77b7fe']]){
    const fade=c.createLinearGradient(0,y0,0,bottom);
    fade.addColorStop(0,color+'40');fade.addColorStop(1,color+'04');
    c.strokeStyle=color;c.lineWidth=big?2:1.6;
    let segment=[];
    function draw(){
      if(!segment.length) return;
      c.beginPath();
      for(const p of segment) c.lineTo(x(p[0]),y(p[index]));
      c.stroke();
      if(segment.length===1){
        c.fillStyle=color;c.fillRect(x(segment[0][0])-2,y(segment[0][index])-2,4,4);
      }else{
        c.lineTo(x(segment.at(-1)[0]),bottom);c.lineTo(x(segment[0][0]),bottom);c.closePath();
        c.fillStyle=fade;c.fill();
      }
      segment=[];
    }
    for(const p of points){
      if(segment.length && p[0]-segment.at(-1)[0]>Math.max(95,(end-start)/200)) draw();
      segment.push(p);
    }
    draw();
  }
  if(cursor){
    c.strokeStyle='#f0f5fa99';c.lineWidth=1;
    c.beginPath();c.moveTo(x(cursor[0]),y0);c.lineTo(x(cursor[0]),bottom);c.stroke();
  }
}
function mainChart(offset){
  if(!series || page!=='traffic') return;
  const {start,end,points}=series;
  const t=start+offset*(end-start);
  const near=points.length && Number.isFinite(t)?points.reduce((a,b)=>Math.abs(t-a[0])<Math.abs(t-b[0])?a:b):null;
  chart($('graph'),points,start,end,true,near);
  $('graphRead').textContent=near?stamp(near[0])+' · ↓ '+rate(near[1])+' · ↑ '+rate(near[2]):
    (graphEnd?tr('Storico · '):tr('In diretta · '))+points.length+tr(' campioni visualizzati');
}
function renderSeries(s){
  series=s;
  focus=s.iface;
  options('graphIface',s.links.map(i=>[i.name,i.name+(i.up?tr(' · attiva'):tr(' · inattiva'))]));
  $('graphIface').value=focus;
  $('live').disabled=$('later').disabled=!graphEnd;
  $('earlier').disabled=s.start<=s.now-604800;
  $('zoomIn').disabled=$('range').selectedIndex===0;
  $('zoomOut').disabled=$('range').selectedIndex===$('range').length-1;
  say('liveTime',s.warning || (graphEnd?tr('Storico'):'● Live · 2 s'),!!s.warning);
  const i=s.links.find(i=>i.name===focus);
  const last=graphEnd?s.points.at(-1):i?.trend.at(-1) && [s.now,...i.trend.at(-1)];
  $('download').textContent='↓ '+(last?rate(last[1]):'—');
  $('upload').textContent='↑ '+(last?rate(last[2]):'—');
  mainChart();
  if(i){
    const c=i.counts;
    metrics('counters',[[tr('Ricevuti'),bytes(c[0])],[tr('Trasmessi'),bytes(c[4])],[tr('Pacchetti ↓ ↑'),c[1]+' / '+c[5]],
      [tr('Errori ↓ ↑'),c[2]+' / '+c[6]],[tr('Scarti ↓ ↑'),c[3]+' / '+c[7]],['MTU',i.mtu]]);
    $('linkInfo').textContent=tr('Ora · ')+[...i.ips,i.mac,i.gateway?'Gateway '+i.gateway:''].filter(Boolean).join(' · ');
  }
  if($('trendCard').hidden) return;
  const box=$('sparks');
  const cols=innerWidth<620?2:innerWidth<1150?3:4;
  const per=cols*Math.max(1,Math.floor((innerHeight-box.getBoundingClientRect().top-(innerWidth<=850?152:72))/143));
  const pages=Math.ceil(s.links.length/per);
  sparkPage=Math.max(0,Math.min(pages-1,sparkPage));
  const cards=s.links.slice(sparkPage*per,(sparkPage+1)*per);
  pager($('sparkPages'),sparkPage,pages,n=>{sparkPage=n;renderSeries(s);});
  if([...box.children].map(c=>c.dataset.iface).join(',')!==cards.map(i=>i.name).join(',')){
    box.replaceChildren(...cards.map(i=>{
      const b=el('button');
      b.dataset.iface=i.name;
      const title=el('div',undefined,'heading');
      title.append(el('strong',i.name),el('span',undefined,'sub'));
      b.append(title,el('canvas'),el('span',undefined,'rx'),el('span',undefined,'tx'));
      b.onclick=()=>{pane('graphCard');focus=i.name;refreshTraffic();};
      return b;
    }));
  }
  cards.forEach((i,k)=>{
    const b=box.children[k],pair=i.trend.at(-1);
    b.setAttribute('aria-pressed',String(i.name===focus));
    b.querySelector('.sub').textContent=i.up?tr('Attiva'):tr('Inattiva');
    b.querySelector('.rx').textContent='↓ '+(pair?rate(pair[0]):'—');
    b.querySelector('.tx').textContent='↑ '+(pair?rate(pair[1]):'—');
    chart(b.querySelector('canvas'),i.trend.map((p,n)=>[n,...p]),i.trend.length-31,i.trend.length-1);
  });
}
async function refreshTraffic(){
  const rev=++generation;
  if(graphBusy) return;
  graphBusy=true;
  try{
    const data=await request('traffic',{iface:focus,span:span(),end:graphEnd});
    if(page==='traffic' && rev===generation) renderSeries(data);
  }catch(e){say('liveTime',e.message,true);}
  finally{graphBusy=false;if(rev!==generation && page==='traffic') refreshTraffic();}
}
$('graph').onpointermove=e=>mainChart(e.offsetX/e.currentTarget.clientWidth);
$('graph').onpointerleave=()=>mainChart();
$('range').onchange=refreshTraffic;
$('graphIface').onchange=()=>{focus=get('graphIface');refreshTraffic();};
$('live').onclick=()=>{graphEnd=0;refreshTraffic();};
function shift(seconds){
  if(!series) return;
  graphEnd=Math.min(series.end+Math.round(seconds),series.now);
  if(graphEnd>=series.now) graphEnd=0;
  refreshTraffic();
}
$('earlier').onclick=()=>shift(-span()/2);
$('later').onclick=()=>shift(span()/2);
function zoom(dir){
  const old=span();
  $('range').selectedIndex+=dir;
  if(graphEnd) shift((span()-old)/2);
  else refreshTraffic();
}
$('zoomIn').onclick=()=>zoom(-1);
$('zoomOut').onclick=()=>zoom(1);
window.addEventListener('resize',()=>{if(page==='traffic' && series) renderSeries(series);});
setInterval(()=>{if(page==='traffic' && !document.hidden && state && !restartingServices(state.ota) && !graphBusy) refreshTraffic();},2100);

let bootFilter='';
window.filterBoot=(id,title)=>{
  bootFilter=id;search='';$('logQuery').value='';$('severity').value='7';
  $('clearBoot').hidden=!id;$('clearBoot').textContent=title+tr(' · Tutti gli avvii ×');
  if(page==='journal')resetLog(!id);
  else location.hash='journal';
};
$('clearBoot').onclick=()=>window.filterBoot('','');
let events=[],paused=false, logBusy=false, more=false, logRev=0, cursors=[''],logIndex=0,logSize=8, search='';
const levels=[tr('Emergenza'),tr('Allarme'),tr('Critico'),tr('Errore'),tr('Avviso'),tr('Notifica'),'Info','Debug'];
function renderLog(){
  $('events').replaceChildren(...events.map(([,ms,l,src,unit,text])=>{
    const item=el('button',undefined,'event');
    const label=el('strong',levels[l], l<4?'bad':l===4?'warn':'');
    const dt=new Date(ms);
    item.append(el('time',stamp(ms/1000)),label,el('span',src),el('span',text));
    explain(item,tr('Apri evento'));
    item.onclick=()=>{
      $('logHeading').textContent=levels[l]+' · '+src;
      $('logMeta').textContent=dt.toLocaleString(gwLocale)+(unit?' · '+unit:'');
      $('logMessage').textContent=text;
      $('detailLog').showModal();
    };
    return item;
  }));
  if(!events.length) $('events').append(el('p',tr('Nessun evento trovato.')));
  $('logLive').hidden=!!bootFilter;
  $('logLive').textContent=paused?tr('Torna in diretta'):tr('Pausa');
  say('logNote',tr('Pagina ')+(logIndex+1)+' · '+events.length+tr(' eventi')+(paused?'':' · Live'));
  $('logExport').disabled=!events.length;
  $('newer').disabled=$('firstPage').disabled=logIndex===0;
  $('older').disabled=!more||!events.length;
}
$('closeLog').onclick=()=>$('detailLog').close();
function rowsFit(id,height,offset){
  const bottom=innerWidth<=850?document.querySelector('aside').getBoundingClientRect().top:innerHeight;
  const top=$(id).getBoundingClientRect().top+scrollY;
  return Math.max(3,Math.min(40,Math.floor((bottom-top-offset)/height)));
}
async function loadLog(index=logIndex,background=false){
  if(logBusy) return;
  logBusy=true;
  const rev=logRev;
  if(!background){
    for(const id of ['newer','older','firstPage','logExport']) $(id).disabled=true;
    say('logNote',search?tr('Ricerca…'):tr('Lettura…'));
  }
  try{
    const data=await request('journal',{boot:bootFilter,priority:Number(get('severity')),cursor:cursors[index]||'',
      inclusive:index===0 && !!cursors[0],size:logSize,query:search});
    if(rev!==logRev || (background && paused)) return;
    if(index && !data.events.length){more=false;renderLog();return;}
    logIndex=index;events=data.events;more=data.more;
    renderLog();
  }catch(e){renderLog();say('logNote',e.message,true);}
  finally{
    logBusy=false;
    if(rev!==logRev && page==='journal') loadLog(0);
  }
}
function resetLog(live=false){
  logRev++;cursors=[''];logIndex=0;paused=!!bootFilter||!live;
  logSize=rowsFit('events',40,36);
  loadLog(0);
}
let typing;
$('severity').onchange=()=>resetLog(!search);
$('logQuery').oninput=()=>{
  clearTimeout(typing);
  typing=setTimeout(()=>{search=get('logQuery').trim();resetLog(!search);},550);
};
$('logLive').onclick=()=>{
  if(!paused){paused=true;renderLog();}
  else{$('logQuery').value='';search='';resetLog(true);}
};
$('older').onclick=()=>{
  paused=true;
  if(!logIndex) cursors[0]=events[0][0];
  cursors[logIndex+1]=events.at(-1)[0];
  loadLog(logIndex+1);
};
$('newer').onclick=()=>loadLog(logIndex-1);
$('firstPage').onclick=()=>resetLog(!search);
$('logExport').onclick=()=>{
  const text=events.map(([,ms,l,src,unit,msg])=>[new Date(ms).toISOString(),levels[l],src,unit,msg].join(' ')).join('\n');
  const a=el('a');
  a.href=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
  a.download='PepisGW-'+Date.now()+'-p'+(logIndex+1)+'.log';
  a.click();notify('export',tr('Esportazione della pagina avviata.'),'ok');setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
setInterval(()=>{if(page==='journal' && !document.hidden && state && !restartingServices(state.ota) && !paused && !logBusy && !$('detailLog').open) loadLog(0,true);},5000);
function table(id,headers,rows,idx=0){
  const grid=el('table'),wrap=el('div',undefined,'scroll');
  const per=rowsFit(id,innerWidth<620?48:38,148);
  const items=rows.slice(idx*per,(idx+1)*per);
  for(const [index,row] of [headers,...items].entries()){
    const tr=el('tr');
    tr.append(...row.map(cell=>el(index?'td':'th',cell||'—')));
    grid.append(tr);
  }
  wrap.append(grid);
  const pages=el('div',undefined,'pager');
  $(id).replaceChildren(rows.length?wrap:el('p',tr('Nessun elemento rilevato.')),pages);
  pager(pages,idx,Math.ceil(rows.length/per),i=>table(id,headers,rows,i));
}
async function inventory(manual=false){
  const ports=!$('socketCard').hidden;
  const btn=ports?'reloadPorts':'inspect', note=ports?'portsNote':'invNote';
  $(btn).disabled=true;
  try{
    const inv=await request('inventory',{iface:get(ports?'portIface':'invIface'),network:ports?'':get('cidr')});
    if(ports){
      say(note,tr('Socket TCP in ascolto e porte UDP locali · ')+inv.ports.length+tr(' voci'));
      table('ports',[tr('Protocollo'),tr('Porta'),tr('Indirizzo'),tr('Processo')],inv.ports);
    }else{
      say(note,tr('Vicini e assegnazioni DHCP · ')+inv.hosts.length+tr(' voci. Un indirizzo memorizzato può essere offline.'));
      table('hosts',[tr('Interfaccia'),'IP','MAC',tr('Stato'),tr('Nome')],inv.hosts);
    }
    if(manual===true)notify('inventory',ports?tr('Porte locali aggiornate.'):tr('Elenco dei dispositivi aggiornato.'),'ok');
  }catch(e){say(note,e.message,true);}
  finally{$(btn).disabled=false;}
}
$('portIface').onchange=inventory;
$('inspect').onclick=$('reloadPorts').onclick=()=>inventory(true);
$('invIface').onchange=inventory;
$('cidr').onchange=inventory;
async function interfaces(){
  try{
    const rows=await request('interfaces',{});
    options('testIface',[['',tr('Automatica')],...rows.filter(i=>i.up && i.ips.some(s=>s.includes('.'))).map(i=>[i.name,i.name])]);
    options('invIface',[['',tr('Tutte')],...rows.map(i=>[i.name,i.name])]);
    options('portIface',[['',tr('Tutte')],...rows.map(i=>[i.name,i.name])]);
    block();
    if(!$('testCard').hidden) return;
    inventory();
  }catch(e){say('invNote',e.message,true);}
}
options('rr','A AAAA CNAME MX NS TXT PTR SRV SOA CAA HTTPS'.split(' ').map(rr=>[rr,rr]));
$('method').onchange=()=>{
  const op=get('method');
  $('dnsOptions').hidden=op!=='dns';
  $('speedOptions').hidden=op!=='speed';
  $('targetRow').hidden=op==='speed';
  $('target').required=op!=='speed';
  block();
  $('testStart').textContent=op==='speed'?tr('Avvia test di velocità'):tr('Esegui test');
};
$('diagnostic').onsubmit=e=>{
  e.preventDefault();
  perform('diagnose',{op:get('method'),iface:get('testIface'),target:get('target'),record:get('rr'),dns:get('resolver'),size:Number(get('volume'))});
};

function action(text,fn,danger=false){
  const btn=el('button',text,danger?'danger':'');
  btn.onclick=fn;
  return btn;
}
function entry(name,caption,buttons){
  const row=el('div',undefined,'entry'),title=el('div');
  title.append(el('strong',name),el('small',caption));
  row.append(title,...buttons);
  return row;
}
let disks=[],engineVersion=0;
const selectedStore=()=>get('storeSelect');
const storeName=(s=selectedStore())=>s==='internal'?tr('Interno'):tr('Rete · ')+s.slice(4);
function storeOptions(d){
  const list=d.volumes.filter(v=>v.storeMiB);
  const items=[['internal',tr('Interno')],...list.map(v=>['net:'+v.name,tr('Rete · ')+v.name+(v.name===d.activeStore?'':' (offline)')])];
  if(!items.some(([key])=>key===d.storage)) items.push([d.storage,storeName(d.storage)+tr(' (assente)')]);
  items.push(['setup',tr('Configura disco di rete…')]);
  options('storeSelect',items);
  $('storeSelect').value=d.storage;
  $('storeSelect').dataset.selected=d.storage;
  $('additionalDisk').hidden=d.storage!=='internal';
  say('storeInfo',d.available?tr('Immagini, sistema e dati · ')+bytes(d.free)+tr(' liberi'):serviceText(d.error)||tr('Destinazione non disponibile.'),!d.available);
}
$('storeSelect').onchange=()=>{
  if(selectedStore()==='setup'){
    $('storeSelect').value=$('storeSelect').dataset.selected||'internal';
    pane('dockerVolumes');return;
  }
  planned=null;$('sizeCheck').hidden=true;
  $('dockerOutput').hidden=true;
  $('running').replaceChildren();$('images').replaceChildren();$('localImages').replaceChildren();
  delete $('localImages').dataset.options;
  engineReady=false;block();engine();
};
function chooseDisk(){
  const disk=disks.find(d=>d.name===get('dataDisk'));
  $('destRow').hidden=!disk;
  $('rwRow').hidden=!disk?.writable;
  $('diskRW').checked=false;
  block();
}
$('dataDisk').onchange=chooseDisk;
function diskList(items){
  disks=items;
  const before=get('dataDisk');
  const choices=items.filter(d=>d.connected && !d.storeMiB).map(d=>[d.name,d.name+' · '+d.protocol.toUpperCase()]);
  if(before && !choices.some(([key])=>key===before)) choices.push([before,before+tr(' · non disponibile')]);
  options('dataDisk',[['',tr('Nessuna')],...choices]);
  if(before!==get('dataDisk') || !before) chooseDisk();
  $('disks').replaceChildren(...items.map(d=>{
    const connected=d.connected;
    const names={smb:'SMB 3',nfs3:'NFS v3',nfs4:'NFS v4',sshfs:'SSHFS'};
    const caption=[d.storeMiB?tr('Sistema Docker · ')+bytes(d.storeMiB*1048576):tr('Cartella dati'),names[d.protocol],d.host,d.path,d.writable?tr('Lettura e scrittura'):tr('Sola lettura')].join(' · ');
    const buttons=[action(connected?tr('Scollega'):tr('Collega'),()=>perform('docker',{op:connected?'disconnectVolume':'connectVolume',name:d.name}))];
    if(d.storeMiB && !connected && activeStore && activeStore!==d.name)
      explain(buttons[0],buttons[0].dataset.blocked=tr('Scollega prima l’archivio Docker attivo.'));
    if(d.storeMiB && connected && d.active) buttons.push(action(tr('Usa'),()=>{
      $('storeSelect').value='net:'+d.name;
      $('storeSelect').onchange();
      pane('dockerImages');
    }));
    if(d.storeMiB && connected && !d.active) buttons.push(action(tr('Riprova'),()=>perform('docker',{op:'connectVolume',name:d.name})));
    if(!connected && !d.initialized) buttons.push(action(tr('Rimuovi'),async()=>{
      if(await askUser(tr('Rimuovere il disco?'), tr('Verranno eliminati il profilo e le credenziali locali di ')+d.name+tr('. I file sul server rimangono invariati.'),tr('Rimuovi'),true)) perform('docker',{op:'forgetVolume',name:d.name});
    },true));
    return entry(d.name+(connected?(d.storeMiB&&!d.active?tr(' · Motore non attivo'):tr(' · Collegato')):tr(' · Scollegato')),caption,buttons);
  }));
  if(!items.length) $('disks').append(el('p',tr('Nessun disco configurato.')));
}
function clearFingerprint(){
  $('fingerprints').hidden=true;
  $('trusted').checked=false;
  $('fingerprint').textContent=$('diskKey').textContent='';
  $('saveDisk').disabled=get('diskProtocol')==='sshfs';
  say('diskError','');block();
}
function purpose(){
  const store=get('diskProtocol')==='sshfs' && Number(get('storeSize'))>0;
  $('storeHint').hidden=!store;$('writeRow').hidden=store;
}
$('storeSize').onchange=purpose;
function protocol(){
  const ssh=get('diskProtocol')==='sshfs',smb=get('diskProtocol')==='smb';
  $('purposeRow').hidden=!ssh;
  if(!ssh) $('storeSize').value='0';
  purpose();
  $('sshVerify').hidden=$('sshPortRow').hidden=!ssh;
  $('sshPort').disabled=!ssh;
  $('trusted').required=ssh;
  $('shareAuth').hidden=!smb&&!ssh;
  $('diskUser').required=smb||ssh;
  $('diskPassword').value='';
  $('diskPassword').placeholder=ssh?tr('Vuota per usare la chiave'):tr('Password SMB');
  $('diskPathLabel').textContent=smb?tr('Nome condivisione'):tr('Percorso remoto');
  $('diskPath').placeholder=smb?tr('es. Documenti'):tr('/dati');
  $('diskHint').textContent=smb?tr('Richiede SMB 3 con cifratura. Le credenziali saranno salvate sulla chiavetta.'):
    ssh?tr('Se inserisci una password, sarà salvata sulla chiavetta. Per evitarlo usa la chiave pubblica.'):
    tr('Solo per reti fidate. Autorizza la chiavetta sul server NFS. UID e GID 65534.');
  clearFingerprint();
}
$('diskProtocol').onchange=protocol;
$('diskHost').oninput=$('sshPort').oninput=clearFingerprint;
$('addDisk').onclick=()=>{
  $('diskForm').reset();protocol();
  $('diskDialog').showModal();
};
$('cancelDisk').onclick=()=>$('diskDialog').close();
$('diskDialog').onclose=()=>{$('diskPassword').value='';};
const endpoint=()=>({host:get('diskHost'),sshPort:Number(get('sshPort'))||22});
$('checkHost').onclick=async()=>{
  if(!$('diskHost').reportValidity() || !$('sshPort').reportValidity()) return;
  clearFingerprint();
  checkingHost=true;block();
  const info=endpoint();
  say('diskError',tr('Verifica del server in corso…'));
  try{
    let t=await request('docker',{op:'identify',...info});
    const id=t.id;
    while(t.state==='busy'){
      await new Promise(resolve=>setTimeout(resolve,900));
      t=await request('task',{});
      if(t.id!==id) throw new Error(tr('Verifica interrotta. Riprova.'));
    }
    if(t.state!=='done') throw new Error(serviceText(t.progress));
    if(!$('diskDialog').open||get('diskProtocol')!=='sshfs'||JSON.stringify(endpoint())!==JSON.stringify(info)) return;
    $('fingerprint').textContent=t.result.text;
    $('diskKey').textContent=t.result.public;
    $('fingerprints').hidden=false;
    $('saveDisk').disabled=false;
    say('diskError','');notify('host',tr('Impronta ricevuta. Confrontala con quella del server.'),'ok');
  }catch(e){say('diskError',e.message,true);}
  finally{checkingHost=false;block();}
};
$('diskForm').onsubmit=async e=>{
  e.preventDefault();
  const storeMiB=Number(get('storeSize'));
  if(storeMiB && !await askUser(tr('Creare un disco Docker da ')+bytes(storeMiB*1048576)+'?', tr('Usa una condivisione privata e fidata. Non aprire il file su altri sistemi.'),tr('Crea disco'))) return;
  const data={storeMiB,op:'addVolume',...endpoint(),name:get('diskName'),path:get('diskPath'),protocol:get('diskProtocol'),
      username:get('diskUser'),password:get('diskPassword'),fingerprint:$('fingerprint').textContent,writable:!!storeMiB||$('writable').checked};
  $('diskDialog').close();
  perform('docker',data);
};
let engineReady=false, executing=false, planned, ramFree=0;
function limits(){
  const m=Number(get('memory'));
  say('newLimits',ramFree+tr(' MiB di RAM disponibili ora. Limiti per questo container · ')+m+tr(' MiB di RAM + ')+m+tr(' MiB di swap.'),ramFree<m+32);
}
$('memory').onchange=limits;
let checkingHost=false,engineLoading=false,storeFree=0,activeStore='';
window.gwTaskBusy=()=>executing||checkingHost;
const block=()=>syncControls();
window.syncTools=locked=>{
  const busy=locked||executing||checkingHost;
  const speed=get('method')==='speed',dns=get('method')==='dns';
  const uplink=state.wan.links[state.wan.active]?.dev;
  for(const opt of $('testIface').options)opt.disabled=!!(speed&&opt.value&&opt.value!==uplink);
  if(speed&&$('testIface').selectedOptions[0]?.disabled)$('testIface').value='';
  $('method').querySelector('[value=speed]').disabled=!uplink;
  $('testIface').disabled=$('method').disabled=busy;
  $('target').disabled=busy||speed;
  $('resolver').disabled=$('rr').disabled=busy||!dns;
  $('volume').disabled=busy||!speed;
  $('testStart').disabled=busy||(speed?!uplink:!get('target').trim());
  explain($('testStart'),speed&&!uplink?tr('Collega prima una linea Internet.'):'');
  $('speedLock').hidden=!!uplink;
  const hold=busy||engineLoading;
  if(!state.wifiIP){$('hostPort').value='';$('guestPort').value='';}
  const unavailable=hold||!engineReady;
  $('dockerRefresh').disabled=hold;
  $('storeSelect').disabled=hold;
  all('#running button,#images button,#disks button,#addDisk').forEach(b=>b.disabled=hold||!!b.dataset.blocked||(!engineReady&&!b.closest('#dockerVolumes')));
  $('pullName').disabled=unavailable||!uplink;
  $('pullForm').querySelector('button').disabled=unavailable||!uplink||!get('pullName').trim();
  $('downloadImage').disabled=unavailable||!uplink||!planned?.fits||planned.storage!==selectedStore();
  $('downloadLock').hidden=!!uplink;
  const image=!!get('localImages');
  const volume=selectedStore()==='internal'&&get('dataDisk');
  const disk=volume&&disks.find(d=>d.name===volume&&d.connected);
  const fields=unavailable||!image;
  for(const field of $('createForm').elements)field.disabled=fields;
  $('hostPort').disabled=$('guestPort').disabled=fields||!state.wifiIP;
  $('dataDisk').disabled=fields||selectedStore()!=='internal'||$('dataDisk').options.length<2;
  $('diskDestination').disabled=fields||!disk;
  $('diskRW').disabled=fields||!disk?.writable;
  const host=get('hostPort'),guest=get('guestPort'),name=get('containerName').trim();
  const issue=!engineReady?tr('Destinazione non pronta.'):!image?tr('Scarica prima un’immagine in questa destinazione.'):
    (selectedStore()!=='internal'&&storeFree<128*1048576)?tr('Servono almeno 128 MiB liberi sul disco di rete.'):
    volume&&!disk?tr('Ricollega il disco scelto o rimuovilo dalla selezione.'):
    volume&&!get('diskDestination').startsWith('/')?tr('Usa un percorso assoluto nel container.'):
    !!host!==!!guest?tr('Compila entrambe le porte o lasciale vuote.'):
    Number(host)===1053?tr('La porta 1053 è riservata al servizio DNS.'):
    name&&!/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}$/.test(name)?tr('Controlla il nome del container.'):'';
  $('createLock').hidden=!issue&&!!state.wifiIP;
  $('createLock').textContent=issue||(!state.wifiIP?tr('La pubblicazione delle porte richiede un indirizzo Wi-Fi.'):'');
  $('createForm').querySelector('button').disabled=fields||!!issue||!name||!$('hostPort').validity.valid||!$('guestPort').validity.valid;
  const ssh=get('diskProtocol')==='sshfs';
  $('checkHost').disabled=busy||!ssh||!get('diskHost').trim()||!$('sshPort').validity.valid;
  $('storeSize').disabled=!ssh;
  for(const o of $('storeSize').options)o.disabled=!!activeStore&&Number(o.value)>0;
  $('writable').disabled=!!Number(get('storeSize'));
  $('trusted').disabled=!ssh||$('fingerprints').hidden;
  $('diskPassword').disabled=$('diskUser').disabled=$('shareAuth').hidden;
  $('saveDisk').disabled=busy||(ssh&&(!$('trusted').checked||$('fingerprints').hidden))||
    !Array.from($('diskForm').elements).every(e=>e.validity.valid)||!!(activeStore&&Number(get('storeSize')));
};
for(const id of ['diagnostic','createForm','diskForm','pullForm'])$(id).addEventListener('input',block);
async function engine(manual=false){
  const version=++engineVersion,storage=selectedStore();
  engineLoading=true;block();
  say('engine',tr('Lettura del motore Docker…'));
  try{
    const d=await request('containers',{storage});
    if(version!==engineVersion) return;
    if(manual&&d.available)notify('engine-refresh',tr('Stato di Docker aggiornato.'),'ok');
    activeStore=d.activeStore;storeFree=d.free;
    if(!d.available||planned?.storage!==d.storage||planned?.required>d.free){planned=null;$('sizeCheck').hidden=true;}
    storeOptions(d);
    engineReady=d.available;
    ramFree=d.ram;limits();diskList(d.volumes.map(v=>({...v,active:v.name===d.activeStore})));
    const activeCount=d.containers.filter(c=>c.State==='running').length;
    say('engine',(d.available?tr('In esecuzione ')+activeCount+tr(' su ')+d.containers.length:serviceText(d.error)||tr('Docker non disponibile'))+tr(' · RAM disponibile ')+d.ram+tr(' MiB · Swap libera ')+d.swap+tr(' MiB · Disco libero ')+bytes(d.free),!d.available);
    $('running').replaceChildren(...d.containers.map(c=>{
      const active=c.State==='running';
      const act=(op,label,ask=false)=>action(label,async()=>{
        if(!ask || await askUser(tr('Rimuovere il container?'),c.Names+tr(' e i dati del suo filesystem saranno eliminati.'),tr('Rimuovi'),true)) perform('docker',{op,id:c.ID,storage});
      },ask);
      const primary=active?act('stop',tr('Ferma')):act('start',tr('Avvia'));
      const secondary=active?act('restart',tr('Riavvia')):act('rm',tr('Rimuovi'),true);
      const volumeMissing=c.volume&&!disks.some(d=>d.name===c.volume&&d.connected);
      const reason=volumeMissing?tr('Ricollega il disco associato.'):
        storage!=='internal'&&d.free<128*1048576?tr('Spazio insufficiente per avviare il container.'):'';
      const start=active?secondary:primary;
      if(reason)explain(start,start.dataset.blocked=reason);
      if(!active&&!['created','exited','dead'].includes(c.State))explain(secondary,secondary.dataset.blocked=tr('Arresta prima il container.'));
      return entry(c.Names+' · '+c.Image,[storeName(storage),c.Status,c.limit+' MiB RAM',c.swap+' MiB swap',c.volume?tr('Disco ')+c.volume:'',c.Ports].filter(Boolean).join(' · '),
        [primary,secondary,act('logs','Log')]);
    }));
    if(!d.containers.length && engineReady) $('running').append(el('p',tr('Puoi eseguire più container. Scarica un’immagine e usa «Crea» per ogni istanza.')));
    const rows=[];
    $('images').replaceChildren(...d.images.map(i=>{
      const name=i.Repository+':'+i.Tag;
      if(!name.includes('<none>')) rows.push([name,name]);
      const remove=action(tr('Rimuovi'),async()=>{
        if(await askUser(tr('Rimuovere l’immagine?'),name+tr(' verrà eliminata da ')+storeName(storage)+'.',tr('Rimuovi'),true)) perform('docker',{op:'rmi',id:i.ID,storage});
      },true);
      if(d.containers.some(c=>c.Image===name||c.Image===i.ID))explain(remove,remove.dataset.blocked=tr('Immagine associata a un container.'));
      return entry(name,i.Size+' · '+i.ID,[remove]);
    }));
    options('localImages',rows.length?rows:[['',tr('Scarica prima un’immagine')]]);
    if(!d.images.length) $('images').append(el('p',d.available?tr('Nessuna immagine in ')+storeName(storage)+'.':tr('Destinazione non disponibile.')));
  }catch(e){if(version===engineVersion){engineReady=false;say('engine',e.message,true);say('storeInfo',e.message,true);}}
  finally{if(version===engineVersion){engineLoading=false;block();}}
}
$('dockerRefresh').onclick=()=>engine(true);
$('pullName').oninput=()=>{planned=null;$('sizeCheck').hidden=true;};
$('pullForm').onsubmit=async e=>{
  e.preventDefault();
  if(executing) return;
  executing=true;block();planned=null;
  $('sizeCheck').hidden=false;
  $('downloadImage').hidden=true;
  metrics('spaceNumbers',[]);
  notify('task',tr('Verifica spazio e immagine ARM64…'),'progress');
  say('spaceInfo',tr('Lettura del manifesto ARM64 su Docker Hub…'));
  try{
    let task=await request('docker',{op:'check',image:get('pullName'),storage:selectedStore()});
    const id=task.id;
    while(task.state==='busy'){
      await new Promise(resolve=>setTimeout(resolve,900));
      task=await request('task',{});
      if(task.id!==id) throw new Error(tr('Verifica interrotta. Riprova.'));
    }
    if(task.state!=='done') throw new Error(serviceText(task.progress));
    const r=task.result;
    metrics('spaceNumbers',[[tr('Download massimo'),bytes(r.download)],[tr('Spazio richiesto'),bytes(r.required)],[tr('Disco libero'),bytes(r.free)]]);
    say('spaceInfo',r.text+' · '+(r.fits?tr('Spazio sufficiente secondo la stima.'):tr('Download bloccato. Mancano ')+bytes(r.required-r.free)+'.')+tr(' Include estrazione e ')+bytes(r.reserve)+tr(' di riserva su ')+storeName(r.storage)+'.',!r.fits);
    planned=r;
    if(r.fits)notify('task',tr('Verifica completata. Lo spazio stimato è sufficiente.'),'ok');
    else dismiss('task');
    $('downloadImage').hidden=!r.fits;
  }catch(err){dismiss('task');say('spaceInfo',err.message,true);}
  finally{executing=false;block();}
};
$('downloadImage').onclick=async()=>{
  if(planned?.fits && planned.storage===selectedStore() && await askUser(tr('Scaricare l’immagine?'),planned.text+tr(' su ')+storeName()+'.',tr('Scarica'))) {
    perform('docker',{op:'pull',storage:planned.storage,image:planned.text,digest:planned.digest});
    $('sizeCheck').hidden=true;
  }
};
$('createForm').onsubmit=async e=>{
  e.preventDefault();
  const host=Number(get('hostPort')),port=Number(get('guestPort'));
  if(Boolean(host)!==Boolean(port)){say('newLimits',tr('Compila entrambe le porte o lasciale entrambe vuote.'),true);return;}
  const address=state.wifiIP,volume=selectedStore()==='internal'?get('dataDisk'):'',destination=get('diskDestination'),rw=$('diskRW').checked;
  if(volume && !disks.some(d=>d.name===volume && d.connected)){say('newLimits',tr('Ricollega il disco scelto prima di creare il container.'),true);return;}
  if(!await askUser(tr('Creare e avviare il container?'),get('localImages')+tr(' su ')+storeName()+tr(' con un massimo di ')+get('memory')+tr(' MiB di RAM?')+(volume?tr('\nDisco ')+volume+' in '+destination+(rw?tr(' · lettura e scrittura'):tr(' · sola lettura')):'')+(host?tr('\nPorta accessibile in rete su ')+address+':'+host+tr('. Il login di PepisGW non protegge il servizio pubblicato.'):''),tr('Crea e avvia'))) return;
  perform('docker',{op:'create',storage:selectedStore(),image:get('localImages'),name:get('containerName'),host,port,address,volume,destination,rw,memory:Number(get('memory'))});
};
async function perform(kind,args,resume){
  if(executing) return;
  executing=true;block();
  const docker=kind==='docker',id=docker?'dockerOutput':'result';
  if(!docker) metrics('speedNumbers',[]);
  say(id,tr('Operazione in corso…'));
  notify('task',docker?tr('Operazione Docker in corso…'):tr('Diagnostica in corso…'),'progress');
  if(docker){++engineVersion;engineLoading=false;pane('dockerState');}
  try{
    let job=resume || await request(kind,args);
    const ref=job.id;
    sessionStorage.setItem('gwTask',ref);
    while(job.state==='busy'){
      say(id,serviceText(job.progress));
      notify('task',serviceText(job.progress),'progress');
      await new Promise(resolve=>setTimeout(resolve,1300));
      job=await request('task',{});
      if(job.id!==ref) throw new Error(tr('Nuova operazione in corso. Controlla lo stato.'));
    }
    sessionStorage.removeItem('gwTask');
    if(job.state!=='done') throw new Error(serviceText(job.progress));
    const r=job.result;
    if(r.down!==undefined) metrics('speedNumbers',[['Download',r.down+' Mbit/s'],['Upload',r.up+' Mbit/s'],[tr('Latenza HTTP'),r.latency+' ms']]);
    say(id,(docker&&args?.op&&args.op!=='logs')||r.down!==undefined?serviceText(r.text):r.text);
    if(state)state.taskBusy=false;
    notify('task',docker?({pull:tr('Immagine scaricata.'),create:tr('Container creato e avviato.'),start:tr('Container avviato.'),restart:tr('Container riavviato.'),stop:tr('Container fermato.'),rm:tr('Container rimosso.'),rmi:tr('Immagine rimossa.'),logs:tr('Registro del container aggiornato.'),addVolume:tr('Disco configurato.'),connectVolume:tr('Disco collegato.'),disconnectVolume:tr('Disco scollegato.'),forgetVolume:tr('Profilo disco rimosso.')})[args?.op]||tr('Docker · operazione completata.'):tr('Test completato. Risultati in Diagnostica.'),'ok');
    if(docker)read();
  }catch(e){dismiss('task');say(id,e.message,true);}
  finally{if(docker) await engine();executing=false;block();if(state?.taskBusy)read();}
}
async function resume(){
  const ref=sessionStorage.getItem('gwTask');
  if(ref && !executing){
    try{
      const task=await request('task',{});
      if(task.id===ref) perform(task.kind,null,task);
      else sessionStorage.removeItem('gwTask');
    }catch{ /* Riprova alla prossima apertura. */ }
  }
}
window.gwPage=view=>{
  menu(false);
  $('more').classList.toggle('active',!!document.querySelector('#extra [aria-current]'));
  if(view==='local'||view==='dns')window.gwDNS?.(view);
  if(view==='traffic') refreshTraffic();
  if(view==='journal') resetLog(!search);
  if(view==='tools'){interfaces();resume();}
  if(view==='containers'){$('storeRow').hidden=!$('dockerVolumes').hidden;engine();resume();}
};
let resized;
window.addEventListener('resize',()=>{
  clearTimeout(resized);
  resized=setTimeout(()=>{
    if(page==='journal' && !paused && !logBusy) resetLog(true);
    if(page==='tools' && $('testCard').hidden) inventory();
  },320);
});
if(state) window.gwPage(page);
})();
