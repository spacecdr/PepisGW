'use strict';
(()=>{
let cfg=null,live=[],active={},dirty=false,loading=false,zone='',initial='';
const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(text,action,danger=false)=>{const b=node('button',text,danger?'text danger':'text');b.type='button';b.onclick=action;return b;};
const val=id=>$(id).value;
const split=id=>val(id).trim().split(/[,\s]+/).filter(Boolean);
const selected=()=>cfg.zones.find(z=>z.name===zone);
const dhcpState=()=>JSON.stringify([cfg.bind,cfg.domain,cfg.leases,cfg.usbDNS,cfg.advertised]);
const scopeName=r=>r.scope==='usb'?'USB':'Hotspot';
function note(){
  const hosts=active.addresses?.join(' · ');
  const info=(serviceText(active.detail)||tr('DNS della connessione attiva'))+(hosts?' · '+hosts:'');
  $('dnsNote').textContent=dirty?tr('Modifiche da salvare · DHCP e DNS'):info;
  $('dnsActions').hidden=!dirty;
  $('dnsSave').disabled=loading||!!working;
  const dns=cfg.advertised.filter(Boolean).join(', ');
  const usb=cfg.usbDNS==='always'?(dns||'192.168.5.1'):tr('nessun DNS');
  const text=tr('DHCP hotspot · ')+(dns||state.gateway)+tr('   /   DHCP USB · ')+usb;
  $('dhcpAdvertised').textContent=text;
  $('offerNote').textContent=text+(dns?tr(' · I resolver esterni potrebbero non conoscere le zone locali.'):'');
  $('clientBind').disabled=!active.currentProfile&&!cfg.clientProfile;
  $('clientBindHint').textContent=cfg.clientProfile&&cfg.clientProfile!==active.currentProfile?
    tr('Autorizzazione sospesa. Disattivala per scegliere un altro profilo.'):active.currentProfile?
    tr('Solo sulla sottorete di ')+state.clientSSID+' · '+state.wifiIP+tr('. Consente di interrogare anche i nomi locali.'):
    tr('Connettiti come client per autorizzare una rete specifica.');
}
window.syncDns=locked=>{
  const busy=!!(locked||loading||!cfg);
  all('.dnsCard').forEach(e=>e.inert=busy);
  $('dnsCancel').disabled=busy;
  $('dnsSave').disabled=busy||!dirty;
  if(!cfg)return;
  $('clientBind').disabled=busy||!cfg.bind||(!cfg.clientProfile&&(!active.currentProfile||state.apMode||!state.wifi));
  const blocked=busy||dirty;
  for(const el of all('.dnsList button,#zoneSOA'))el.disabled=blocked;
  $('addPtr').disabled=blocked||cfg.ptr.length>=256;
  $('dropZone').disabled=blocked||zone===cfg.domain;
  if(dirty)$('dnsNote').textContent=tr('Salva o annulla le modifiche prima di gestire zone, record e prenotazioni.');
  else if(networkBlock('hotdns'))$('dnsNote').textContent=networkBlock('hotdns');
  explain($('dropZone'),zone===cfg.domain?tr('Scegli un’altra zona DHCP prima di eliminare questa.'):'');
  $('dhcpZone').disabled=busy||!cfg.bind||cfg.zones.length<2;
  $('zoneList').disabled=blocked||cfg.zones.length<2;
  $('addLease').disabled=blocked||cfg.leases.length>=128;
  $('addZone').disabled=blocked||cfg.zones.length>=16;
  $('addRecord').disabled=blocked||!selected()||selected().records.length>=256;
  $('forwarders').disabled=busy||!cfg.bind;
  $('provider').disabled=busy||cfg.bind;
  $('upstream').disabled=busy||cfg.bind||cfg.provider;
  $('offer2').disabled=busy||(!val('offer1').trim()&&!val('offer2').trim());
  const why=(!cfg.advertised[0]&&cfg.advertised[1])?tr('Indica il DNS primario.'):
    cfg.bind&&!cfg.forwarders.length?tr('Indica almeno un forwarder.'):
    !cfg.bind&&!cfg.provider&&!cfg.manual.length?tr('Indica un DNS manuale.'):'';
  if(dirty&&why){$('dnsSave').disabled=true;$('dnsNote').textContent=why;}
  if($('dnsEditor').open)$('dnsForm').querySelector('.primary').disabled=busy||!Array.from($('dnsForm').elements).every(e=>e.validity.valid);
};
function change(){
  if(!dirty)notify('draft',tr('Modifiche in attesa. Premi «Salva DHCP e DNS» per applicarle.'));
  dirty=true;note();syncControls();
}
function row(title,desc,buttons=[]){
  const r=node('div',undefined,'entry'),label=node('div');
  label.append(node('strong',title),node('small',desc));
  r.append(label,...buttons);
  return r;
}
function list(id,rows,empty){
  $(id).replaceChildren(...(rows.length?rows:[node('small',empty)]));
}
function switches(){
  $('bindFields').hidden=!cfg.bind;
  $('proxyFields').hidden=cfg.bind;
  $('manualRow').hidden=cfg.provider;
  $('forwardHelp').hidden=!cfg.bind&&cfg.provider;
}
function zoneRows(){
  const z=selected();
  if(!z)return;
  $('zoneNote').textContent=(cfg.bind?'':tr('BIND disattivato · '))+'NS '+z.ns+' · TTL '+z.ttl+' s'+(active.serial?tr(' · Seriale attivo ')+active.serial:'');
  $('dropZone').disabled=zone===cfg.domain;
  explain($('dropZone'),zone===cfg.domain?tr('Seleziona prima un’altra zona DHCP.'):'');
  const rows=z.records.map((r,i)=>row(r.owner+' · '+r.type,r.value+' · '+r.ttl+' s'+(r.ptr?' · PTR':''),[
    button(tr('Modifica'),()=>record(i)),button(tr('Elimina'),()=>removeItem(tr('il record DNS'),recordName(r,z)+'\n'+r.value,c=>c.zones.find(x=>x.name===z.name).records.splice(i,1),'Record '+recordName(r,z)+tr(' eliminato.')),true)
  ]));
  if(z.name===cfg.domain&&!dirty) for(const r of active.automatic||[]) rows.push(row(r.name+' · A / PTR',r.ip+' · DHCP'));
  if(z.ns==='ns1.'+z.name&&!z.records.some(r=>r.owner==='ns1'&&r.type==='A')) rows.push(row('ns1 · A',(active.addresses?.join(', ')||tr('Indirizzo locale'))+' · Router'));
  list('zoneRecords',rows,tr('Nessun record aggiunto.'));
}
function draw(){
  if(!selected())zone=cfg.domain;
  for(const [id,value] of [['zoneList',zone],['dhcpZone',cfg.domain]]){
    $(id).replaceChildren(...cfg.zones.map(z=>new Option(z.name,z.name)));
    $(id).value=value;
  }
  $('provider').value=cfg.provider?'auto':'manual';
  $('useBind').checked=cfg.bind;
  $('usbOffer').checked=cfg.usbDNS==='always';
  $('clientBind').checked=!!cfg.clientProfile;
  $('offer1').value=cfg.advertised[0]||'';
  $('offer2').value=cfg.advertised[1]||'';
  $('forwarders').value=cfg.forwarders.join(', ');
  $('upstream').value=cfg.manual.join(', ');
  list('reserved',cfg.leases.map((r,i)=>row(r.ip+(r.name?' · '+r.name:''),scopeName(r)+' · '+r.mac,[
    button(tr('Modifica'),()=>lease(i)),button(tr('Elimina'),()=>removeItem(tr('la prenotazione DHCP'),r.ip+' · '+r.mac,c=>c.leases.splice(i,1),tr('Prenotazione di ')+r.ip+tr(' rimossa.')),true)
  ])),tr('Nessuna prenotazione.'));
  list('liveLeases',live.map(r=>row(r.ip+(r.name?' · '+r.name:''),scopeName(r)+' · '+r.mac,cfg.leases.some(a=>a.mac===r.mac&&(a.scope||'ap')===r.scope)?[node('small',tr('Riservato'))]:[button(tr('Prenota'),()=>lease(-1,r))])),tr('Nessun lease attivo.'));
  const reverse=cfg.ptr.map((r,i)=>row(r.ip+' → '+r.name,tr('Manuale · TTL ')+r.ttl+' s',[
    button(tr('Modifica'),()=>ptr(i)),button(tr('Elimina'),()=>removeItem(tr('il PTR manuale'),r.ip+' → '+r.name,c=>c.ptr.splice(i,1),tr('PTR manuale di ')+r.ip+tr(' eliminato.')),true)
  ]));
  if(!dirty)for(const r of active.reverse||[])if(r.source!=='Manuale')reverse.push(row(r.ip+' → '+r.name,tr(r.source)+' · '+r.zone,[button(tr('Personalizza'),()=>ptr(-1,r))]));
  if(dirty)reverse.push(node('small',tr('I PTR automatici verranno aggiornati al salvataggio.')));
  list('ptrRows',reverse,tr('Nessun PTR. I nomi DHCP appariranno automaticamente.'));
  switches();zoneRows();note();syncControls();
}
async function load(reset=false,manual=false){
  if(loading)return;
  loading=true;
  $('dnsNote').textContent=tr('Lettura della configurazione…');
  syncControls();
  all('.dnsCard').forEach(e=>e.inert=true);
  try{
    const d=await request('hotdns-info',{});
    if(!dirty||reset){
      cfg=d.config;dirty=false;dismiss('draft');
      initial=dhcpState();
    }
    active={...d.status,currentProfile:d.currentProfile,addresses:d.addresses,automatic:d.automatic,reverse:d.reverse};
    live=d.live;
    draw();dismiss('dns');
    if(manual)notify('leases',tr('Lease aggiornati.'),'ok');
    return true;
  }catch(e){$('dnsNote').textContent=e.message;notify('dns',e.message,'error');}
  finally{
    loading=false;
    all('.dnsCard').forEach(e=>e.inert=!cfg);
    syncControls();

  }
}
window.gwDNSDirty=()=>dirty;
window.gwDNS=id=>{
  if(!['local','dns','lan','usbCard','offersCard','leasesCard','resolverCard','zonesCard','ptrCard'].includes(id))return;
  const local=page==='local';
  $(local?'localState':'resolverState').append($('dnsState'));
  $('dnsState').hidden=local&&!$('lan').hidden;
  if(!$('dnsState').hidden){if(!dirty)load();else {note();syncControls();}}
};
let nextZone;
window.gwDnsSaved=ok=>{
  if(ok&&nextZone)zone=nextZone;
  nextZone='';
  if(ok)load(true);else if(cfg)note();
};
$('renewList').onclick=()=>load(false,true);
$('dnsCancel').onclick=async()=>{if(await load(true))notify('dns-reset',tr('Modifiche DHCP e DNS annullate.'),'ok');};
$('toLan').onclick=()=>location.hash='offers';
$('usbOffer').onchange=()=>{cfg.usbDNS=$('usbOffer').checked?'always':'never';change();};
$('clientBind').onchange=()=>{cfg.clientProfile=$('clientBind').checked?active.currentProfile:'';change();};
$('offer1').oninput=$('offer2').oninput=()=>{
  const values=[val('offer1').trim(),val('offer2').trim()];
  while(values.length&&!values.at(-1))values.pop();
  cfg.advertised=values;change();
};
$('zoneList').onchange=()=>{zone=val('zoneList');zoneRows();syncControls();};
$('useBind').onchange=()=>{cfg.bind=$('useBind').checked;if(!cfg.bind){cfg.clientProfile='';$('clientBind').checked=false;}change();switches();zoneRows();};
$('provider').onchange=()=>{cfg.provider=val('provider')==='auto';change();switches();};
$('dhcpZone').onchange=()=>{cfg.domain=val('dhcpZone');change();zoneRows();};
for(const [id,key] of [['forwarders','forwarders'],['upstream','manual']]){
  $(id).oninput=()=>{cfg[key]=split(id);change();};
}
$('dnsSave').onclick=()=>{
  if(working||loading||!dirty)return;
  const dhcp=dhcpState()!==initial;
  if(!cfg.advertised[0]&&cfg.advertised[1]){$('dnsNote').textContent=tr('Indica prima il DNS primario in Rete locale.');return;}
  let notice=dhcp?tr('Rinnova il DHCP per ricevere le nuove impostazioni.'):tr('Aggiornamento delle zone e del resolver.');
  if(cfg.bind&&cfg.clientProfile)notice+=tr(' BIND autorizzato anche sul profilo Wi-Fi selezionato.');
  if(cfg.usbDNS==='always')notice+=tr(' Il computer collegato via USB potrà cambiare DNS anche con gateway spento.');
  $('question').textContent=tr('Salvare DHCP, DNS e zone?');
  $('summary').textContent=cfg.leases.length+(cfg.leases.length===1?tr(' prenotazione · '):tr(' prenotazioni · '))+cfg.zones.length+(cfg.zones.length===1?tr(' zona · '):tr(' zone · '))+(cfg.bind?tr('BIND con ')+cfg.forwarders.join(', '):cfg.provider?tr('DNS automatici'):tr('DNS manuali ')+cfg.manual.join(', '))+'\n'+notice;
  dismiss('draft');
  pending={kind:'hotdns',data:JSON.parse(JSON.stringify(cfg)),notice};
  $('confirm').showModal();
};
$('dnsClose').onclick=()=>$('dnsEditor').close();
const recordName=(r,z)=>r.type+' · '+(r.owner==='@'?'':r.owner+'.')+z.name;
async function commit(update){
  if(dirty||loading||working||sending||disconnected||networkBlock('hotdns'))return;
  const data=JSON.parse(JSON.stringify(cfg));
  const result=update(data);
  nextZone=result.zone;
  const inactive=!data.bind&&result.dns?tr(' BIND è disattivato.'):'';
  const accepted=await apply({kind:'hotdns',data,notice:tr('Verifica di DHCP e DNS in corso…'),success:result.text+inactive});
  if(!accepted)nextZone='';
  return accepted;
}
async function removeItem(type,detail,update,text){
  const before=cfg;
  if(!await askUser(tr('Eliminare ')+type+'?',detail,tr('Elimina'),true))return;
  if(before!==cfg){notify('dns',tr('Configurazione cambiata. Controlla la selezione.'),'error');return;}
  await commit(c=>{update(c);return {text};});
}
function edit(title,fields,save,help){
  const before=cfg;
  $('dnsFields').replaceChildren();$('dnsTitle').textContent=title;$('dnsErr').textContent='';
  const form=$('dnsForm');
  for(const [key,name,value,kind,optional] of fields){
    const select=Array.isArray(kind),label=node('label',name),input=node(select?'select':'input');
    input.name=key;input.required=!optional;
    if(select)input.replaceChildren(...kind.map(k=>new Option(key==='ptr'?tr(k):k,k)));
    else if(kind==='number'){input.type='number';input.min=key==='ttl'?0:1;input.max=2147483647;}
    else {input.maxLength=250;input.autocapitalize='none';input.spellcheck=false;}
    input.value=value;
    label.append(input);$('dnsFields').append(label);
  }
  const hint=()=>{
    const type=form.elements.namedItem('type')?.value;
    if(type)form.elements.namedItem('ptr').disabled=form.elements.namedItem('ptr').parentNode.hidden=!['A','AAAA'].includes(type);
    $('dnsHelp').textContent=typeof help==='function'?help(type):help;
  };
  form.oninput=()=>{form.querySelector('.primary').disabled=!!(sending||working||loading||disconnected||networkBlock('hotdns'))||!Array.from(form.elements).every(x=>x.validity.valid);};
  form.onchange=hint;hint();form.oninput();
  form.onsubmit=async e=>{
    e.preventDefault();
    const obj={};
    for(const [key,,,kind] of fields){
      const value=form.elements.namedItem(key).value.trim();
      obj[key]=kind==='number'?Number(value):['owner','mac','name','ns','mail'].includes(key)?value.toLowerCase().replace(/\.$/,''):value;
    }
    if(before!==cfg){$('dnsErr').textContent=tr('Configurazione cambiata. Riapri la modifica.');return;}
    const submit=form.querySelector('.primary');
    if(submit.disabled)return;
    $('dnsErr').textContent='';
    submit.textContent=tr('Verifica…');
    $('dnsFields').inert=true;
    try{
      if(await commit(c=>save(obj,c)))$('dnsEditor').close();
    }
    catch(error){$('dnsErr').textContent=error.message;}
    finally{$('dnsFields').inert=false;submit.textContent=tr('Salva');syncControls();}
  };
  $('dnsEditor').showModal();
}
function ptr(i,item){
  const r=item||cfg.ptr[i]||{ip:'',name:'',ttl:300};
  edit(tr('Record inverso'),[['ip',tr('Indirizzo IPv4 o IPv6'),r.ip],['name',tr('Nome completo'),r.name],['ttl',tr('TTL in secondi'),r.ttl,'number']],(a,c)=>{
    c.ptr[i<0?c.ptr.length:i]=a;
    return {text:tr('PTR di ')+a.ip+(i<0?tr(' aggiunto.'):tr(' aggiornato.')),dns:true};
  },tr('Esempio · 192.168.4.20 → nas.openstick.lab. La zona inversa è creata automaticamente.'));
}
$('addPtr').onclick=()=>ptr(-1);
function lease(i,item){
  const r=item||cfg.leases[i]||{};
  edit(tr('Prenotazione DHCP'),[['scope',tr('Interfaccia'),scopeName(r),['Hotspot','USB']],['mac',tr('Indirizzo MAC'),r.mac||''],['ip',tr('Indirizzo IPv4'),r.ip||''],['name',tr('Nome facoltativo'),r.name||'',null,true]],(a,c)=>{
    a.scope=a.scope==='USB'?'usb':'ap';
    a.mac=a.mac.replaceAll('-',':');
    if(cfg.leases.some((x,j)=>i!==j&&((x.mac===a.mac&&(x.scope||'ap')===a.scope)||x.ip===a.ip)))throw Error(tr('MAC o IP già prenotato.'));
    c.leases[i<0?c.leases.length:i]=a;
    return {text:tr('Prenotazione di ')+a.ip+(i<0?tr(' aggiunta.'):tr(' aggiornata.'))+tr(' Sarà usata al rinnovo DHCP.')};
  },tr('Router hotspot · ')+state.gateway+'/'+state.prefix+tr(' · USB · 192.168.5.1/24. Usa un MAC come 02:11:22:33:44:55 e un nome senza punti.'));
}
$('addLease').onclick=()=>lease(-1);
function zoneEditor(add){
  const z=add?{name:'',ns:'',mail:'',ttl:300,refresh:3600,retry:600,expire:604800,minimum:60}:selected();
  edit(add?tr('Nuova zona'):tr('Zona e SOA'),[['name',tr('Dominio'),z.name],['ns',tr('Server primario'),z.ns,null,true],['mail',tr('Responsabile SOA'),z.mail,null,true],
    ...Object.entries({ttl:tr('TTL predefinito'),refresh:'Refresh',retry:'Retry',expire:tr('Scadenza'),minimum:tr('TTL negativo')}).map(([k,l])=>[k,l+' (s)',z[k],'number'])],(a,c)=>{
    if(cfg.zones.some(x=>x!==z&&x.name===a.name))throw Error(tr('Zona già presente.'));
    if(!a.ns||a.ns==='ns1.'+z.name)a.ns='ns1.'+a.name;
    if(!a.mail||a.mail==='hostmaster.'+z.name)a.mail='hostmaster.'+a.name;
    if(add)c.zones.push({...a,records:[]});
    else{
      if(c.domain===z.name)c.domain=a.name;
      Object.assign(c.zones.find(x=>x.name===z.name),a);
    }
    return {zone:a.name,text:tr('Zona ')+a.name+(add?tr(' creata.'):tr(' aggiornata.')),dns:true};
  },tr('Seriale automatico. Se vuoti, il primario sarà ns1 e il contatto hostmaster nella zona. Usa nomi completi, ad esempio hostmaster.casa.test.'));
}
$('zoneSOA').onclick=()=>zoneEditor(false);
$('addZone').onclick=()=>zoneEditor(true);
$('dropZone').onclick=()=>{
  if(zone===cfg.domain){$('dnsNote').textContent=tr('Seleziona prima un’altra zona DHCP in DNS.');return;}
  const name=zone;
  removeItem(tr('la zona DNS'),name+tr(' e tutti i suoi record (')+selected().records.length+')',c=>{c.zones=c.zones.filter(z=>z.name!==name);},tr('Zona ')+name+tr(' eliminata.'));
};
function record(i){
  const z=selected(),r=z.records[i]||{owner:'',type:'A',value:'',ttl:z.ttl};
  const examples={A:'192.168.4.20',AAAA:'fd00::20',CNAME:'server.'+z.name,MX:'10 mail.'+z.name,TXT:tr('Testo senza virgolette'),SRV:'10 5 443 server.'+z.name,NS:'ns2.'+z.name,PTR:'server.'+z.name,CAA:'0 issue letsencrypt.org'};
  edit('Record · '+zone,[['owner',tr('Nome relativo o @'),r.owner],['type',tr('Tipo'),r.type,Object.keys(examples)],['value',tr('Valore'),r.value],['ttl',tr('TTL in secondi'),r.ttl,'number'],['ptr',tr('Crea anche PTR'),r.ptr?'Sì':'No',['No','Sì']]],(a,c)=>{
    a.ptr=['A','AAAA'].includes(a.type)&&a.ptr==='Sì';
    if(!['TXT','CAA'].includes(a.type))a.value=a.value.toLowerCase();
    const records=c.zones.find(x=>x.name===z.name).records;
    records[i<0?records.length:i]=a;
    return {text:'Record '+recordName(a,z)+(i<0?tr(' aggiunto.'):tr(' aggiornato.')),dns:true};
  },type=>tr('Esempio di valore · ')+examples[type]);
}
$('addRecord').onclick=()=>record(-1);
if(state&&(page==='dns'||page==='local'))window.gwDNS(page);
})();
