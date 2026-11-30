/* Real local + imported domain readers in a marker-guarded disposable installation. */
const assert=require("node:assert/strict");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const BASE=process.env.NAVIKA_PHASE3_FIXTURE_URL;
const PASSWORD="Disposable-browser-password-2036";
async function main(){
 assert.ok(BASE);assert.equal((await(await fetch(BASE+"/health")).json()).fixture_only,true);
 const browser=await chromium.launch({channel:"msedge",headless:true}),context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage();
 const errors=[],mutations=[];page.on("pageerror",e=>errors.push(e.message));
 const observe=target=>target.on("request",request=>{if(request.method()==="POST"&&/\/(logbook\/(add|update|delete|acknowledge)|documents\/(rename|delete|upload)|reference\/gallery\/(videos\/upload|images\/upload))/.test(new URL(request.url()).pathname))mutations.push(new URL(request.url()).pathname);});observe(page);
 const api=(path,body)=>page.evaluate(async([path,body])=>{const r=await fetch(path,{method:body===undefined?"GET":"POST",headers:{...authHeaders(),"Content-Type":"application/json"},...(body===undefined?{}:{body:JSON.stringify(body)})});return {status:r.status,data:await r.json()};},[path,body]);
 async function login(target,user,role){await target.goto(BASE);await target.locator(role==="user"?"#role-user-btn":"#role-admin-btn").click();await target.locator("#login-username").fill(user);await target.locator("#login-password").fill(PASSWORD);await target.locator("#login-password").press("Enter");await target.waitForFunction(()=>currentUser?.token);}
 async function documents(target){await target.evaluate(()=>{showScreen("documents");openDocuments();});await target.waitForFunction(()=>docState.loaded&&documentsCache.some(file=>file.imported));}
 try{
  await login(page,"fixture-company","admin");
  assert.equal(await page.locator('#app-sidebar [data-screen="imported-ships"]').count(),0);assert.equal(await page.locator("#imported-ships-screen").count(),0);
  await page.locator('#superadmin-tabs [data-tab="ships"]').click();await page.locator("#sa-ship-advanced > summary").click();await page.locator("#sa-ship-imports > summary").click();
  const packages=(await api("/platform/test-packages")).data.packages;
  const video=await page.evaluate(async()=>{
   const canvas=document.createElement("canvas");canvas.width=160;canvas.height=90;const ctx=canvas.getContext("2d"),stream=canvas.captureStream(15),recorder=new MediaRecorder(stream,{mimeType:"video/webm;codecs=vp8"}),chunks=[];
   recorder.ondataavailable=e=>chunks.push(e.data);const done=new Promise(resolve=>{recorder.onstop=resolve;});recorder.start();let f=0;
   const timer=setInterval(()=>{ctx.fillStyle=f++%2?"#1976e8":"#08bb88";ctx.fillRect(0,0,160,90);},60);
   await new Promise(r=>setTimeout(r,900));clearInterval(timer);recorder.stop();await done;stream.getTracks().forEach(t=>t.stop());
   let text="";new Uint8Array(await new Blob(chunks).arrayBuffer()).forEach(byte=>{text+=String.fromCharCode(byte);});return btoa(text);
  });
  await api("/platform/test-video",{video});
  await page.waitForFunction(()=>document.querySelectorAll("[data-import-receive]").length===4);
  const invalid=packages.find(pkg=>pkg.invalid);await page.locator('[data-import-receive="'+invalid.package_id+'"]').click();await page.waitForFunction(()=>document.getElementById("imports-receipts").textContent.includes("rejected"));
  for(const pkg of packages.filter(pkg=>!pkg.invalid)){await page.locator('[data-import-receive="'+pkg.package_id+'"]').click();await page.waitForFunction(id=>document.getElementById("imports-package-history").textContent.includes(id),pkg.package_id);}
  const before=(await api("/platform/test-safety")).data;
  await documents(page);
  assert.equal(await page.locator("#doc-view .imported-badge").count(),7);
  assert.ok(await page.evaluate(()=>documentsCache.some(file=>!file.imported&&file.name==="manual.pdf")));
  assert.ok(await page.evaluate(()=>documentsCache.filter(file=>file.imported).every(file=>!file.uploaded_at)),'Source record timestamps must not become invented file-upload dates');
  assert.equal(await page.evaluate(()=>new Set(documentsCache.map(docKey)).size),await page.evaluate(()=>documentsCache.length));
  const importedDoc=await page.evaluate(()=>docKey(documentsCache.find(file=>file.imported&&file.type==="pdf")));
  await page.locator('[data-doc-details="'+importedDoc+'"]').click();
  assert.match(await page.locator("#doc-drawer").textContent(),/Read-only reference/);
  assert.equal(await page.locator("#doc-drawer [data-doc-delete],#doc-drawer [data-doc-rename]").count(),0);
  const url=await page.locator("#doc-drawer [data-doc-open]").getAttribute("href");assert.equal((await page.request.get(new URL(url,BASE).href)).status(),200);
  await page.evaluate(()=>closeDocumentDialogs());
  const report=await page.evaluate(()=>docKey(documentsCache.find(file=>file.imported&&file.record_only)));
  await page.locator('[data-doc-details="'+report+'"]').click();assert.equal(await page.locator('#doc-drawer [data-doc-open]').count(),0);assert.equal(await page.locator('#doc-drawer .imported-record-data img').count(),0);assert.equal(await page.evaluate(()=>Boolean(window.importedInjected)),false);await page.evaluate(()=>closeDocumentDialogs());
  await page.locator('#documents-search').fill('INS Example A');await page.waitForFunction(()=>document.querySelectorAll('#doc-view .imported-badge').length===5);await page.locator('#documents-search').fill('');
  await page.evaluate(()=>showScreen("imported-ships"));assert.equal(await page.locator("#documents-screen").isVisible(),true);
  await page.evaluate(()=>{showScreen("logbook");openLogbook();});await page.waitForFunction(()=>logbookEntriesCache.filter(entry=>entry.imported).length===3);
  assert.equal(await page.locator("#logbook-body [data-import-record]").count(),3);
  assert.equal(await page.locator("#logbook-body tr").filter({has:page.locator("[data-import-record]")}).locator("button.edit,button.remove").count(),0);
  assert.ok(await page.evaluate(()=>logbookEntriesCache.some(e=>!e.imported&&e.ser==="701")));
  await page.locator("#logbook-body [data-import-record]").first().click();assert.match(await page.locator("#logbook-detail-content").textContent(),/Read-only reference/);await page.evaluate(()=>closeLogbookDetail());
  await page.evaluate(()=>{openLibrarySection("visual-library");switchRefMedia("images");});
  await page.waitForFunction(()=>galleryCategoriesCache.filter(item=>item.imported).length===2);
  const source=await page.evaluate(()=>galleryCategoriesCache.find(item=>item.imported).category);
  await page.evaluate(source=>openGalleryCategory(source,"Imported source"),source);
  assert.equal(await page.locator("#gallery-add-here").isVisible().catch(()=>false),false);
  await page.locator("#gallery-grid [data-index]").first().click();await page.waitForFunction(()=>lightboxImg.naturalWidth>0);assert.match(await page.locator("#lightbox-caption").textContent(),/Imported/);await page.evaluate(()=>closeLightbox());
  await page.evaluate(()=>switchRefMedia("videos"));await page.waitForFunction(()=>referenceVideosCache.filter(video=>video.imported).length===3);
  const chosen=await page.evaluate(()=>referenceVideosCache.find(video=>video.imported).id);
  await page.evaluate(id=>openReferenceVideoPlayer(id),chosen);await page.waitForFunction(()=>videoPlayerMedia.readyState>=1);
  await page.evaluate(()=>videoPlayerMedia.play());await page.waitForFunction(()=>videoPlayerMedia.currentTime>0.1);await page.evaluate(()=>videoPlayerDialog.close());
  assert.ok(await page.evaluate(()=>referenceVideosCache.some(video=>!video.imported)));
  const folder=await page.evaluate(()=>videoFoldersCache.find(folder=>folder.imported).id);await page.evaluate(folder=>openVideoFolder(folder),folder);
  assert.equal(await page.locator("#reference-video-grid [data-video-edit]").count(),0);
  const after=(await api("/platform/test-safety")).data;assert.deepEqual(after,before,"Presentation must not modify domain/default/Company state");
  for(const [user,role] of [["fixture-tech","user"],["captain","admin"]]){
   const userContext=await browser.newContext(),userPage=await userContext.newPage();observe(userPage);userPage.on("pageerror",e=>errors.push(e.message));await login(userPage,user,role);await documents(userPage);
   assert.equal(await userPage.locator("#doc-view .imported-badge").count(),7);
   await userPage.evaluate(()=>{showScreen('logbook');openLogbook();});await userPage.waitForFunction(()=>logbookEntriesCache.filter(item=>item.imported).length===3);
   await userPage.evaluate(()=>{openLibrarySection('visual-library');switchRefMedia('images');});await userPage.waitForFunction(()=>galleryCategoriesCache.filter(item=>item.imported).length===2);
   await userPage.evaluate(()=>switchRefMedia('videos'));await userPage.waitForFunction(()=>referenceVideosCache.filter(item=>item.imported).length===3);
   const denied=await userPage.evaluate(async()=>{const answers=[];for(const path of ["/platform/status","/platform/registrations","/platform/reset/preview"]){const response=await fetch(path,{method:path.endsWith("status")?"GET":"POST",headers:{...authHeaders(),"Content-Type":"application/json"},...(path.endsWith("status")?{}:{body:JSON.stringify(path.endsWith("registrations")?{display_name:"forbidden",request_key:crypto.randomUUID()}:{password:"not-used"})})});answers.push(response.status);}return answers;});
   assert.deepEqual(denied,[403,403,403]);await userContext.close();
  }
  await api("/platform/test-missing-media",{});
  const missing=await page.evaluate(id=>referenceVideosCache.find(v=>v.imported&&v.provenance.package_id===id).id,packages[0].package_id);
  await page.evaluate(id=>openReferenceVideoPlayer(id),missing);await page.waitForFunction(()=>document.getElementById("reference-video-player-status").textContent.includes("unavailable"));await page.evaluate(()=>videoPlayerDialog.close());
  await documents(page);await page.setViewportSize({width:390,height:844});await page.waitForFunction(()=>appSidebar.getBoundingClientRect().right<=0);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.locator('#sidebar-toggle').click();await page.waitForFunction(()=>sidebarToggle.getAttribute('aria-expanded')==='true');await page.locator('#app-sidebar [data-screen="documents"]').click();await page.waitForFunction(()=>appSidebar.getBoundingClientRect().right<=0);
  if(process.env.NAVIKA_SHOTS)await page.screenshot({path:process.env.NAVIKA_SHOTS.replace('.png','-mobile.png'),fullPage:true});await page.setViewportSize({width:1440,height:1000});
  if(process.env.NAVIKA_SHOTS)await page.screenshot({path:process.env.NAVIKA_SHOTS,fullPage:true});
  await page.evaluate(()=>showScreen("superadmin"));await page.locator('#superadmin-tabs [data-tab="ships"]').click();await page.locator('#sa-ship-reset-open').click();await page.locator('#sa-ship-reset-password').fill(PASSWORD);await page.locator('#sa-ship-reset-submit').click();
  await page.waitForFunction(()=>Boolean(saShipState.resetOperation));assert.match(await page.locator('#sa-ship-reset-preview').textContent(),/Imported packages: 4/); // Three published packages plus the failed intake are all in deployment scope.
  const ship=before.ship_id;await page.locator('#sa-ship-reset-password').fill(PASSWORD);await page.locator('#sa-ship-reset-confirmation').fill("RESET "+ship);await page.locator('#sa-ship-reset-submit').click();await page.waitForFunction(()=>!shipResetDialog.open);
  await api("/platform/test-restart",{});await page.evaluate(()=>loadSuperadminShips());await page.waitForFunction(()=>document.getElementById("sa-ship-status").textContent.includes("No ship registered"));
  const preserved=(await api("/platform/test-safety")).data;assert.deepEqual(preserved.defaults,before.defaults);assert.equal(preserved.credential,before.credential);assert.equal(preserved.ship_id,null);
  assert.deepEqual(errors,[]);assert.deepEqual(mutations,[],'Imported browsing must never call local mutation endpoints');
  console.log("PASS unified imported UX: local + multiple sources, colliding names/origin IDs, provenance, read-only Documents/Reports/Logbook/Pictures/Videos, actual playback, all browser roles, denied deployment APIs, no domain writes, missing media, responsive layout, controlled reset preserves Company/defaults.");
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});

