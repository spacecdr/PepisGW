'use strict';
// Preserve form submission and validity on the underlying field. Only our combobox is displayed.
(()=>{
let opened=null,active=-1,rows=[],seq=0;
const menu=document.createElement('div'),query=document.createElement('input'),list=document.createElement('div');
menu.className='choiceMenu';query.type='search';query.autocomplete='off';query.placeholder=tr('Cerca…');
query.setAttribute('aria-label',tr('Filtra opzioni'));query.setAttribute('role','combobox');
list.id='choiceList';list.setAttribute('role','listbox');query.setAttribute('aria-controls',list.id);
query.setAttribute('aria-expanded','true');menu.append(query,list);
function close(focus=false){
  if(!opened)return;
  const {trigger}=opened;
  trigger.setAttribute('aria-expanded','false');
  trigger.removeAttribute('aria-activedescendant');
  menu.remove();opened=null;rows=[];active=-1;
  if(focus)trigger.focus({preventScroll:true});
}
function highlight(index){
  if(active>=0)rows[active]?.classList.remove('current');
  active=index;
  const row=rows[index];
  const owner=query.hidden?opened.trigger:query;
  if(!row){owner.removeAttribute('aria-activedescendant');return;}
  row.classList.add('current');
  owner.setAttribute('aria-activedescendant',row.id);
  if(row.offsetTop<list.scrollTop)list.scrollTop=row.offsetTop;
  if(row.offsetTop+row.offsetHeight>list.scrollTop+list.clientHeight)list.scrollTop=row.offsetTop+row.offsetHeight-list.clientHeight;
}
function choose(index){
  if(!opened)return;
  const {select}=opened;
  const option=select.options[index];
  if(select.disabled||!option||option.disabled||option.hidden||!rows[index])return;
  const changed=select.selectedIndex!==index;
  select.selectedIndex=index;close(true);
  if(changed)for(const type of ['input','change'])select.dispatchEvent(new Event(type,{bubbles:true}));
}
function render(){
  const {select,trigger}=opened;
  const filter=query.value.toLocaleLowerCase();
  rows=[];list.replaceChildren();active=-1;
  const fragment=document.createDocumentFragment();
  for(const opt of select.options){
    if(opt.hidden||!opt.label.toLocaleLowerCase().includes(filter))continue;
    const i=opt.index,row=document.createElement('div');
    row.id='choice-'+i;row.setAttribute('role','option');row.setAttribute('aria-disabled',String(opt.disabled));
    row.setAttribute('aria-selected',String(opt.selected));row.textContent=opt.label;
    row.tabIndex=-1;
    row.onmousedown=e=>e.preventDefault();
    row.onclick=()=>choose(i);
    fragment.append(row);rows[i]=row;
  }
  if(!rows.length)list.textContent=tr('Nessun risultato');
  else list.append(fragment);
  const rect=trigger.getBoundingClientRect(),width=Math.min(innerWidth-20,Math.max(rect.width,235));
  const below=innerHeight-rect.bottom-16,above=rect.top-16,up=below<240&&above>below;
  menu.style.width=width+'px';
  menu.style.left=Math.max(10,Math.min(innerWidth-width-10,rect.left))+'px';
  menu.style.maxHeight=Math.min(355,Math.max(92,up?above:below))+'px';
  menu.style.top=up?'auto':rect.bottom+5+'px';
  menu.style.bottom=up?innerHeight-rect.top+5+'px':'auto';
  const i=select.selectedIndex;
  highlight(rows[i]&&!select.disabled&&!select.options[i].disabled?i:rows.findIndex(r=>r?.getAttribute('aria-disabled')==='false'));
}
function open(item){
  if(opened===item){close(true);return;}
  close();
  if(item.select.disabled||!item.select.options.length)return;
  opened=item;
  const {select,trigger}=item;
  trigger.setAttribute('aria-expanded','true');
  query.hidden=select.options.length<10;query.value='';
  (trigger.closest('dialog')||document.body).append(menu);
  render();(query.hidden?trigger:query).focus({preventScroll:true});
}
function keys(e){
  if(!opened)return;
  const key=e.key;
  if(key==='Tab'){close(true);return;}
  if(!['ArrowDown','ArrowUp','Home','End','Enter','Escape'].includes(key)&&!(key===' '&&query.hidden))return;
  e.preventDefault();e.stopPropagation();
  if(key==='Escape')return close(true);
  if(key==='Enter'||key===' ')return choose(active);
  const step=key==='ArrowDown'||key==='Home'?1:-1;
  let i=key==='Home'?-1:key==='End'?rows.length:active;
  while((i+=step)>=0&&i<rows.length){
    if(rows[i]&&rows[i].getAttribute('aria-disabled')==='false'){highlight(i);break;}
  }
}
query.oninput=render;query.onkeydown=keys;
function attach(select){
  if(select.classList.contains('choiceSource'))return;
  const trigger=document.createElement('span'),value=document.createElement('span');
  const label=select.getAttribute('aria-label')||select.closest('label')?.firstChild?.textContent?.trim()||tr('Seleziona');
  const item={select,trigger};
  trigger.className='choice';trigger.id='choiceControl'+(++seq);
  trigger.setAttribute('role','combobox');trigger.setAttribute('aria-controls',list.id);
  trigger.setAttribute('aria-expanded','false');trigger.setAttribute('aria-haspopup','listbox');
  trigger.innerHTML='<svg aria-hidden="true"><use href="/icons.svg#chevron-right"></use></svg>';
  trigger.prepend(value);select.classList.add('choiceSource');select.tabIndex=-1;
  select.setAttribute('aria-hidden','true');select.after(trigger);
  let signature;
  function sync(){
    const text=select.selectedOptions[0]?.label||tr('Seleziona…');
    if(value.textContent!==text)value.textContent=text;
    trigger.setAttribute('aria-label',label+' · '+text);
    trigger.setAttribute('aria-disabled',String(select.disabled));trigger.tabIndex=select.disabled?-1:0;
    trigger.hidden=select.hidden;trigger.dataset.tip=select.dataset.tip||'';
    if(opened===item){
      const key=JSON.stringify(Array.from(select.options,o=>[o.label,o.disabled,o.hidden,o.selected]));
      if(select.disabled||!trigger.getClientRects().length)close();
      else if(signature!==key)render();
      signature=key;
    }else signature=null;
  }
  for(const k of ['value','selectedIndex']){
    const prop=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,k);
    Object.defineProperty(select,k,{configurable:true,get:prop.get,set(v){prop.set.call(this,v);sync();}});
  }
  new MutationObserver(sync).observe(select,{childList:true,subtree:true,attributes:true,characterData:true});
  select.addEventListener('change',sync);
  select.addEventListener('click',e=>{e.preventDefault();open(item);});
  select.addEventListener('focus',()=>trigger.focus());
  trigger.onclick=e=>{e.preventDefault();open(item);};
  trigger.onkeydown=e=>{
    if(opened===item)return keys(e);
    if(['ArrowDown','ArrowUp','Enter',' '].includes(e.key)){e.preventDefault();open(item);}
  };
  sync();
}
document.querySelectorAll('select').forEach(attach);
new MutationObserver(events=>{
  for(const e of events)for(const node of e.addedNodes)if(node.nodeType===1){
    if(node.matches('select'))attach(node);
    else if(node.childElementCount)node.querySelectorAll('select').forEach(attach);
  }
  if(opened&&!opened.trigger.isConnected)close();
}).observe(document.body,{subtree:true,childList:true});
document.addEventListener('focusin',e=>{if(opened&&e.target.tagName!=='DIALOG'&&!menu.contains(e.target)&&!opened.trigger.contains(e.target))close();},true);
document.addEventListener('pointerdown',e=>{if(opened&&!menu.contains(e.target)&&!opened.trigger.contains(e.target))close();},true);
document.addEventListener('scroll',e=>{if(opened&&!menu.contains(e.target))close();},true);
document.addEventListener('close',()=>close(),true);
window.addEventListener('resize',()=>{if(opened)render();});
window.addEventListener('hashchange',()=>close());
})();
