// Offline browser test. No live installation or network requests.
'use strict';
const fs=require('node:fs');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');

(async()=>{
  const browser=await chromium.launch(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:'chrome'});
  try{
    const page=await browser.newPage({locale:'it-IT'});
    const errors=[];
    page.on('pageerror',err=>errors.push(String(err)));
    page.setDefaultTimeout(10500);
    let version='2.2.2',installs=0,offline=false;
    let wan={mode:'prefer-wifi',ready:true,active:'wifi',links:{wifi:{online:true}}};
    let ota={phase:'ready',busy:false,latest:'2.3',available:true,detail:'Disponibile PepisGW 2.3.'};
    await page.route('**/*',async r=>{
      const u=new URL(r.request().url()),path=u.pathname;
      if(u.hostname!=='router.test')return r.abort();
      if(path==='/api/zones')return r.fulfill({json:['UTC']});
      if(path==='/api/status'){
        if(offline)return r.abort();
        return r.fulfill({json:{version,usb:true,usbRouter:{},wan,
          job:{status:'idle'},timestamp:1730000000,zone:'UTC',power:{boot:'sample'},ota,
          savedNetworks:[],clients:[],wifi:true,clientSSID:'Studio',ssid:'PepisGW',prefix:24}});
      }
      if(path==='/api/ota'){
        installs++;
        assert.deepEqual(r.request().postDataJSON(),{action:'install',version:'2.3'});
        ota={...ota,busy:true,phase:'installing',detail:'Installazione in corso. Mantieni alimentata la chiavetta.'};
        return r.fulfill({status:202,json:ota});
      }
      const file=path==='/'?'index.html':path.slice(1);
      if(!/^[a-z0-9.-]+$/.test(file)||!fs.existsSync('web/'+file))return r.abort();
      const type={js:'application/javascript',css:'text/css',html:'text/html',woff2:'font/woff2',svg:'image/svg+xml'};
      let body=fs.readFileSync('web/'+file);
      if(path==='/')body=body.toString().replaceAll('@@VERSION@@',version);
      return r.fulfill({body,contentType:type[file.split('.').pop()]});
    });
    await page.goto('http://router.test/#clock');
    await page.click('#openOTA');
    await page.click('#installOTA');
    await page.click('.decision[open] .primary');
    await page.waitForFunction(()=>state?.ota?.busy);
    await page.click('#closeOTA');
    assert(await page.isDisabled('#stopDevice'));
    const snapshot=()=>page.evaluate(async()=>{
      while(reading)await new Promise(r=>setTimeout(r,20));
      await read();
      return {
        version:[...document.querySelectorAll('.brand .version,.topmeta .version,#systeminfo .metric:first-child span:last-child,#otaCurrent')].map(e=>e.textContent),
        notices:[...document.querySelectorAll('#bubbles .bubble')].map(e=>e.dataset.key),
        message:$('otaMessage').textContent,access:$('access').textContent
      };
    });
    const check=async(label)=>{
      const result=await snapshot();
      console.log(label,result.version,result.notices,result.access);
      assert.deepEqual(result.notices,['ota']);
      assert.deepEqual(result.version,Array(4).fill('v'+version));
      return result;
    };
    wan={mode:'prefer-wifi',ready:false,links:{},error:'Stato WAN da verificare. Controlla il servizio da Recupero USB.'};
    await check('WAN restart');
    offline=true;
    const retry=await check('Reconnecting');
    assert(retry.message.includes('Attendo la risposta'));
    assert.equal(retry.access,'Aggiornamento in corso');
    for(const id of ['#powerHint','#radioBlock'])assert.equal(await page.textContent(id),retry.access);
    assert.doesNotMatch(await page.innerText('body'),/Offline|Connessione interrotta|Collegamento interrotto/);
    await page.click('#openOTA');
    assert.equal(await page.innerText('#otaMessage'),retry.message);
    await page.click('#closeOTA');
    await page.evaluate(()=>{
      const now=performance.now.bind(performance);
      performance.now=()=>now()+91000;
    });
    const slow=await check('Delayed response');
    assert(slow.message.includes('90 secondi'));
    assert.equal(await page.locator('[data-key="ota"].warning').count(),1);
    offline=false;
    version='2.3';
    wan={mode:'prefer-wifi',ready:true,active:'wifi',links:{wifi:{online:null}}};
    ota={...ota,phase:'verifying',available:false,detail:'Verifica in corso…'};
    await check('New server, previous page');
    assert(await page.isDisabled('#stopDevice'));
    ota={phase:'done',busy:false,latest:version,available:false,detail:'Installato'};
    await check('Verified');
    await page.waitForFunction(()=>performance.getEntriesByType('navigation')[0]?.type==='reload'&&document.querySelector('.topmeta .version').textContent==='v2.3');
    await page.waitForSelector('#restartDevice:enabled');
    assert.equal(await page.locator('[data-key="ota"].ok').count(),1);
    assert.equal(installs,1);
    wan={mode:'prefer-wifi',ready:false,links:{},error:'Stato WAN da verificare. Controlla il servizio da Recupero USB.'};
    assert((await snapshot()).notices.includes('wan-fault'));
    ota={phase:'error',busy:false,latest:version,available:false,detail:'Errore OTA'};
    await snapshot();
    assert.equal(await page.locator('[data-key="ota"].error').count(),1);
    offline=true;
    const outage=await snapshot();
    assert(outage.notices.includes('link'));
    assert.equal(outage.access,'Offline');
    assert.deepEqual(errors,[]);
    console.log('Close, reconnect, consistent versions, reload, one install, real alerts OK');
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
