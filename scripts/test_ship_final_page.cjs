/* Final Ship Management browser checks on marker-guarded disposable fixtures only.
   NAVIKA_SHIP_FIXTURE_URL   phase2_fixture_server.py --phase3 (registered ship, captain = Ship Super Admin)
   NAVIKA_LEGACY_FIXTURE_URL phase2_fixture_server.py --legacy (synthetic legacy accounts/records)
   NAVIKA_CLEAR_FIXTURE_URL  a second, separate --legacy fixture (cleared instead of prepared) */
const assert=require("node:assert/strict");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const SHIP=process.env.NAVIKA_SHIP_FIXTURE_URL,LEGACY=process.env.NAVIKA_LEGACY_FIXTURE_URL,CLEAR=process.env.NAVIKA_CLEAR_FIXTURE_URL;
const PASSWORD="Disposable-browser-password-2036";
async function login(page,base,user,role){
 await page.goto(base);await page.waitForFunction(()=>document.getElementById("auth-screen").style.display==="flex");
 await page.locator(role==="user"?"#role-user-btn":"#role-admin-btn").click();await page.locator("#login-username").fill(user);await page.locator("#login-password").fill(PASSWORD);await page.locator("#login-password").press("Enter");
 await page.waitForFunction(()=>currentUser?.token);
}
async function shipCustomization(browser,errors){
 assert.equal((await(await fetch(SHIP+"/health")).json()).fixture_only,true);
 // The Platform Super Admin receives the staged synthetic packages through the real intake path.
 const company=await browser.newPage();company.on("pageerror",e=>errors.push(e.message));await login(company,SHIP,"fixture-company","admin");
 const received=await company.evaluate(async()=>{const list=(await (await fetch("/platform/test-packages",{headers:authHeaders()})).json()).packages;let count=0;
  for(const pkg of list.filter(item=>!item.invalid)){const r=await fetch("/imports/staging/"+pkg.package_id+"/receive",{method:"POST",headers:authHeaders()});if(r.ok)count++;}return count;});
 assert.equal(received,3);await company.close();
 const page=await browser.newPage({viewport:{width:1440,height:1000}});page.on("pageerror",e=>errors.push(e.message));
 await login(page,SHIP,"captain","admin");
 assert.equal(await page.evaluate(()=>currentUser.role),"ship_superadmin");
 await page.waitForFunction(()=>/SHIP SUPER ADMIN/.test(document.querySelector("#side-user-role b").textContent));
 // Tools: the launcher names the registered ship; the dialog marks Platform items Default.
 await page.evaluate(()=>{openLibrarySection("tools-library");});
 const launcher=page.locator('#tools-library-screen [data-ship-customize="tools"]');
 await page.waitForFunction(()=>!document.querySelector('#tools-library-screen [data-ship-customize="tools"]').hidden);
 assert.equal(await launcher.textContent(),"Customize for Local Fixture Ship");
 await launcher.click();await page.locator("#ship-content-dialog[open]").waitFor();
 await page.waitForFunction(()=>document.querySelectorAll("#ship-content-list .ship-content-item").length===2);
 assert.equal(await page.locator("#ship-content-list .provenance-badge--default").count(),2);
 // Edit an inherited item -> Local badge in the editor and on the Tools page.
 await page.locator('#ship-content-list [data-ship-content-action="edit"][data-item="TOOL-102"]').click();
 await page.locator('#ship-content-fields [name="name"]').fill("Digital Torque Wrench");
 await page.locator('#ship-content-form [type="submit"]').click();
 await page.waitForFunction(()=>document.getElementById("ship-content-message").textContent.includes("Saved for this ship"));
 await page.waitForFunction(()=>document.getElementById("ship-content-list").textContent.includes("Local · Local Fixture Ship"));
 // Add a ship-only item, hide a Platform item, then restore it.
 await page.waitForFunction(()=>!shipContentState.busy&&document.querySelectorAll("#ship-content-list .ship-content-item").length===2);
 await page.locator("#ship-content-add").click();await page.locator('#ship-content-fields [name="name"]').fill("RF Power Meter");
 await page.locator('#ship-content-form [type="submit"]').click();await page.waitForFunction(()=>document.getElementById("ship-content-message").textContent.includes("added"));
 await page.waitForFunction(()=>!shipContentState.busy&&document.querySelectorAll("#ship-content-list .ship-content-item").length===3);
 await page.locator('#ship-content-list [data-ship-content-action="hide"][data-item="TOOL-101"]').click();
 await page.waitForFunction(()=>document.querySelector("#ship-content-list .ship-content-item.is-hidden"));
 await page.locator("[data-ship-content-close]").click();
 await page.waitForFunction(()=>Array.isArray(toolsDataCache)&&toolsDataCache.length===2);
 const names=await page.evaluate(()=>toolsDataCache.map(tool=>tool.name).sort());
 assert.deepEqual(names,["Digital Torque Wrench","RF Power Meter"]);
 assert.equal(await page.locator("#tools-body .provenance-badge--local").count(),2);
 assert.equal(await page.locator("#tools-body .provenance-badge--default").count(),0,"Pages show Local only; Default stays implied");
 await launcher.click();await page.waitForFunction(()=>document.querySelector("#ship-content-list .ship-content-item.is-hidden"));
 await page.locator('#ship-content-list [data-ship-content-action="restore"][data-item="TOOL-101"]').click();
 await page.waitForFunction(()=>document.getElementById("ship-content-message").textContent.includes("Platform default restored"));
 // Safety checklist: hide a warning for this ship only.
 await page.locator("#ship-content-category").selectOption("safety");
 await page.waitForFunction(()=>document.querySelectorAll("#ship-content-list .ship-content-item").length===2);
 await page.locator('#ship-content-list [data-ship-content-action="hide"][data-item="SAFETY-002"]').click();
 await page.waitForFunction(()=>document.querySelector("#ship-content-list .ship-content-item.is-hidden"));
 await page.locator("[data-ship-content-close]").click();
 await page.evaluate(()=>{openLibrarySection("safety-library");});await page.waitForFunction(()=>Array.isArray(safetyDataCache)&&safetyDataCache.length===1);
 // Imported references stay read-only for the Ship Super Admin as well.
 await page.evaluate(()=>{showScreen("documents");openDocuments();});await page.waitForFunction(()=>docState.loaded&&documentsCache.some(file=>file.imported));
 assert.ok(await page.locator("#doc-view .imported-badge").count()>0);
 const importedDoc=await page.evaluate(()=>docKey(documentsCache.find(file=>file.imported&&file.type==="pdf")));
 await page.locator('[data-doc-details="'+importedDoc+'"]').click();assert.equal(await page.locator("#doc-drawer [data-doc-delete],#doc-drawer [data-doc-rename]").count(),0);await page.evaluate(()=>closeDocumentDialogs());
 // Backend boundary: the Ship Super Admin cannot reach Platform Super Admin controls.
 const denied=await page.evaluate(async()=>{const out=[];for(const [path,method] of [["/platform/status","GET"],["/platform/registrations","POST"],["/platform/reset/preview","POST"],["/imports/staging","GET"]]){out.push((await fetch(path,{method,headers:{...authHeaders(),"Content-Type":"application/json"},...(method==="POST"?{body:"{}"}:{})})).status);}return out;});
 assert.ok(denied.every(code=>code===403||code===422),String(denied));
 // A technician never sees the launcher and is refused by the server.
 const tech=await browser.newPage();tech.on("pageerror",e=>errors.push(e.message));await login(tech,SHIP,"fixture-tech","user");
 await tech.evaluate(()=>{openLibrarySection("tools-library");});assert.equal(await tech.locator('[data-ship-customize="tools"]').isVisible(),false);
 assert.equal(await tech.evaluate(async()=>(await fetch("/ship-content/tools",{headers:authHeaders()})).status),403);
 await page.setViewportSize({width:390,height:844});await page.evaluate(()=>{openLibrarySection("tools-library");});
 await page.locator('[data-ship-customize="tools"]').click();await page.locator("#ship-content-dialog[open]").waitFor();
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 const box=await page.locator("#ship-content-dialog").boundingBox();assert.ok(box.width<=390-16,"Dialog keeps a side gutter on phones");
 await page.waitForFunction(()=>document.querySelectorAll("#ship-content-list .ship-content-item").length>0);
 if(process.env.NAVIKA_SHOTS)await page.screenshot({path:process.env.NAVIKA_SHOTS.replace(".png","-customize-mobile.png")});
 await page.close();await tech.close();
}
async function legacyPreparation(browser,errors){
 assert.equal((await(await fetch(LEGACY+"/health")).json()).fixture_only,true);
 const page=await browser.newPage({viewport:{width:1440,height:1000}});page.on("pageerror",e=>errors.push(e.message));
 const api=(path,body)=>page.evaluate(async([path,body])=>{const r=await fetch(path,{method:body===undefined?"GET":"POST",headers:{...authHeaders(),"Content-Type":"application/json"},...(body===undefined?{}:{body:JSON.stringify(body)})});return {status:r.status,data:await r.json()};},[path,body]);
 await login(page,LEGACY,"fixture-company","admin");await page.locator("#superadmin-panel").waitFor({state:"visible"});
 await page.locator('#superadmin-tabs [data-tab="ships"]').click();
 await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="needs_preparation");
 assert.match(await page.locator("#sa-ship-status").textContent(),/must be prepared before/);
 assert.equal(await page.locator("#sa-ship-simple-registration").isVisible(),false,"The direct path is replaced by preparation");
 const direct=await api("/platform/registrations",{display_name:"Bypass",request_key:crypto.randomUUID(),first_admin:{username:"other",password:PASSWORD}});
 assert.equal(direct.status,409);assert.equal(direct.data.detail,"Existing NAVIKA data must be prepared before this installation can be registered.");
 const wizard=page.locator("#sa-ship-prepare-dialog");const submit=page.locator("#sa-ship-prepare-submit");
 const settle=()=>page.waitForFunction(()=>!document.getElementById("sa-ship-prepare-dialog").dataset.busy);
 await page.locator('[data-ship-action="prepare-open"]').click();await wizard.locator("[open]").or(wizard).waitFor();
 await page.locator("#sa-prepare-name").fill("Legacy Vessel");
 assert.equal(await page.locator("[data-prepare-account]:checked").count(),2);
 await submit.click();await settle();
 await page.waitForFunction(()=>saShipState.status.deployment.state==="preparing");
 assert.equal(await submit.textContent(),"Take inventory");await submit.click();await settle();
 assert.equal(await submit.textContent(),"Verify backup and rehearse");
 await page.locator('[data-prepare-bulk="revision"]').click();await submit.click();await settle();
 await page.waitForFunction(()=>saShipState.status.deployment.action==="activate");
 assert.match(await page.locator("#sa-ship-prepare-body").textContent(),/Nothing has changed in active use yet/);
 const confirmation=await page.locator("#sa-ship-prepare-body code").textContent();
 await page.locator("#sa-prepare-password").fill("not-the-company-password");await page.locator("#sa-prepare-confirmation").fill(confirmation);await submit.click();await settle();
 assert.match(await page.locator("#sa-ship-prepare-error").textContent(),/Platform Super Admin password was not accepted/);
 await page.locator("#sa-prepare-password").fill(PASSWORD);await page.locator("#sa-prepare-confirmation").fill(confirmation);await submit.click();await settle();
 await page.waitForFunction(()=>saShipState.status.deployment.state==="restart_required");
 assert.match(await page.locator("#sa-ship-prepare-body").textContent(),/Restart NAVIKA/);
 await page.locator("[data-prepare-close]").click();
 await api("/platform/test-restart",{});await page.locator('[data-tab-panel="ships"] [data-ship-action="refresh"]').first().click();
 await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="ready");
 assert.match(await page.locator("#sa-ship-status").textContent(),/Legacy Vessel/);
 await page.locator('[data-ship-action="manage-users"]').click();
 await page.waitForFunction(()=>document.getElementById("superadmin-users-list").textContent.includes("legacy-captain"));
 assert.equal(await page.locator("#superadmin-users-shipsa").textContent(),"0","Migrated accounts keep their roles until the Platform Super Admin appoints a Ship Super Admin");
 await page.close();
}
const DEPLOYMENT=[["/platform/status","GET"],["/platform/registrations","POST"],["/platform/reset/preview","POST"],["/platform/maintenance","POST"],
 ["/platform/operations/00000000-0000-4000-8000-000000000000/rollback","POST"],["/platform/migration/00000000-0000-4000-8000-000000000000/activate","POST"]];
const deploymentCodes=page=>page.evaluate(async routes=>{const out=[];for(const [path,method] of routes)out.push((await fetch(path,{method,headers:{...authHeaders(),"Content-Type":"application/json"},...(method==="POST"?{body:"{}"}:{})})).status);return out;},DEPLOYMENT);
async function legacyClear(browser,errors){
 // legacy operational data + no active ship -> Clear NAVIKA -> preview -> confirm -> restart -> clean -> register.
 assert.equal((await(await fetch(CLEAR+"/health")).json()).fixture_only,true);
 // Existing legacy accounts never see or reach the deployment controls.
 const legacyAdmin=await browser.newPage();legacyAdmin.on("pageerror",e=>errors.push(e.message));await login(legacyAdmin,CLEAR,"legacy-captain","admin");
 assert.equal(await legacyAdmin.locator("#side-superadmin-btn").isVisible().catch(()=>false),false);
 assert.ok((await deploymentCodes(legacyAdmin)).every(code=>code===403));await legacyAdmin.close();
 const page=await browser.newPage({viewport:{width:1440,height:1000}});page.on("pageerror",e=>errors.push(e.message));
 const api=(path,body)=>page.evaluate(async([path,body])=>{const r=await fetch(path,{method:body===undefined?"GET":"POST",headers:{...authHeaders(),"Content-Type":"application/json"},...(body===undefined?{}:{body:JSON.stringify(body)})});return {status:r.status,data:await r.json()};},[path,body]);
 const text=selector=>page.locator(selector).textContent();
 const settle=()=>page.waitForFunction(()=>!shipResetDialog.dataset.busy&&!saShipState.busy);
 await login(page,CLEAR,"fixture-company","admin");await page.locator("#superadmin-panel").waitFor({state:"visible"});
 await page.locator('#superadmin-tabs [data-tab="ships"]').click();
 await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="needs_preparation");
 assert.match(await text("#sa-ship-prepare"),/Existing Installation Detected/);
 assert.equal(await page.locator('[data-ship-action="prepare-open"]').isVisible(),true);
 assert.equal(await text("#sa-ship-clear-open"),"Clear NAVIKA and Start Fresh");assert.equal(await page.locator("#sa-ship-clear-open").isEnabled(),true);
 assert.equal(await page.locator("#sa-ship-simple-registration").isVisible(),false);
 // Cancel before anything is previewed: nothing is recorded.
 await page.locator("#sa-ship-clear-open").click();await page.locator("#sa-ship-reset-dialog[open]").waitFor();
 assert.equal(await text("#sa-ship-reset-title"),"Reset NAVIKA?");assert.match(await text("#sa-ship-reset-facts"),/Legacy · unregistered/);
 assert.match(await text("#sa-ship-reset-removed"),/Existing operational accounts/);assert.match(await text("#sa-ship-reset-preserved"),/Platform reference content/);
 await page.locator("#sa-ship-reset-cancel").click();await page.waitForFunction(()=>!shipResetDialog.open);
 assert.equal((await api("/platform/status")).data.operations.filter(op=>op.kind==="reset").length,0);
 // Wrong password: friendly refusal. Right password: server preview with the exact confirmation.
 await page.locator("#sa-ship-clear-open").click();await page.locator("#sa-ship-reset-password").fill("not-the-password");await page.locator("#sa-ship-reset-submit").click();await settle();
 assert.match(await text("#sa-ship-reset-error"),/Platform Super Admin password was not accepted/);assert.doesNotMatch(await text("#sa-ship-reset-error"),/Error/);
 await page.locator("#sa-ship-reset-password").fill(PASSWORD);await page.locator("#sa-ship-reset-submit").click();await settle();
 assert.equal(await text("#sa-ship-reset-error"),"");
 assert.match(await text("#sa-ship-reset-preview"),/RESET NAVIKA/);assert.match(await text("#sa-ship-reset-preview"),/data\/users.json/);
 assert.doesNotMatch(await text("#sa-ship-reset-preview"),/Processed_Dataset|superadmin/);
 // A preview survives a page refresh as the single next action.
 await page.locator("#sa-ship-reset-password").fill(PASSWORD);await page.locator("#sa-ship-reset-confirmation").fill("RESET wrong");await page.locator("#sa-ship-reset-submit").click();await settle();
 assert.match(await text("#sa-ship-reset-error"),/does not match/);
 await page.locator("#sa-ship-reset-password").fill(PASSWORD);await page.locator("#sa-ship-reset-confirmation").fill("RESET NAVIKA");await page.locator("#sa-ship-reset-submit").click();
 await page.waitForFunction(()=>!shipResetDialog.open);
 await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="restart_required");
 assert.equal(await page.locator("#sa-ship-clear").isVisible(),false);
 await api("/platform/test-restart",{});await page.locator('[data-tab-panel="ships"] [data-ship-action="refresh"]').first().click();
 await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="no_ship");
 assert.equal(await page.locator("#sa-ship-simple-registration").isVisible(),true);
 assert.equal(await page.locator("#sa-ship-clear-open").isDisabled(),true);assert.match(await text("#sa-ship-clear"),/Nothing to clear/);
 // Register the next ship immediately (one-time Platform content approval, then Continue Registration).
 const form=page.locator("#sa-ship-simple-registration");
 await form.locator('[name="display_name"]').fill("Fresh Vessel");assert.equal(await form.locator('[name="username"]').inputValue(),"superadmin");await form.locator('[name="password"]').fill(PASSWORD);
 await form.locator('[type="submit"]').click();await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="incomplete");
 if((await api("/platform/status")).data.deployment.action==="approve_references"){
  await page.locator('[data-ship-action="approve-open"]').click();await page.locator("#sa-ship-prepare-dialog[open]").waitFor();
  const busy=()=>page.waitForFunction(()=>!document.getElementById("sa-ship-prepare-dialog").dataset.busy);
  await page.locator("#sa-ship-prepare-submit").click();await busy();
  if(await page.locator('[data-prepare-bulk="revision"]').count())await page.locator('[data-prepare-bulk="revision"]').click();
  await page.locator("#sa-ship-prepare-submit").click();await page.waitForFunction(()=>document.getElementById("sa-ship-continue-form"));
 }
 await page.locator('#sa-ship-continue-form [name="password"]').fill(PASSWORD);await page.locator('#sa-ship-continue-form [type="submit"]').click();
 await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="restart_required");
 await api("/platform/test-restart",{});await page.locator('[data-tab-panel="ships"] [data-ship-action="refresh"]').first().click();
 await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="ready");
 assert.match(await text("#sa-ship-status"),/Fresh Vessel/);
 assert.equal(await page.locator("#sa-ship-reset-open").isVisible(),true);
 // The new Ship Super Admin has no deployment surface and is refused by the server.
 const shipSa=await browser.newPage();shipSa.on("pageerror",e=>errors.push(e.message));await login(shipSa,CLEAR,"superadmin","admin");
 assert.equal(await shipSa.evaluate(()=>currentUser.role),"ship_superadmin");
 assert.equal(await shipSa.locator("#side-superadmin-btn").isVisible().catch(()=>false),false);
 assert.ok((await deploymentCodes(shipSa)).every(code=>code===403));
 await page.setViewportSize({width:390,height:844});await page.locator("#sa-ship-reset-open").click();await page.locator("#sa-ship-reset-dialog[open]").waitFor();
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 if(process.env.NAVIKA_SHOTS)await page.screenshot({path:process.env.NAVIKA_SHOTS.replace(".png","-reset-mobile.png")});
 await page.locator("#sa-ship-reset-cancel").click();
 await shipSa.close();await page.close();
}
async function main(){
 assert.ok(SHIP&&LEGACY&&CLEAR,"Set NAVIKA_SHIP_FIXTURE_URL, NAVIKA_LEGACY_FIXTURE_URL and NAVIKA_CLEAR_FIXTURE_URL");
 const browser=await chromium.launch({channel:"msedge",headless:true});const errors=[];
 try{
  await shipCustomization(browser,errors);
  await legacyPreparation(browser,errors);
  await legacyClear(browser,errors);
  assert.deepEqual(errors,[]);
  console.log("PASS final Ship Management UX: Ship Super Admin role, Customize for <ship>, Default/Local badges, add/edit/hide/restore, safety hide, imported read-only, platform denied, technician denied, mobile dialog; Prepare Existing Installation: blocked direct registration with friendly error, accounts, inventory, rehearsal, wrong/right Platform Super Admin password, activation, restart, ready, roles kept; Clear NAVIKA: legacy accounts denied, dialog/cancel/wrong password/preview/wrong and exact confirmation, restart, clean unregistered state, immediate re-registration, Ship Super Admin denied, mobile dialog.");
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
