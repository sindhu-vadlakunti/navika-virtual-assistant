/* Real sign-in and read-only page checks. No fixture APIs, record changes or model queries. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('../../../web/node_modules/playwright');
const HERE = __dirname;
const BASE = 'http://127.0.0.1:8030';
const report = {mode:'live authenticated browser, no mocked APIs', pages:[], errors:[], failedResponses:[]};
async function main() {
  assert.ok(process.env.NAVIKA_AUDIT_PASSWORD, 'Set NAVIKA_AUDIT_PASSWORD');
  const browser = await chromium.launch({channel:'msedge',headless:true});
  const page = await browser.newPage({viewport:{width:1440,height:900}});
  page.on('pageerror', e=>report.errors.push(e.message));
  page.on('response', r=> {if(r.status()>=400) report.failedResponses.push({path:new URL(r.url()).pathname,status:r.status()});});
  try {
    await page.goto(BASE);
    await page.locator('#auth-screen').waitFor({state:'visible',timeout:30000});
    await page.screenshot({path:path.join(HERE,'screenshots','live-login.png')});
    await page.click('#role-admin-btn');
    await page.fill('#login-username','admin');
    await page.fill('#login-password',process.env.NAVIKA_AUDIT_PASSWORD);
    await page.click('#login-btn');
    await page.locator('#hub-screen').waitFor({state:'visible',timeout:30000});
    report.loginPassed = true;
    await page.screenshot({path:path.join(HERE,'screenshots','live-home.png')});
    for (const [name,open,selector] of [
      ['documents',()=>{showScreen('documents');openDocuments();},'#doc-view tbody tr, #doc-view .doc-card'],
      ['tools',()=>openLibrarySection('tools-library'),'.tools-card'],
      ['safety',()=>openLibrarySection('safety-library'),'.sc-card'],
      ['spares',()=>{showScreen('spares');openSpares();},'#spares-screen'],
      ['maintenance',()=>openMaintenancePage(),'#maintenance-screen'],
    ]) {
      const row = {name};
      try {
        // Convert the callback into browser code; it contains no credentials.
        await page.evaluate('(' + open.toString() + ')()');
        await page.locator(selector).first().waitFor({state:'visible',timeout:15000});
        await page.waitForTimeout(400);
        row.visible = true;
        row.bodyTextSample = (await page.locator('body').innerText()).slice(-2500);
        if(name==='documents') row.renderedRows=await page.locator('#doc-view tbody tr, #doc-view .doc-card').count();
        await page.screenshot({path:path.join(HERE,'screenshots','live-'+name+'.png')});
      } catch(e) {row.error=e.message;}
      report.pages.push(row);
    }
    await page.evaluate(()=>showHub());
    await page.click('#hub-logout-btn');
    await page.locator('#auth-screen').waitFor({state:'visible',timeout:15000});
    report.logoutPassed = true;
  } finally {
    fs.writeFileSync(path.join(HERE,'live-ui.json'),JSON.stringify(report,null,2));
    await browser.close();
  }
  console.log(JSON.stringify({login:report.loginPassed,logout:report.logoutPassed,pages:report.pages.map(({name,visible,error,renderedRows})=>({name,visible,error,renderedRows})),errors:report.errors,failedResponses:report.failedResponses},null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
