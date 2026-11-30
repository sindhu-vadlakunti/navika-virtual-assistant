/* Real live-server browser measurement. Credentials are read privately, never logged. */
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const credential = JSON.parse(fs.readFileSync(process.env.NAVIKA_PROBE_CREDENTIAL, 'utf8'));
const base = process.env.NAVIKA_BENCH_URL || 'http://127.0.0.1:8030';
(async () => {
  const browser = await chromium.launch({channel:'msedge',headless:true});
  const output = {base, timestamp:new Date().toISOString(), runs:[]};
  try {
    for (const screen of ['tools','spares']) for (let run=0;run<3;run++) {
      const context=await browser.newContext({viewport:{width:1440,height:1000}});
      const page=await context.newPage();
      const cdp=await context.newCDPSession(page); await cdp.send('Network.enable'); await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});
      const requests=new Map(); const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      cdp.on('Network.requestWillBeSent',e=>requests.set(e.requestId,{url:e.request.url,start:e.timestamp,type:e.type}));
      cdp.on('Network.responseReceived',e=>{const row=requests.get(e.requestId);if(row){row.status=e.response.status;row.mime=e.response.mimeType;}});
      cdp.on('Network.loadingFinished',e=>{const row=requests.get(e.requestId);if(row){row.end=e.timestamp;row.bytes=e.encodedDataLength;}});
      await page.goto(base);
      await page.locator('#role-user-btn').click();
      await page.locator('#login-username').fill(credential.username);
      await page.locator('#login-password').fill(credential.password);
      await page.locator('#login-password').press('Enter');
      await page.waitForFunction(()=>Boolean(currentUser?.token));
      await page.waitForFunction(()=>hubScreen.style.display === 'flex');
      const selector=screen==='tools'?'.tools-card':'.spares-card';
      await page.evaluate(({selector})=>{
        window.__benchStart=performance.now(); window.__benchVisible=null;
        const observer=new MutationObserver(check);
        function check(){const item=document.querySelector(selector);if(item&&item.getBoundingClientRect().height&&getComputedStyle(item).visibility!=='hidden'){
          observer.disconnect();requestAnimationFrame(()=>requestAnimationFrame(()=>window.__benchVisible=performance.now()-window.__benchStart));
        }}
        observer.observe(document.body,{subtree:true,childList:true,attributes:true});check();
      },{selector});
      const started=(await cdp.send('Performance.getMetrics')).metrics.find(m=>m.name==='Timestamp')?.value || Date.now()/1000;
      await page.evaluate(screen=>{if(screen==='tools')openLibrarySection('tools-library');else {showScreen('spares');openSpares();}},screen);
      await page.waitForFunction(()=>window.__benchVisible!==null,{},{timeout:60000});
      const firstVisibleMs=await page.evaluate(()=>window.__benchVisible);
      await page.waitForTimeout(1500);
      const relevant=[...requests.values()].filter(r=>r.end && /\/(reference\/tools|reference\/spares|spares\/|imports\/|library\/|static\/Processed_Dataset|static\/assets\/spare-parts)/.test(new URL(r.url).pathname));
      const rows=relevant.map(r=>({path:new URL(r.url).pathname+new URL(r.url).search,status:r.status,ms:Math.round((r.end-r.start)*1000),kb:Math.round(r.bytes/1024*100)/100}));
      output.runs.push({screen,run:run+1,firstVisibleMs:Math.round(firstVisibleMs*100)/100,requestCount:rows.length,totalKB:Math.round(rows.reduce((s,r)=>s+r.kb,0)*100)/100,slowest:rows.sort((a,b)=>b.ms-a.ms).slice(0,8),errors});
      fs.writeFileSync(process.env.NAVIKA_BENCH_OUTPUT,JSON.stringify(output,null,2));
      console.log(screen,run+1,'first rows',Math.round(firstVisibleMs),'ms');
      await context.close();
    }
    fs.writeFileSync(process.env.NAVIKA_BENCH_OUTPUT,JSON.stringify(output,null,2));
    console.log(JSON.stringify(output,null,2));
  } finally {await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
