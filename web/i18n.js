'use strict';
// Browser preference is local to this origin. Never send it to the router.
const gwLanguage=(()=>{
  const key='pepisgw.language';
  const base=tag=>String(tag).toLowerCase().split(/[-_]/)[0];
  const names={it:'Italiano',en:'English'};
  const detected=(navigator.languages?.length?navigator.languages:[navigator.language]).map(base).find(k=>Object.hasOwn(names,k))||'en';
  let preference='auto';
  try{
    const saved=localStorage.getItem(key);
    if(Object.hasOwn(names,saved))preference=saved;
  }catch{}
  const active=preference==='auto'?detected:preference;
  document.documentElement.lang=active;
  return {key,preference,active,detected,names};
})();
const gwLocale=gwLanguage.active==='it'?'it-IT':'en-GB';
function tr(source){
  if(gwLanguage.active==='it'||typeof source!=='string')return source;
  const key=source.trim();
  return Object.hasOwn(gwEnglish,key)?source.replace(key,()=>gwEnglish[key]):source;
}

// Translate only service-owned messages, never network names, user input,
// protocol values, raw log entries or the data passed back to the API.
function serviceText(source){
  if(!source||gwLanguage.active==='it')return source;
  const exact=tr(source);
  if(exact!==source)return exact;
  if(source.startsWith('Hotspot attivo. Rete verificata: ')){
    const prefix='Hotspot attivo. Rete verificata: ';
    return tr(prefix)+source.slice(prefix.length);
  }
  return source.split(/(\. | · |\n)/).map((part,i,parts)=>{
    if(!part.trim()||part==='. ')return part;
    const period=parts[i+1]==='. '?'.':'';
    const value=part+period;
    if(tr(value)!==value)return period?tr(value).slice(0,-1):tr(value);
    if(tr(part)!==part)return tr(part);
    if(part.endsWith('.')&&tr(part.slice(0,-1))!==part.slice(0,-1))return tr(part.slice(0,-1))+'.';
    for(const key of serviceText.keys){
      if(part.startsWith(key+' '))return tr(key)+part.slice(key.length);
      if(part.endsWith(' '+key))return part.slice(0,-key.length)+tr(key);
    }
    return part;
  }).join('');
}
serviceText.keys=Object.keys(gwEnglish).filter(k=>k.length>5).sort((a,b)=>b.length-a.length);

(()=>{
  // Translate the initial markup once, before the other scripts populate the UI.
  if(gwLanguage.active!=='it'){
    const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    let node;
    while((node=walker.nextNode())){
      if(!node.parentElement.closest('script,style,code,pre,textarea'))node.data=tr(node.data);
    }
    document.title=tr(document.title);
    for(const attr of ['aria-label','placeholder','data-tip','title','alt','label']){
      for(const el of document.querySelectorAll('['+attr+']'))el.setAttribute(attr,tr(el.getAttribute(attr)));
    }
  }

  const {active,preference,key,names,detected}=gwLanguage;
  const dialog=document.createElement('dialog');
  dialog.id='languageDialog';
  dialog.setAttribute('aria-labelledby','languageTitle');
  dialog.innerHTML='<div class="decisionHeader"><svg aria-hidden="true"><use href="/icons.svg#earth"></use></svg><h3 id="languageTitle"></h3></div>';
  dialog.querySelector('h3').textContent=tr('Lingua');
  const group=document.createElement('div');
  group.className='langOptions';
  dialog.append(group);
  const close=document.createElement('button');
  close.type='button';
  close.textContent=tr('Chiudi');
  close.onclick=()=>dialog.close();
  dialog.append(close);
  document.body.append(dialog);

  // Language changes reload the view, so preserve the current language when editing is canceled.
  const edits=new Set();
  document.addEventListener('input',e=>{
    const field=e.target;
    if(!field.matches('input,textarea,select')||field.closest('dialog')||field.type==='range')return;
    if(field.form?.matches('[data-kind]'))return; // handled by the form's dirty state
    if(field.type==='checkbox'?field.checked===field.defaultChecked:field.value===field.defaultValue)edits.delete(field);
    else edits.add(field);
  });
  async function change(next){
    if(next===gwLanguage.preference){dialog.close();return;}
    if(window.gwLanguageBusy?.()||document.querySelector('[data-op="status"]:disabled')){
      notify('language',tr('Attendi la fine dell’operazione prima di cambiare lingua.'),'warning');
      return;
    }
    const reload=(next==='auto'?detected:next)!==active;
    const edited=[...edits].some(field=>field.isConnected&&field.getClientRects().length);
    if(reload&&(edited||document.querySelector('[data-dirty]')||window.gwDNSDirty?.())){
      if(!await askUser(tr('Annullare le modifiche?'),tr('Il cambio di lingua ricarica il pannello. I dati non salvati andranno persi.'),tr('Cambia lingua')))return;
    }
    try{
      if(next==='auto')localStorage.removeItem(key);
      else localStorage.setItem(key,next);
    }catch{
      notify('language',tr('Impossibile salvare la lingua. Consenti il salvataggio dei dati per questo sito.'),'error');
      return;
    }
    if(reload){location.reload();return;}
    gwLanguage.preference=next;
    for(const el of group.children)el.setAttribute('aria-pressed',String(el.dataset.language===next));
    dialog.close();
    notify('language',tr('Lingua')+' · '+(next==='auto'?tr('Automatico'):names[next]),'ok');
  }
  for(const [code,label] of Object.entries({auto:tr('Rileva automaticamente'),...names})){
    const option=document.createElement('button');
    option.type='button';
    option.dataset.language=code;
    option.setAttribute('aria-pressed',String(code===preference));
    option.innerHTML='<span></span><svg aria-hidden="true"><use href="/icons.svg#check"></use></svg>';
    const name=option.firstChild;
    name.textContent=label;
    if(code==='auto'){
      const detail=document.createElement('small');
      detail.textContent=tr('Rilevata')+' · '+names[detected];
      name.append(detail);
    }else name.lang=code;
    option.onclick=()=>change(code);
    group.append(option);
  }
  for(const trigger of document.querySelectorAll('.langTrigger')){
    const title=tr('Lingua')+' · '+names[active];
    trigger.setAttribute('aria-label',title);
    trigger.dataset.tip=title;
    trigger.setAttribute('aria-haspopup','dialog');
    trigger.setAttribute('aria-controls',dialog.id);
    trigger.innerHTML='<svg aria-hidden="true"><use href="/icons.svg#earth"></use></svg>';
    trigger.append(active.toUpperCase());
    trigger.onclick=()=>{
      dialog.showModal();
      group.querySelector('[aria-pressed="true"]').focus();
    };
  }
})();
