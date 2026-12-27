// Run from the repository root with playwright-core and Chrome. No gateway required.
'use strict';
const fs=require('node:fs');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');

async function test(browser,languages,expected){
  const page=await browser.newPage({viewport:{width:350,height:750}});
  page.setDefaultTimeout(6000);
  const errors=[];
  page.on('pageerror',err=>errors.push(String(err)));
  await page.addInitScript(list=>Object.defineProperty(navigator,'languages',{get:()=>list}),languages);
  await page.route('**/*',async route=>{
    const url=new URL(route.request().url()),path=url.pathname;
    if(url.hostname!=='router.test')return route.abort();
    if(path==='/api/status')return route.fulfill({status:401,json:{error:'Accedi per continuare.'}});
    if(path==='/api/recovery')return route.fulfill({json:{version:'test',gateway:false,wan:'active',dns:'active'}});
    const file=path==='/'?'index.html':path==='/recupero'?'recovery.html':path.slice(1);
    if(!/^[a-z0-9.-]+$/.test(file)||!fs.existsSync('web/'+file))return route.abort();
    const type={js:'application/javascript',css:'text/css',html:'text/html',woff2:'font/woff2',svg:'image/svg+xml'};
    return route.fulfill({body:fs.readFileSync('web/'+file),contentType:type[file.split('.').pop()]});
  });
  const check=async lang=>{
    await page.waitForFunction(l=>document.documentElement.lang===l,lang);
    await page.waitForSelector('#auth');
    assert.equal(await page.innerText('#auth h1'),lang==='it'?'Accesso amministratore':'Administrator sign-in');
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  };
  const pick=async code=>{
    await page.click('#auth .langTrigger');
    await page.click('[data-language='+code+']');
  };
  await page.goto('http://router.test/');
  await check(expected);
  const other=expected==='it'?'en':'it';
  await pick(other);
  await check(other);
  await page.reload();
  await check(other);
  await pick('auto');
  await check(expected);
  assert.equal(await page.evaluate(()=>localStorage.getItem('pepisgw.language')),null);
  if(expected==='en'){
    assert.equal(await page.evaluate(()=>serviceText('Disponibile PepisGW 2.2.')),'Available · PepisGW 2.2.');
    assert.equal(await page.evaluate(()=>serviceText('Hotspot attivo. Rete verificata: Panoramica.')),'Hotspot active. Verified network · Panoramica.');
    assert.equal(await page.evaluate(()=>serviceText('Credenziali errate.')),'Invalid credentials.');
    assert.equal(await page.evaluate(()=>tr('  Elimina ')),'  Delete ');
  }
  await page.goto('http://router.test/recupero');
  await page.waitForFunction(()=>document.querySelector('#state').textContent.includes('PepisGW test'));
  assert.equal(await page.innerText('h1'),expected==='en'?'USB recovery':'Recupero USB');
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:'chrome'});
  try{
    await test(browser,['it-CH','en'],'it');
    await test(browser,['en-US','it'],'en');
    await test(browser,['fr-CA','it-IT'],'it');
    await test(browser,['de'],'en');
    console.log('Language detection, manual selection, browser storage, messages and recovery OK');
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
