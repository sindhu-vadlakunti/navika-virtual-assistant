/* Real disposable Phase 2 services; no live migration/reset. Final Ship and Storage UX:
   fresh registration (with the one-time Platform content approval), Continue Registration
   with the same ship UUID, ready state, Data Summary, Manage Ship Users, reset dialog,
   re-registration and responsive layout. */
const assert=require("node:assert/strict");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const BASE=process.env.NAVIKA_PHASE2_FIXTURE_URL;
const PASSWORD="Disposable-browser-password-2036";
async function main(){
 assert.ok(BASE);assert.equal((await(await fetch(BASE+"/health")).json()).fixture_only,true);
 const browser=await chromium.launch({channel:"msedge",headless:true});
 const page=await browser.newPage({viewport:{width:1440,height:1000}});const errors=[];page.on("pageerror",e=>errors.push(e.message));
 const api=(path,body)=>page.evaluate(async([path,body])=>{const r=await fetch("/platform/"+path,{method:body===undefined?"GET":"POST",headers:{...authHeaders(),"Content-Type":"application/json"},...(body===undefined?{}:{body:JSON.stringify(body)})});return {status:r.status,data:await r.json()};},[path,body]);
 const action=async name=>{await page.locator('[data-tab-panel="ships"] [data-ship-action="'+name+'"]:visible').first().click();await page.waitForFunction(()=>!saShipState.busy);};
 const state=()=>page.evaluate(()=>document.getElementById("sa-ship-status").dataset.state);
 const text=selector=>page.locator(selector).textContent();
 async function register(name){
  const form=page.locator("#sa-ship-simple-registration");
  // The first Ship Super Admin is always "superadmin"; the operator enters only its password.
  assert.equal(await form.locator('[name="username"]').inputValue(),"superadmin");assert.equal(await form.locator('[name="username"]').getAttribute("readonly"),"");
  await form.locator('[name="display_name"]').fill(name);await form.locator('[name="password"]').fill(PASSWORD);
  await form.locator('[type="submit"]').click();await page.waitForFunction(()=>!saShipState.busy);
  assert.equal(await form.locator('[name="password"]').inputValue(),"");
 }
 async function preview(){
  await action("reset-preview");await page.locator('#sa-ship-reset-password').fill(PASSWORD);await page.locator('#sa-ship-reset-submit').click();
  await page.waitForFunction(()=>(Boolean(saShipState.resetOperation)||document.getElementById("sa-ship-reset-error").textContent)&&!shipResetDialog.dataset.busy);
  assert.equal(await page.locator("#sa-ship-reset-error").textContent(),"");
 }
 try{
  await page.goto(BASE);await page.waitForFunction(()=>document.getElementById("auth-screen").style.display==="flex");
  await page.locator("#role-admin-btn").click();await page.locator("#login-username").fill("fixture-company");await page.locator("#login-password").fill(PASSWORD);await page.locator("#login-password").press("Enter");
  await page.locator("#superadmin-panel").waitFor({state:"visible"});await page.locator('#superadmin-tabs [data-tab="ships"]').click();
  // State A: no ship registered -- only the registration form; engineering tools stay closed.
  await page.waitForFunction(()=>document.getElementById("sa-ship-status").textContent.includes("No ship registered"));
  assert.equal(await state(),"no_ship");
  for(const field of ["display_name","username","password"])assert.equal(await page.locator('#sa-ship-simple-registration [name="'+field+'"]').isVisible(),true);
  assert.equal(await page.locator("#sa-ship-advanced").getAttribute("open"),null);
  for(const hidden of ["#sa-ship-prepare","#sa-ship-ready-actions","#sa-ship-reset-open","#sa-ship-imports","#sa-ship-inventory table"])assert.equal(await page.locator(hidden).isVisible().catch(()=>false),false,hidden);
  assert.match(await text("#sa-ship-register-hint"),/approve the Platform reference content/);
  // The developer deployment action is shown separately, disabled with a reason when nothing is left to clear.
  assert.equal(await page.locator("#sa-ship-clear").isVisible(),true);
  assert.equal(await text("#sa-ship-clear-open"),"Reset / Clear NAVIKA");assert.equal(await page.locator("#sa-ship-clear-open").isDisabled(),true);
  assert.match(await text("#sa-ship-clear"),/Nothing to clear/);
  // Friendly server validation, never an exception class: the Platform name cannot become a ship account.
  const refused=await api("registrations",{display_name:"Bypass",request_key:crypto.randomUUID(),prepare:false,usernames:[],first_admin:{username:"fixture-company",password:PASSWORD}});
  assert.equal(refused.status,409);assert.doesNotMatch(refused.data.detail,/Error|Traceback/);assert.match(refused.data.detail,/username/i);
  await register("Browser fixture vessel");
  // State B: registration incomplete until the one-time Platform content approval.
  await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="incomplete");
  let status=(await api("status")).data;
  const registration=status.operations.find(op=>op.kind==="registration");const ship=registration.ship_id;
  assert.equal(status.deployment.action,"approve_references");assert.match(await text("#sa-ship-status"),/Registration incomplete/);
  assert.equal(await page.locator("#sa-ship-simple-registration").isVisible(),false,"A second ship cannot be started while one is incomplete");
  await action("approve-open");await page.locator("#sa-ship-prepare-dialog[open]").waitFor();
  await page.locator("#sa-ship-prepare-submit").click();await page.waitForFunction(()=>Boolean(saShipState.prepare.inventory)&&!document.getElementById("sa-ship-prepare-dialog").dataset.busy);
  assert.match(await text("#sa-ship-prepare-body"),/need a decision/);
  await page.locator('[data-prepare-bulk="revision"]').click();
  await page.locator("#sa-ship-prepare-submit").click();
  await page.waitForFunction(()=>!document.getElementById("sa-ship-prepare-dialog").open||document.getElementById("sa-ship-prepare-error").textContent);
  assert.equal(await text("#sa-ship-prepare-error"),"");
  await page.waitForFunction(()=>document.getElementById("sa-ship-continue-form"));
  assert.equal(await page.locator('#sa-ship-continue-form [name="username"]').inputValue(),"superadmin");
  await page.locator('#sa-ship-continue-form [name="password"]').fill(PASSWORD);await page.locator('#sa-ship-continue-form [type="submit"]').click();await page.waitForFunction(()=>!saShipState.busy);
  status=(await api("status")).data;assert.equal(status.installation.active_ship_id,ship,"Continue Registration keeps the same ship UUID");
  assert.equal(status.operations.filter(op=>op.kind==="registration").length,1);
  assert.equal(await state(),"restart_required");assert.match(await text("#sa-ship-next"),/Refresh after restart/);
  // State C: ready.
  await api("test-restart",{});await action("refresh");await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="ready");
  assert.match(await text("#sa-ship-status"),/Active · Ready/);assert.match(await text("#sa-ship-status"),/Browser fixture vessel/);
  for(const visible of ['[data-ship-action="manage-users"]','[data-ship-action="summary"]',"#sa-ship-reset-open"])assert.equal(await page.locator(visible).isVisible(),true,visible);
  await action("summary");assert.match(await text("#sa-ship-summary"),/Ship customizations/);assert.match(await text("#sa-ship-summary"),/Imported packages/);
  await action("manage-users");await page.waitForFunction(()=>!document.querySelector('[data-tab-panel="users"]').hidden);
  await page.waitForFunction(()=>document.getElementById("superadmin-users-list").textContent.includes("Ship Super Admin"));
  assert.equal(await text("#superadmin-users-shipsa"),"1");
  assert.ok(await page.locator('[data-user-remove="superadmin"][disabled]').count(),"The last Ship Super Admin cannot be removed");
  await page.locator('#superadmin-tabs [data-tab="ships"]').click();await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="ready");
  // Reset dialog: cancel, wrong confirmation, then the exact confirmation.
  assert.equal(await page.locator("#sa-ship-clear").isVisible(),false,"Ready uses Reset NAVIKA for New Ship");
  await action("reset-preview");assert.equal(await page.locator("#sa-ship-reset-dialog").isVisible(),true);
  assert.equal(await text("#sa-ship-reset-title"),"Reset NAVIKA?");
  assert.match(await text("#sa-ship-reset-facts"),/Browser fixture vessel/);assert.match(await text("#sa-ship-reset-facts"),/Registered/);
  assert.match(await text("#sa-ship-reset-removed"),/Imported ship packages/);assert.match(await text("#sa-ship-reset-preserved"),/Platform Super Admin/);
  assert.equal(await page.locator("#sa-ship-reset-confirmation").isVisible(),false,"Confirmation appears only with the server preview");
  await page.locator("#sa-ship-reset-cancel").click();assert.equal((await api("status")).data.installation.active_ship_id,ship);
  await page.locator('#sa-ship-reset-open').click();await page.locator('#sa-ship-reset-password').fill("not-the-password");await page.locator('#sa-ship-reset-submit').click();
  await page.waitForFunction(()=>document.getElementById("sa-ship-reset-error").textContent.includes("Platform Super Admin password was not accepted"));
  assert.doesNotMatch(await text("#sa-ship-reset-error"),/ValueError|Error:/);
  await page.locator("#sa-ship-reset-cancel").click();await page.waitForFunction(()=>!shipResetDialog.open);
  await preview();
  assert.match(await text("#sa-ship-reset-preview"),/accounts\/users.json/);assert.equal(await text("#sa-ship-reset-submit"),"Reset NAVIKA");
  await page.locator("#sa-ship-reset-password").fill(PASSWORD);await page.locator("#sa-ship-reset-confirmation").fill("wrong confirmation");await page.locator("#sa-ship-reset-submit").click();
  await page.waitForFunction(()=>document.getElementById("sa-ship-reset-error").textContent.includes("does not match"));
  assert.equal((await api("status")).data.installation.active_ship_id,ship);
  await page.locator("#sa-ship-reset-cancel").click();
  await page.waitForFunction(()=>!shipResetDialog.open);assert.equal((await api("status")).data.installation.maintenance,0);
  await preview();await page.locator("#sa-ship-reset-password").fill(PASSWORD);await page.locator("#sa-ship-reset-confirmation").fill("RESET "+ship);await page.locator("#sa-ship-reset-submit").click();
  await page.waitForFunction(()=>!shipResetDialog.open);
  await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="restart_required");
  await api("test-restart",{});await action("refresh");await page.waitForFunction(()=>document.getElementById("sa-ship-status").textContent.includes("No ship registered"));
  assert.equal(await page.locator("#sa-ship-clear-open").isDisabled(),true);
  // Platform content is already approved: the next registration completes directly.
  assert.doesNotMatch(await text("#sa-ship-register-hint"),/approve/);
  await register("Next deployment");const next=(await api("status")).data.installation.active_ship_id;assert.ok(next&&next!==ship);
  await api("test-restart",{});await action("refresh");await page.waitForFunction(()=>document.getElementById("sa-ship-status").dataset.state==="ready");
  assert.doesNotMatch(await text("#sa-ship-message"),/Restart NAVIKA/i);
  // State D rendering: one next action, no raw operation internals on the main page.
  await page.evaluate(()=>renderShipStatus({...saShipState.status,deployment:{state:"recovery_required",action:"retry_reset",kind:"reset",operation_id:"op-1",reason:"A deployment operation was interrupted and must be completed or rolled back.",ship:saShipState.status.deployment.ship}}));
  assert.match(await text("#sa-ship-status"),/Recovery required/);
  assert.deepEqual(await page.locator("#sa-ship-next button").allTextContents(),["Retry Reset","Roll Back"]);
  assert.equal(await page.locator("#sa-ship-ready-actions").isVisible(),false);
  // A backend older than the page has no deployment state: never shown as "No ship registered".
  await page.evaluate(()=>renderShipStatus({...saShipState.status,deployment:undefined}));
  assert.equal(await state(),"restart_required");assert.match(await text("#sa-ship-status"),/older than this page/);
  assert.equal(await page.locator("#sa-ship-simple-registration").isVisible(),false);assert.equal(await page.locator("#sa-ship-clear").isVisible(),false);
  await action("refresh");
  // Recovery / Migration Tools hold the engineering surface.
  await page.locator("#sa-ship-advanced > summary").click();assert.match(await text("#sa-ship-advanced"),/Operation journal/);
  assert.doesNotMatch(await text("#sa-ship-operations"),/ValueError|OSError/);
  await page.setViewportSize({width:390,height:844});await page.waitForFunction(()=>!appSidebar.classList.contains('mobile-open')&&appSidebar.getBoundingClientRect().right<=0);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.locator('#sa-ship-status').scrollIntoViewIfNeeded();
  assert.deepEqual(errors,[]);
  if(process.env.NAVIKA_SHOTS)await page.screenshot({path:process.env.NAVIKA_SHOTS,fullPage:true});
  console.log("PASS Ship and Storage UX: no-ship form, friendly errors, one-time Platform content approval, Continue Registration with the same UUID, restart verification, ready state, Data Summary, Manage Ship Users, last Ship SA guard, reset dialog/cancel/wrong password/exact confirmation, re-registration, recovery state, developer tools, responsive layout.");
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
