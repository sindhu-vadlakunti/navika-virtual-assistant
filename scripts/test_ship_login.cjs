/* Real session/cookie revocation; only failure responses/capture shutdown are injected. */
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const BASE=process.env.NAVIKA_PHASE3_FIXTURE_URL;
async function main(){
 assert.ok(BASE);assert.equal((await(await fetch(BASE+'/health')).json()).fixture_only,true);
 const browser=await chromium.launch({channel:'msedge',headless:true});let passed=0;
 try{
  for(const mode of ['clean','ordered','network','server','recording','expired','unauthorized','late-imports']){
   const context=await browser.newContext(),page=await context.newPage();const errors=[];page.on('pageerror',error=>errors.push(error.message));
   await page.goto(BASE);await page.waitForFunction(()=>document.getElementById('auth-screen').style.display==='flex');
   assert.equal(await page.locator('#logout-retry-btn').isVisible(),false,'Normal login must hide retry');
   await page.evaluate(()=>showScreen('imported-ships'));assert.equal(await page.locator('#documents-screen').isVisible(),false,'Anonymous legacy route must remain on login');
   await page.locator('#role-admin-btn').click();await page.locator('#login-username').fill('fixture-company');await page.locator('#login-password').fill('Disposable-browser-password-2036');await page.locator('#login-password').press('Enter');await page.waitForFunction(()=>currentUser?.token);
   assert.ok((await context.cookies()).some(cookie=>cookie.name==='navika_media_session'&&cookie.httpOnly));
   const calls=[];let releaseStop,reachedStop;
   const reached=new Promise(resolve=>{reachedStop=resolve;});const released=new Promise(resolve=>{releaseStop=resolve;});
   if(mode==='late-imports'){
    await page.route('**/imports/sources/*/packages/*',async route=>{reachedStop();await released;await route.continue();});
    await page.evaluate(()=>{window.lateDocuments=loadDocuments();});await reached;
   }
   if(['ordered','recording'].includes(mode)){
    await page.evaluate(()=>{questCastRecording={id:'synthetic-recording',startedAt:Date.now()};});
    await page.route('**/quest/stop-recording',async route=>{calls.push('stop');reachedStop();if(mode==='ordered')await released;calls.push('stop-response');await route.fulfill({status:mode==='recording'?500:200,contentType:'application/json',body:'{}'});});
   }
   if(['expired','unauthorized'].includes(mode))await page.evaluate(async()=>fetch('/logout',{method:'POST',headers:authHeaders()}));
   await page.route('**/logout',async route=>{calls.push('logout');if(mode==='network')return route.abort('failed');if(mode==='server')return route.fulfill({status:503,contentType:'application/json',body:'{}'});return route.continue();});
   if(mode==='unauthorized'){
    await page.evaluate(()=>loadDocuments());await page.waitForFunction(()=>currentUser===null);
   }else{
    await page.evaluate(()=>{window.logoutResult=logout();});
    if(mode==='ordered'){await reached;assert.deepEqual(calls,['stop']);releaseStop();}
    const result=await page.evaluate(()=>window.logoutResult);const success=['clean','ordered','expired','late-imports'].includes(mode);
    assert.equal(result,success);
    if(!success){
     assert.equal(await page.locator('#logout-retry-btn').isVisible(),true);
     assert.equal(await page.evaluate(()=>loginForm.inert),true);
     await page.evaluate(()=>showScreen('documents'));assert.equal(await page.locator('#documents-screen').isVisible(),false);
     if(mode==='recording')assert.ok(!calls.includes('logout'));
     await page.unroute('**/logout');await page.unroute('**/quest/stop-recording');
     await page.route('**/quest/stop-recording',route=>route.fulfill({contentType:'application/json',body:'{}'}));
     await page.locator('#logout-retry-btn').click();await page.waitForFunction(()=>currentUser===null&&!logoutUnconfirmed);
    }
   }
   if(mode==='late-imports'){releaseStop();await page.evaluate(()=>window.lateDocuments);assert.equal(await page.evaluate(()=>documentsCache.length),0,'Late imported responses cannot repopulate a signed-out view');}
   assert.equal(await page.locator('#auth-screen').isVisible(),true);
   assert.equal(await page.locator('#logout-retry-btn').isVisible(),false);
   assert.equal(await page.evaluate(()=>loginForm.inert),false);
   assert.ok(!(await context.cookies()).some(cookie=>cookie.name==='navika_media_session'));
   assert.equal(await page.evaluate(async()=>(await fetch('/imports/context')).status),401);
   await page.reload();await page.waitForFunction(()=>document.getElementById('auth-screen').style.display==='flex');
   assert.equal(await page.locator('#logout-retry-btn').isVisible(),false,'No stale retry state on reload');
   assert.deepEqual(errors,[]);passed++;await context.close();
  }
  console.log('PASS login/logout: '+passed+' scenarios; clean login, successful/expired/revoked logout, ordered capture shutdown, genuine network/server/recording failures, retry success, cookie clearing, reload state.');
 }finally{await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
