'use strict';
const bubbles=new Map();
function dismiss(key,remember=false){
  const item=bubbles.get(key);
  if(!item)return;
  clearTimeout(item.timer);
  item.node?.remove();
  if(remember)bubbles.set(key,{text:item.text,kind:item.kind});
  else bubbles.delete(key);
}
function notify(key,text,kind='info',sticky=['error','warning','progress'].includes(kind)){
  const previous=bubbles.get(key);
  if(!text){dismiss(key);return;}
  if(sticky&&previous?.text===text&&previous.kind===kind)return;
  const muted=!previous?.node&&previous?.kind==='progress'&&kind==='progress';
  dismiss(key);
  if(muted){bubbles.set(key,{text,kind});return;}
  const node=document.createElement('div');
  node.className='bubble '+kind;
  node.dataset.key=key;
  node.setAttribute('role',kind==='error'?'alert':'status');
  const symbol=name=>'<svg aria-hidden="true"><use href="/icons.svg#'+name+'"></use></svg>';
  node.innerHTML=symbol(({ok:'check',error:'circle-alert',warning:'triangle-alert',progress:'loader-circle'})[kind]||'info')+
    '<div class="bubbleText"></div><button type="button" aria-label="Chiudi notifica">'+symbol('x')+'</button>';
  node.querySelector('.bubbleText').textContent=text;
  node.querySelector('button').setAttribute('aria-label',tr('Chiudi notifica'));
  node.querySelector('button').onclick=()=>dismiss(key,sticky);
  const stack=noticeStack();
  stack.prepend(node);
  stack.scrollTop=0;
  const item={node,text,kind};
  bubbles.set(key,item);
  if(!sticky){
    const schedule=()=>{
      clearTimeout(item.timer);
      item.timer=setTimeout(()=>{if(bubbles.get(key)===item)dismiss(key);},5000);
    };
    schedule();
  }
}
function message(text,kind=''){
  notify('settings',text,kind||((working||sending)?'progress':'info'));
}

// A modal owns the browser's top layer. Keep alerts readable and dismissible there.
function noticeStack(){
  const stack=document.getElementById('bubbles');
  const host=[...document.querySelectorAll('dialog[open]')].at(-1)||document.body;
  if(stack.parentNode!==host)host.append(stack);
  return stack;
}
document.addEventListener('close',noticeStack,true);
function askUser(title,detail,action=tr('Conferma'),danger=false){
  const box=document.createElement('dialog');
  box.className='decision'+(danger?' destructive':'');
  box.setAttribute('aria-labelledby','decisionTitle');
  box.setAttribute('aria-describedby','decisionBody');
  box.innerHTML='<div class="decisionHeader"><svg aria-hidden="true"><use href="/icons.svg#'+(danger?'triangle-alert':'info')+'"></use></svg><h3 id="decisionTitle"></h3></div><p id="decisionBody"></p><footer><button type="button" autofocus>Annulla</button><button type="button" class="primary"></button></footer>';
  box.querySelector('h3').textContent=title;
  box.querySelector('p').textContent=detail;
  const [cancel,ok]=box.querySelectorAll('button');
  cancel.textContent=tr('Annulla');
  ok.textContent=action;
  document.body.append(box);
  return new Promise(resolve=>{
    cancel.onclick=()=>box.close();
    ok.onclick=()=>box.close('ok');
    box.onclose=()=>{box.remove();resolve(box.returnValue==='ok');};
    box.showModal();
  });
}
let invalidField;
document.addEventListener('invalid',e=>{
  e.preventDefault();
  if(invalidField)return;
  invalidField=e.target;
  const v=invalidField.validity;
  notify('validation',v.valueMissing?tr('Compila il campo richiesto.'):v.rangeOverflow||v.rangeUnderflow?tr('Usa un valore fra ')+invalidField.min+tr(' e ')+invalidField.max+'.':tr('Controlla il formato del valore indicato.'),'error');
  invalidField.focus();
  queueMicrotask(()=>invalidField=null);
},true);
document.addEventListener('input',()=>dismiss('validation'));
document.addEventListener('close',()=>dismiss('validation'),true);
function explain(el,description){
  el.dataset.tip=description;
  if(description)el.setAttribute('aria-description',description);
  else el.removeAttribute('aria-description');
}
const tooltip=document.createElement('div');
tooltip.id='tip';
tooltip.hidden=true;
tooltip.setAttribute('aria-hidden','true');
function hideTip(){tooltip.hidden=true;}
function showTip(event){
  const el=event.target.closest('[data-tip]');
  if(!el?.dataset.tip||event.pointerType==='touch')return;
  (el.closest('dialog')||document.body).append(tooltip);
  tooltip.textContent=el.dataset.tip;
  tooltip.hidden=false;
  const r=el.getBoundingClientRect();
  tooltip.style.left=Math.max(8,Math.min(innerWidth-tooltip.offsetWidth-8,r.left+(r.width-tooltip.offsetWidth)/2))+'px';
  tooltip.style.top=(r.bottom+tooltip.offsetHeight+12>innerHeight?r.top-tooltip.offsetHeight-7:r.bottom+7)+'px';
}
for(const type of ['pointerover','focusin'])document.addEventListener(type,showTip);
for(const type of ['pointerout','focusout','pointerdown','keydown','scroll','close'])document.addEventListener(type,hideTip,true);
window.addEventListener('resize',hideTip);
