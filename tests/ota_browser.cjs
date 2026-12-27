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
    let version='2.2.1',installs=0,offline=false;
    let ota={phase:'ready',busy:false,latest:'2.3',available:true,detail:'Disponibile PepisGW 2.3.'};
    await page.route('**/*',async r=>{
      const u=new URL(r.request().url()),path=u.pathname;
      if(u.hostname!=='router.test')return r.abort();
      if(path==='/api/zones')return r.fulfill({json:['UTC']});
      if(path==='/api/status'){
        if(offline)return r.abort();
        return r.fulfill({json:{version,usb:true,usbRouter:{},wan:{links:{},mode:'prefer-wifi'},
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
    assert(await page.isDisabled('#stopDevice'));
    offline=true;
    await page.waitForFunction(()=>document.querySelector('#otaMessage').textContent.includes('torni online'));
    assert.equal(await page.locator('[data-key="link"].error').count(),0);
    offline=false;
    version='2.3';
    ota={phase:'done',busy:false,latest:version,available:false,detail:'Installato'};
    await page.waitForFunction(()=>document.querySelector('.topmeta .version').textContent==='v2.3');
    await page.waitForSelector('#restartDevice:enabled');
    assert.equal(installs,1);
    assert.deepEqual(errors,[]);
    console.log('Reconnected after simulated panel restart, reloaded new UI, one install request OK');
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
