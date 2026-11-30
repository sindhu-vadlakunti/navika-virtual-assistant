/* Ship and Storage (Platform Admin). The page follows the server's deployment
   state (GET /platform/status -> deployment); passwords live only in request bodies.
   Normal work: register, manage users, data summary, reset. Phase 2 engineering
   controls stay available under Recovery / Migration Tools. */
const saShipState = { inventory: null, rehearsalKey: null, registrationKey: null, status: null, busy: false,
  prepare: { mode: "migration", inventory: null, rehearsalKey: null, requestKey: null } };
async function saShipRequest(path, body) {
  if (currentUser?.role !== "superadmin") throw new Error("Platform Admin access is required.");
  const response = await fetch(API_BASE + "/platform/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { ...authHeaders(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    cache: "no-store"
  });
  if (handleUnauthorized(response)) throw new Error("Please sign in again.");
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : data.detail?.message || "The deployment request could not be completed."), { code: data.detail?.code || "" });
  return data;
}
function saShipMessage(text) { document.getElementById("sa-ship-message").textContent = text; }
const shipDate = value => { const date = new Date(value); return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(); };

async function loadSuperadminShips() {
  if (currentUser?.role !== "superadmin") return;
  const generation = assistantConversationGeneration;
  if (typeof loadVisualGuideApp === "function") void loadVisualGuideApp();
  try {
    const data = await saShipRequest("status");
    if (generation !== assistantConversationGeneration || currentUser?.role !== "superadmin") return;
    saShipState.status = data;
    renderShipStatus(data);
    renderShipTools(data);
  } catch (error) { saShipMessage(error.message); }
}

// ---- Normal workflow: one state, one next action -----------------------------------------
const SHIP_STATE_TITLES = {
  no_ship: "Ship Registration", needs_preparation: "No ship registered", preparing: "Preparing existing installation",
  incomplete: "Registration incomplete", restart_required: "Restart required", recovery_required: "Recovery required",
  reset_pending: "Reset preview open", ready: "Registered Ship",
};
// A backend started before the deployment service existed returns no deployment state;
// never guess "No ship registered" from that.
const OUTDATED_BACKEND = { state: "restart_required", action: "restart", reason: "This NAVIKA backend is older than this page. Restart NAVIKA, then refresh this page." };
const CLEAR_TEXT = {
  no_ship: "Nothing to clear: no ship is registered and no ship or local data is present.",
  needs_preparation: "Discard the existing operational data instead of preparing it, and return NAVIKA to a clean unregistered state. Platform content and the Platform Admin are kept.",
  preparing: "Abandon this preparation and discard the existing operational data instead. Platform content and the Platform Admin are kept.",
};
function renderShipStatus(data) {
  const deployment = data.deployment || OUTDATED_BACKEND;
  const state = deployment.state;
  const ship = deployment.ship;
  const root = document.getElementById("sa-ship-status");
  root.dataset.state = state;
  const facts = ship ? '<dl><dt>Status</dt><dd>' + escapeHtml(state === "ready" ? "Active · Ready" : SHIP_STATE_TITLES[state]) + '</dd>' +
    (ship.created_at ? '<dt>Registration date</dt><dd>' + escapeHtml(shipDate(ship.created_at)) + '</dd>' : "") +
    '<dt>Ship identifier</dt><dd title="' + escapeHtml(ship.ship_id) + '">' + escapeHtml(ship.ship_id.slice(0, 8)) + '</dd></dl>' : "";
  root.innerHTML = '<h3>' + escapeHtml(SHIP_STATE_TITLES[state] || "Ship Registration") + '</h3>' +
    (ship ? '<strong>' + escapeHtml(ship.display_name) + '</strong>' : '') +
    (state === "ready" ? "" : '<p class="sa-ship-reason">' + escapeHtml(deployment.reason || "") + '</p>') + facts;

  const form = document.getElementById("sa-ship-simple-registration");
  form.hidden = state !== "no_ship";
  document.getElementById("sa-ship-register-hint").textContent = deployment.references_ready === false
    ? "At least 14 characters. The Ship Super Admin signs in as superadmin with this password. The first registration also asks you to approve the Platform reference content once."
    : "At least 14 characters. The Ship Super Admin signs in as superadmin with this password and manages this ship's Admins, Users and ship content. PlatformAdmin stays separate.";
  document.getElementById("sa-ship-prepare").hidden = state !== "needs_preparation";
  // Clear/Reset outside the ready state: shown wherever the server reports it (disabled when nothing is left).
  const clear = document.getElementById("sa-ship-clear");
  clear.hidden = typeof deployment.clear !== "boolean";
  if (!clear.hidden) {
    document.getElementById("sa-ship-clear-text").textContent = deployment.clear ? CLEAR_TEXT[state] || CLEAR_TEXT.needs_preparation : CLEAR_TEXT.no_ship;
    const open = document.getElementById("sa-ship-clear-open");
    open.textContent = deployment.clear ? "Clear NAVIKA and Start Fresh" : "Reset / Clear NAVIKA";
    open.disabled = !deployment.clear;
    open.toggleAttribute("data-unavailable", !deployment.clear);
  }
  document.getElementById("sa-ship-ready-actions").hidden = state !== "ready";
  document.getElementById("sa-ship-imports").hidden = state !== "ready";
  const summary = document.getElementById("sa-ship-summary");
  if (state !== "ready") { summary.hidden = true; summary.innerHTML = ""; }
  else if (!summary.hidden) renderShipSummary(deployment.summary);
  renderShipNext(deployment);
  saShipMessage(state === "restart_required" ? "Restart NAVIKA, then select Refresh to verify this deployment change." : "");
}

function renderShipNext(deployment) {
  const next = document.getElementById("sa-ship-next");
  const button = (action, label, primary = true) => '<button type="button" class="wp-btn' + (primary ? " wp-btn--primary" : "") + '" data-ship-action="' + action + '" data-operation="' + escapeHtml(deployment.operation_id || "") + '">' + label + '</button>';
  let html = "";
  if (deployment.state === "incomplete" && deployment.action === "approve_references") {
    html = '<p>Approve the Platform reference content once. Then continue the registration with the same ship identity.</p><div class="sa-ship-actions">' + button("approve-open", "Approve Platform Content") + "</div>";
  } else if (deployment.state === "incomplete") {
    const request = deployment.request || {};
    saShipState.registrationKey = request.request_key || saShipState.registrationKey;
    html = '<form id="sa-ship-continue-form" class="sa-ship-form"><p>Re-enter the Ship Super Admin password to continue. The same ship identity is kept.</p>' +
      '<label>Ship name<input name="display_name" value="' + escapeHtml(request.display_name || "") + '" readonly></label>' +
      '<label>Ship Super Admin username<input name="username" value="' + escapeHtml(request.first_admin || "") + '" readonly></label>' +
      '<label>Ship Super Admin password<input name="password" type="password" minlength="14" maxlength="72" required autocomplete="new-password"></label>' +
      '<div class="sa-ship-actions"><button type="submit" class="wp-btn wp-btn--primary">Continue Registration</button></div></form>';
  } else if (deployment.state === "preparing") {
    html = '<div class="sa-ship-actions">' + button("prepare-open", "Continue Preparation") + "</div>";
  } else if (deployment.state === "restart_required") {
    html = '<p>Close NAVIKA with Stop NAVIKA, start it again, then refresh. Verification completes automatically on restart.</p><div class="sa-ship-actions">' + button("refresh", "Refresh after restart") + "</div>";
  } else if (deployment.state === "reset_pending") {
    html = '<div class="sa-ship-actions">' + button("reset-execute", "Continue Reset") + "</div>";
  } else if (deployment.state === "recovery_required") {
    const actions = { retry_reset: ["reset-execute", "Retry Reset"], retry_activation: ["activate", "Retry Activation"],
      resume_rollback: ["rollback", "Resume Roll Back"], leave_maintenance: ["resume", "Leave Maintenance"], recover: ["tools-open", "Open Recovery Tools"] };
    const [action, label] = actions[deployment.action] || actions.recover;
    html = '<div class="sa-ship-actions">' + button(action, label) +
      (["reset", "migration"].includes(deployment.kind) && deployment.action !== "resume_rollback" ? button("rollback", "Roll Back", false) : "") + "</div>";
  }
  next.hidden = !html;
  next.innerHTML = html;
}

function renderShipSummary(summary) {
  const rows = [["Local documents", summary?.documents], ["Logbook entries", summary?.logbook_entries], ["Local videos", summary?.videos],
    ["Pictures", summary?.pictures], ["Imported packages", summary?.imported_packages], ["Imported source ships", summary?.imported_sources],
    ["Ship customizations", summary?.ship_customizations]];
  document.getElementById("sa-ship-summary").innerHTML = '<h3>Data Summary</h3><dl class="sa-ship-counts">' +
    rows.map(([label, value]) => '<dt>' + label + '</dt><dd>' + (value === null || value === undefined ? "Unavailable" : escapeHtml(String(value))) + '</dd>').join("") + "</dl>";
}

// ---- Recovery / Migration Tools (developer surface, unchanged behaviour) ------------------
function renderShipTools(data) {
  const accounts = document.getElementById("sa-ship-accounts");
  if (accounts.dataset.loaded !== currentUser?.token) {
    accounts.dataset.loaded = currentUser?.token || "";
    accounts.innerHTML = data.accounts.map(account => '<label><input type="checkbox" name="ship_account" value="' + escapeHtml(account.username) + '"> ' + escapeHtml(account.username) + " (" + escapeHtml(roleLabel(account.role)) + ")</label>").join("");
  }
  const select = document.getElementById("sa-ship-registration-select");
  const selected = select.value;
  select.innerHTML = data.operations.filter(op => op.kind === "registration" && op.request.prepare && op.state !== "complete").map(op => '<option value="' + op.operation_id + '">' + escapeHtml(op.request.display_name) + " | " + op.ship_id + "</option>").join("");
  if ([...select.options].some(option => option.value === selected)) select.value = selected;
  document.getElementById("sa-ship-engineering-status").textContent = "Mode: " + data.installation.mode + (data.installation.maintenance ? " · Maintenance" : "") + " · " + data.persistent_root;
  document.getElementById("sa-ship-operations").innerHTML = data.operations.filter(op => op.kind !== "accounts").map(op => {
    const buttons = [];
    if (op.state === 'rolling_back') buttons.push(['rollback', 'Resume rollback']);
    if (op.kind === "registration" && op.state === "incomplete") buttons.push(["registration-retry", "Load registration for retry"]);
    if (op.kind === "migration" && ["incomplete", "running"].includes(op.state)) buttons.push(["rehearsal-retry", "Retry rehearsal"]);
    if (op.kind === "migration" && ["rehearsed", "recovery_required"].includes(op.state)) buttons.push(["activate", "Activate / retry migration"]);
    if (op.kind === "reset" && ["preview", "recovery_required"].includes(op.state)) buttons.push(["reset-execute", "Confirm / retry reset"]);
    if (op.kind === "reset" && op.state === "preview") buttons.push(["cancel", "Cancel preview"]);
    if (["reset", "migration"].includes(op.kind) && ["recovery_required", "awaiting_restart", "complete"].includes(op.state)) buttons.push(["rollback", "Recover previous binding"]);
    const confirmation = op.confirmation || (op.kind === "migration" ? "ACTIVATE " + op.ship_id : "");
    return '<article class="sa-ship-box"><h3>' + escapeHtml(op.kind) + " | " + escapeHtml(op.state) + '</h3><p>' + escapeHtml(op.operation_id) + " | " + escapeHtml(op.step) + '</p><p>' + escapeHtml(op.error || "") + '</p>' +
      (confirmation ? '<p>Required confirmation: <code>' + escapeHtml(confirmation) + '</code></p>' : "") +
      (op.targets ? '<p>Quarantine target: ' + escapeHtml(op.targets.join(", ")) + " | " + op.file_count + " files | " + op.bytes + ' bytes</p><p>Preserved: ' + escapeHtml(op.preserved.join(", ")) + '</p><details><summary>Exact reset file list</summary><pre>' + escapeHtml((op.files || []).join("\n")) + "</pre></details>" : "") +
      (op.report ? '<pre>' + escapeHtml(JSON.stringify(op.report, null, 2)) + "</pre>" : "") +
      (op.imports ? '<p>Imported packages included: ' + op.imports.packages + ' | Declared asset bytes: ' + op.imports.bytes + '</p>' : '') +
      '<div class="sa-ship-actions">' + buttons.map(([action,label]) => '<button type="button" class="wp-btn" data-ship-action="' + action + '" data-operation="' + op.operation_id + '">' + label + "</button>").join("") + "</div></article>";
  }).join("");
}
function roleLabel(role) {
  return { ship_superadmin: "Ship Super Admin", admin: "Administrator", user: "Technician" }[role] || role;
}
function saShipDecisions() {
  if (!saShipState.inventory) throw new Error("Preview a current inventory first.");
  const decisions = {};
  document.querySelectorAll("#sa-ship-inventory select").forEach(select => {
    if (!select.value) throw new Error("Classify every ambiguous file before continuing.");
    decisions[select.dataset.path] = select.value;
  });
  return decisions;
}
function inventoryTable(plan, prefix) {
  return '<div class="sa-ship-table"><table><thead><tr><th>File</th><th>Size / SHA-256</th><th>Classification</th></tr></thead><tbody>' + plan.files.map(row =>
    '<tr><td>' + escapeHtml(row.path) + '</td><td>' + row.size + '<br><code>' + row.sha256 + '</code></td><td>' +
    (row.classification ? escapeHtml(row.classification) : '<select aria-label="Classify ' + escapeHtml(row.path) + '" data-path="' + escapeHtml(row.path) + '"' + (prefix ? ' data-prefix="' + prefix + '"' : "") + '><option value="">Review required</option>' + ["published","revision","ship","company","runtime","quarantine"].map(value => '<option value="' + value + '">' + value + '</option>').join("") + '</select>') + "</td></tr>").join("") + "</tbody></table></div>";
}
async function saShipAction(action, operation) {
  if (action === "reset-preview" || action === "reset-execute") return openShipResetDialog(action === "reset-execute" ? operation || null : null);
  if (action === "activate" || action === "rollback") return openShipAuthDialog(action, operation);
  if (action === "prepare-open") return openShipPrepare("migration");
  if (action === "approve-open") return openShipPrepare("references");
  if (action === "manage-users") return saShowTab("users");
  if (action === "tools-open") { const tools = document.getElementById("sa-ship-advanced"); tools.open = true; tools.scrollIntoView({ block: "start" }); return; }
  if (action === "summary") {
    const summary = document.getElementById("sa-ship-summary");
    const button = document.querySelector('[data-ship-action="summary"]');
    summary.hidden = !summary.hidden;
    button.setAttribute("aria-expanded", String(!summary.hidden));
    if (!summary.hidden) renderShipSummary(saShipState.status?.deployment?.summary);
    return;
  }
  const registration = document.getElementById("sa-ship-registration-select").value;
  const passwordField = document.getElementById("sa-ship-password");
  const fresh = { password: passwordField.value };
  try {
    if (action === "refresh") return await loadSuperadminShips();
    if (action === "maintenance" || action === "resume") await saShipRequest(action, {});
    else if (action === "inventory") {
      const plan = await saShipRequest(registration ? "migration/preview/" + registration : "references/inventory");
      saShipState.inventory = plan;
      saShipState.rehearsalKey = crypto.randomUUID();
      document.getElementById("sa-ship-inventory").innerHTML = inventoryDryRun(plan) +
        '<p>' + plan.files.length + ' operational files | Inventory ' + escapeHtml(plan.inventory_id) + '</p>' + inventoryTable(plan, "");
      return;
    } else if (action === "rehearse" || action === "references") {
      const body = { inventory_id: saShipState.inventory?.inventory_id, decisions: saShipDecisions() };
      if (action === "rehearse") Object.assign(body, { registration_id: registration, request_key: saShipState.rehearsalKey });
      await saShipRequest(action === "rehearse" ? "migration/rehearse" : "references/approve", body);
    } else if (action === "cancel") await saShipRequest("operations/" + operation + "/cancel", {});
    else if (action === "rehearsal-retry") await saShipRequest("migration/" + operation + "/rehearse", {});
    else if (action === "registration-retry") {
      const request = saShipState.status.operations.find(op => op.operation_id === operation).request;
      const form = document.getElementById("sa-ship-registration");
      form.elements.display_name.value = request.display_name;
      form.elements.prepare.checked = request.prepare;
      form.elements.admin_username.value = request.first_admin || "";
      document.querySelectorAll('#sa-ship-accounts input').forEach(box => { box.checked = request.usernames.includes(box.value); });
      saShipState.registrationKey = request.request_key;
      saShipMessage("Original registration loaded. Submit to retry the same ship identity.");
      return;
    }
    await loadSuperadminShips();
    saShipMessage("Operation recorded. Review the status above.");
  } finally {
    passwordField.value = "";
  }
}
document.getElementById("sa-ship-registration")?.addEventListener("submit", async event => {
  event.preventDefault();
  if (saShipState.busy) return;
  saShipState.busy = true;
  const form = event.currentTarget;
  try {
    saShipState.registrationKey ||= crypto.randomUUID();
    const body = { display_name: form.elements.display_name.value, request_key: saShipState.registrationKey,
      prepare: form.elements.prepare.checked,
      usernames: [...document.querySelectorAll('#sa-ship-accounts input:checked')].map(box => box.value) };
    if (form.elements.admin_username.value) body.first_admin = { username: form.elements.admin_username.value, password: form.elements.admin_password.value };
    await sendShipRegistration(body);
  } catch (error) { saShipMessage(error.message); }
  finally { form.elements.admin_password.value = ""; saShipState.busy = false; }
});
document.querySelector('[data-tab-panel="ships"]')?.addEventListener("click", async event => {
  const button = event.target.closest("[data-ship-action]");
  if (!button || saShipState.busy) return;
  saShipState.busy = true;
  button.disabled = true;
  try { await saShipAction(button.dataset.shipAction, button.dataset.operation); }
  catch (error) { saShipMessage(error.message); }
  finally { saShipState.busy = false; button.disabled = button.hasAttribute("data-unavailable"); }
});

function resetShipStorageUi() {
  saShipState.inventory=null;saShipState.status=null;saShipState.registrationKey=null;
  saShipState.resetOperation=null;saShipState.authOperation=null;
  saShipState.prepare={ mode: "migration", inventory: null, rehearsalKey: null, requestKey: null };
  document.querySelector('[data-tab-panel="ships"]').querySelectorAll('input[type=password]').forEach(input=>{input.value='';});
  for(const id of ['sa-ship-prepare-dialog','sa-ship-reset-dialog','sa-ship-auth-dialog']) {
    const dialog=document.getElementById(id);dialog.querySelectorAll('input[type=password]').forEach(input=>{input.value='';});
    if(dialog.open)dialog.close();
  }
  document.getElementById('sa-ship-advanced').open=false;
  document.getElementById('sa-ship-summary').hidden=true;
  document.getElementById('sa-ship-accounts').removeAttribute('data-loaded');
  if(typeof resetVisualGuideApp==='function')resetVisualGuideApp();
  for(const id of ['imports-candidates','imports-receipts','imports-package-history','imports-staging-location'])document.getElementById(id).textContent='';
}

// ---- Registration (fresh deployment) and Continue Registration ------------------------------
async function sendShipRegistration(body) {
  try {
    const operation=await saShipRequest('registrations',body);
    if(['awaiting_restart','complete'].includes(operation.state))saShipState.registrationKey=null;
    resetImportedPresentation();
    await loadSuperadminShips();
    saShipMessage(operation.state==='incomplete'
      ? (operation.step==='awaiting_reference_approval' ? 'Registration saved. Approve the Platform reference content to continue.' : 'Registration saved but not finished. Continue the registration below.')
      : 'Ship registered. Restart NAVIKA, then select Refresh to verify readiness.');
    return operation;
  } catch(error){await loadSuperadminShips();throw error;}
}
document.getElementById('sa-ship-simple-registration').addEventListener('submit',async event=>{
  event.preventDefault();if(saShipState.busy)return;saShipState.busy=true;
  const form=event.currentTarget;const button=form.querySelector('[type=submit]');button.disabled=true;
  try {
    saShipState.registrationKey ||= crypto.randomUUID();
    await sendShipRegistration({display_name:form.elements.display_name.value.trim(),request_key:saShipState.registrationKey,prepare:false,usernames:[],
      first_admin:{username:form.elements.username.value.trim(),password:form.elements.password.value}});
  }catch(error){saShipMessage(error.message);}
  finally{form.elements.password.value='';button.disabled=false;saShipState.busy=false;}
});
document.getElementById('sa-ship-next').addEventListener('submit',async event=>{
  if(event.target.id!=='sa-ship-continue-form')return;
  event.preventDefault();if(saShipState.busy)return;saShipState.busy=true;
  const form=event.target;const button=form.querySelector('[type=submit]');button.disabled=true;
  try {
    const request=saShipState.status?.deployment?.request||{};
    await sendShipRegistration({display_name:request.display_name,request_key:request.request_key,prepare:false,usernames:[],
      first_admin:{username:request.first_admin,password:form.elements.password.value}});
  }catch(error){saShipMessage(error.message);}
  finally{form.elements.password.value='';button.disabled=false;saShipState.busy=false;}
});

// ---- Prepare Existing Installation / Approve Platform Content --------------------------------
// A guided front for the existing maintenance -> inventory -> classification -> backup ->
// rehearsal -> activation -> restart verification path. Nothing here bypasses a safeguard.
const shipPrepareDialog=document.getElementById('sa-ship-prepare-dialog');
const PREPARE_STEPS={migration:['Name the ship and approve accounts','Inventory and classify','Back up and rehearse','Activate','Restart'],
  references:['Inventory and classify','Approve Platform content','Continue registration']};
const inventoryBytes=value=>{const n=Number(value)||0;if(n<1024)return n+' B';if(n<1024**2)return (n/1024).toFixed(1)+' KB';if(n<1024**3)return (n/1024**2).toFixed(2)+' MB';return (n/1024**3).toFixed(2)+' GB';};
function inventoryDryRun(plan){
  const dry=plan?.dry_run;if(!dry)return '';
  const actions=dry.actions||{},shared=dry.shared_defaults||{};
  const categories=Object.entries(dry.categories||{});
  const labels={users:'Accounts',documents:'Operational document records',logbook:'Logbook',maintenance:'Maintenance state',stock:'Stock history',conversations:'Chats',video_index:'User video metadata',devices:'Paired devices',visual_transport:'Visual sessions',visual_guides:'Visual guidance sessions',validation:'Validation sessions',overrides:'Ship customizations',document_files:'User document files',logbook_media:'Logbook media',videos:'User-added videos',screenshots:'User screenshots',recordings:'User recordings',evidence:'Validation evidence',reports:'Operational reports',imports:'Imported packages',import_inbox:'Import staging',import_work:'Import work files',dataset:'User-added reference images',operational_uploads:'Operational files'};
  const categoryRows=categories.length?categories.map(([key,value])=>'<dt>'+escapeHtml(labels[key]||key)+'</dt><dd>'+value.files+' files · '+inventoryBytes(value.bytes)+'</dd>').join(''):'<dt>Operational files</dt><dd>0 files · 0 B</dd>';
  const sharedRows=[['Tools',shared.tools],['Spares',shared.spares],['Images',shared.images],['Documents',shared.documents],['Videos',shared.videos],['Processed Dataset',shared.processed_dataset_files]].map(([label,count])=>'<dt>'+label+'</dt><dd>'+Number(count||0).toLocaleString()+' shared defaults</dd>').join('');
  const fileRows=(plan.files||[]).map(row=>'<li><code>'+escapeHtml(row.path)+'</code> · '+inventoryBytes(row.size)+' · '+escapeHtml(row.classification||'review required')+'</li>').join('');
  return '<section class="sa-ship-box sa-inventory-dry-run" aria-label="Inventory dry-run summary"><h3>Dry-run summary</h3><p>'+escapeHtml(dry.note||'Review the exact scope before approval.')+'</p><h4>Operational files</h4><dl class="sa-ship-counts">'+categoryRows+'</dl><h4>Shared defaults kept in place</h4><dl class="sa-ship-counts">'+sharedRows+'</dl><h4>Planned actions</h4><ul><li>Move: none. Original files remain in place.</li><li>Stage and SHA-256 verify: '+(actions.staged_and_hash_verified?.files||0)+' operational files ('+inventoryBytes(actions.staged_and_hash_verified?.bytes)+').</li><li>Verified backup before activation: '+(actions.verified_backup_before_activation?.files||0)+' operational files ('+inventoryBytes(actions.verified_backup_before_activation?.bytes)+').</li><li>Copy to the ship after approval: '+(actions.copied_to_ship_after_approval?.files||0)+' operational files ('+inventoryBytes(actions.copied_to_ship_after_approval?.bytes)+').</li><li>Shared default copies: '+(actions.shared_default_files_copied||0)+'.</li></ul><h4>Kept untouched</h4><ul>'+((dry.kept_untouched||[]).map(item=>'<li>'+escapeHtml(item)+'</li>').join(''))+'</ul>'+(fileRows?'<details><summary>Eligible operational file list ('+plan.files.length+')</summary><ul>'+fileRows+'</ul></details>':'<p>No operational files are eligible for migration.</p>')+'</section>';
}
function prepareStep(){
  const deployment=saShipState.status?.deployment||{};
  if(saShipState.prepare.mode==='references')return saShipState.prepare.inventory?1:0;
  if(deployment.state==='needs_preparation')return 0;
  if(deployment.state==='preparing'&&deployment.action==='activate')return 3;
  if(deployment.state==='restart_required')return 4;
  return saShipState.prepare.inventory?2:1;
}
function openShipPrepare(mode){
  if(currentUser?.role!=='superadmin')return;
  saShipState.prepare.mode=mode;
  document.getElementById('sa-ship-prepare-title').textContent=mode==='references'?'Approve Platform Content':'Prepare Existing Installation';
  document.getElementById('sa-ship-prepare-error').textContent='';
  renderShipPrepare();
  if(!shipPrepareDialog.open)shipPrepareDialog.showModal();
}
function renderShipPrepare(){
  const mode=saShipState.prepare.mode,steps=PREPARE_STEPS[mode],current=prepareStep(),deployment=saShipState.status?.deployment||{};
  document.getElementById('sa-ship-prepare-steps').innerHTML=steps.map((label,index)=>'<li class="'+(index<current?'is-done':index===current?'is-current':'')+'"'+(index===current?' aria-current="step"':'')+'>'+escapeHtml(label)+'</li>').join('');
  const body=document.getElementById('sa-ship-prepare-body');const submit=document.getElementById('sa-ship-prepare-submit');
  submit.hidden=false;
  const plan=saShipState.prepare.inventory;
  const review=()=>{
    const open=plan.files.filter(row=>!row.classification);
    return inventoryDryRun(plan)+'<p>'+plan.files.length+' operational files found. '+(open.length?open.length+' need a decision. Choose a destination for each eligible file.':'No operational file needs an additional classification decision.')+'</p>'+
      (open.length?'<div class="sa-ship-actions"><button type="button" class="wp-btn" data-prepare-bulk="revision">Use Platform revision for all undecided</button></div><div class="sa-ship-table"><table><thead><tr><th>File</th><th>Decision</th></tr></thead><tbody>'+
      open.map(row=>'<tr><td>'+escapeHtml(row.path)+'</td><td><select data-prepare-path="'+escapeHtml(row.path)+'" aria-label="Decision for '+escapeHtml(row.path)+'"><option value="">Choose…</option><option value="revision">Platform revision</option><option value="published">Published default</option><option value="ship">Ship data</option><option value="company">Platform data</option><option value="runtime">Runtime state</option><option value="quarantine">Quarantine</option></select></td></tr>').join('')+'</tbody></table></div>':'');
  };
  if(mode==='references'){
    if(!plan){body.innerHTML='<p>NAVIKA will pause operational work, list the Platform reference files and ask you to confirm how each one is kept. This happens once per installation.</p>';submit.textContent='Take inventory';}
    else{body.innerHTML=review();submit.textContent='Approve Platform content';}
    return;
  }
  if(current===0){
    const accounts=saShipState.status?.accounts||[];
    body.innerHTML='<label>Ship name<input id="sa-prepare-name" maxlength="120" required autocomplete="off"></label><fieldset><legend>Existing accounts that keep access on this ship</legend>'+
      (accounts.length?accounts.map(account=>'<label><input type="checkbox" data-prepare-account value="'+escapeHtml(account.username)+'" checked> '+escapeHtml(account.full_name||account.username)+' ('+escapeHtml(roleLabel(account.role))+')</label>').join(''):'<p>No existing accounts.</p>')+
      '</fieldset><p class="sa-hint">Passwords and roles are kept. After activation you can appoint a Ship Super Admin in Manage Ship Users.</p>';
    submit.textContent='Start preparation';
  }else if(current===1||current===2){
    if(deployment.action==='retry_rehearsal'&&!plan){body.innerHTML='<p>'+escapeHtml(deployment.reason||'The rehearsal did not finish.')+'</p>';submit.textContent='Retry rehearsal';return;}
    if(!plan){body.innerHTML='<p>NAVIKA will pause operational work and list every existing file so nothing is moved without a decision.</p>';submit.textContent='Take inventory';}
    else{body.innerHTML=review();submit.textContent='Verify backup and rehearse';}
  }else if(current===3){
    const op=(saShipState.status?.operations||[]).find(item=>item.operation_id===deployment.operation_id)||{};
    const counts=op.report?.counts||{};
    const label={users:'Accounts',documents:'Documents',logbook:'Logbook',maintenance:'Maintenance',stock:'Stock',conversations:'Conversations',video_index:'Video library'};
    body.innerHTML='<p>The rehearsal copied and verified '+escapeHtml(String(op.report?.file_count??''))+' files. Nothing has changed in active use yet.</p><dl class="sa-ship-counts">'+
      Object.entries(counts).map(([key,value])=>'<dt>'+escapeHtml(label[key]||key)+'</dt><dd>'+escapeHtml(Object.values(value).join(' / '))+'</dd>').join('')+'</dl>'+
      '<label>Platform Admin password<input id="sa-prepare-password" type="password" autocomplete="current-password" required></label>'+
      '<label>Type <code>'+escapeHtml('ACTIVATE '+(op.ship_id||''))+'</code> to confirm<input id="sa-prepare-confirmation" autocomplete="off" spellcheck="false" required></label>';
    submit.textContent='Activate';
  }else{
    body.innerHTML='<p>Activation is recorded. Restart NAVIKA, then select Refresh on the Ship and Storage page to finish verification.</p>';submit.hidden=true;
  }
}
shipPrepareDialog.addEventListener('click',event=>{
  const bulk=event.target.closest('[data-prepare-bulk]');
  if(bulk)shipPrepareDialog.querySelectorAll('[data-prepare-path]').forEach(select=>{if(!select.value)select.value=bulk.dataset.prepareBulk;});
  if(event.target.closest('[data-prepare-close]')&&!shipPrepareDialog.dataset.busy){shipPrepareDialog.close();}
});
shipPrepareDialog.addEventListener('cancel',event=>{if(shipPrepareDialog.dataset.busy)event.preventDefault();});
shipPrepareDialog.addEventListener('close',()=>{shipPrepareDialog.querySelectorAll('input[type=password]').forEach(input=>{input.value='';});});
function prepareDecisions(){
  const decisions={};
  shipPrepareDialog.querySelectorAll('[data-prepare-path]').forEach(select=>{
    if(!select.value)throw new Error('Choose a decision for every listed file, or use Platform revision for all undecided.');
    decisions[select.dataset.preparePath]=select.value;
  });
  return decisions;
}
document.getElementById('sa-ship-prepare-form').addEventListener('submit',async event=>{
  event.preventDefault();if(shipPrepareDialog.dataset.busy)return;shipPrepareDialog.dataset.busy='true';
  const error=document.getElementById('sa-ship-prepare-error');error.textContent='';
  const submit=document.getElementById('sa-ship-prepare-submit');submit.disabled=true;
  const state=saShipState.prepare,deployment=saShipState.status?.deployment||{};
  try{
    if(state.mode==='references'){
      if(!state.inventory){await saShipRequest('maintenance',{});state.inventory=await saShipRequest('references/inventory');}
      else{
        await saShipRequest('references/approve',{inventory_id:state.inventory.inventory_id,decisions:prepareDecisions()});
        state.inventory=null;shipPrepareDialog.close();await loadSuperadminShips();
        saShipMessage('Platform content approved. Re-enter the Ship Super Admin password to continue the registration.');return;
      }
    }else{
      const current=prepareStep();
      if(current===0){
        const name=document.getElementById('sa-prepare-name').value.trim();
        if(!name)throw new Error('Enter a ship name.');
        state.requestKey ||= crypto.randomUUID();
        await saShipRequest('registrations',{display_name:name,request_key:state.requestKey,prepare:true,
          usernames:[...shipPrepareDialog.querySelectorAll('[data-prepare-account]:checked')].map(box=>box.value)});
      }else if((current===1||current===2)&&deployment.action==='retry_rehearsal'&&!state.inventory){
        await saShipRequest('migration/'+deployment.operation_id+'/rehearse',{});
      }else if(current===1||current===2){
        const registration=(saShipState.status?.operations||[]).find(op=>op.kind==='registration'&&op.request.prepare&&op.state==='incomplete');
        if(!registration)throw new Error('Start the preparation first.');
        if(!state.inventory){await saShipRequest('maintenance',{});state.inventory=await saShipRequest('migration/preview/'+registration.operation_id);state.rehearsalKey=crypto.randomUUID();}
        else{
          await saShipRequest('migration/rehearse',{registration_id:registration.operation_id,inventory_id:state.inventory.inventory_id,decisions:prepareDecisions(),request_key:state.rehearsalKey});
          state.inventory=null;
        }
      }else if(current===3){
        const password=document.getElementById('sa-prepare-password');
        try{await saShipRequest('migration/'+deployment.operation_id+'/activate',{password:password.value,confirmation:document.getElementById('sa-prepare-confirmation').value});}
        finally{password.value='';}
        resetImportedPresentation();
      }
    }
    await loadSuperadminShips();
  }catch(caught){error.textContent=caught.message;await loadSuperadminShips().catch(()=>{});}
  finally{delete shipPrepareDialog.dataset.busy;submit.disabled=false;if(shipPrepareDialog.open)renderShipPrepare();}
});

// ---- Reset / Clear NAVIKA (existing preview -> fresh auth -> exact confirmation) ------------
// One dialog for a registered ship ("Reset NAVIKA for New Ship") and for an unregistered
// legacy installation ("Clear NAVIKA and Start Fresh"); the server decides the scope.
const shipResetDialog=document.getElementById('sa-ship-reset-dialog');
const shipResetForm=document.getElementById('sa-ship-reset-form');
const RESET_SCOPE={
  ship:{removed:['Ship registration and identity','Ship Super Admin, Admin and User accounts','Ship customizations','Local documents, pictures and videos','Logbook, stock and consumption, maintenance state','Ship conversations, captures and runtime state','Imported ship packages'],
    preserved:['Platform Admin','Platform defaults and revisions','Platform configuration and reference data','Platform conversations','Audit log, backups and recovery history','Application and AI model assets']},
  legacy:{removed:['Existing operational accounts','Ship customizations','Local documents and procedure videos','Logbook, spares stock, maintenance state','Operational conversations, captures, paired devices and runtime state','A started preparation, if any'],
    preserved:['Platform Admin','Platform reference content and pictures','Platform configuration and branding','Platform conversations','Audit log, backups and recovery history','Application, AI model and audio cache assets']},
};
function showShipResetPreview(op) {
  saShipState.resetOperation=op;
  document.getElementById('sa-ship-reset-preview').innerHTML='<div class="sa-ship-box"><p><b>'+op.file_count+' files · '+op.bytes+' bytes</b></p><p>Imported packages: '+(op.imports?.packages||0)+'</p><p>Required confirmation: <code>'+escapeHtml(op.confirmation)+'</code></p><details><summary>Exact reset file list</summary><pre>'+escapeHtml((op.files||[]).join('\n'))+'</pre></details></div>';
  document.getElementById('sa-ship-reset-confirmation-wrap').hidden=false;
  document.getElementById('sa-ship-reset-confirmation').required=true;
  document.getElementById('sa-ship-reset-submit').textContent='Reset NAVIKA';
}
function openShipResetDialog(operation=null) {
  if(currentUser?.role!=='superadmin')return;
  const status=saShipState.status,deployment=status?.deployment||{};
  shipResetForm.reset();saShipState.resetOperation=null;
  document.getElementById('sa-ship-reset-preview').replaceChildren();
  document.getElementById('sa-ship-reset-confirmation-wrap').hidden=true;
  document.getElementById('sa-ship-reset-confirmation').required=false;
  document.getElementById('sa-ship-reset-error').textContent='';
  document.getElementById('sa-ship-reset-submit').textContent='Preview reset';
  const active=status?.installation.active_ship_id||null;
  const op=operation?status.operations.find(item=>item.operation_id===operation):status?.operations.find(item=>item.kind==='reset'&&(item.ship_id||null)===active&&['preview','recovery_required'].includes(item.state));
  const ship=status?.ships.find(item=>item.ship_id===(op?.ship_id||active));
  const legacy=!ship&&(deployment.clear===true||op?.confirmation==='RESET NAVIKA');
  if(!ship&&!legacy){saShipMessage('Nothing to reset. Refresh this page.');return;}
  const where=ship?'Registered':status.installation.mode==='legacy'?'Legacy · unregistered':'Unregistered';
  document.getElementById('sa-ship-reset-facts').innerHTML=(ship?'<dt>Ship</dt><dd>'+escapeHtml(ship.display_name)+'</dd>':'')+'<dt>Current state</dt><dd>'+escapeHtml(where)+'</dd>';
  const scope=RESET_SCOPE[ship?'ship':'legacy'];
  const list=items=>items.map(item=>'<li>'+escapeHtml(item)+'</li>').join('');
  document.getElementById('sa-ship-reset-removed').innerHTML=list(scope.removed);
  document.getElementById('sa-ship-reset-preserved').innerHTML=list(scope.preserved);
  if(op)showShipResetPreview(op);
  shipResetDialog.showModal();
}
async function cancelShipReset() {
  if(shipResetDialog.dataset.busy)return;
  shipResetDialog.dataset.busy='true';
  const op=saShipState.resetOperation;
  try {
    if(op?.state==='preview')await saShipRequest('operations/'+op.operation_id+'/cancel',{});
    shipResetDialog.close();saShipState.resetOperation=null;
  }catch(error){document.getElementById('sa-ship-reset-error').textContent='Cancellation is not confirmed. '+error.message;return;}
  // The dialog is free again before the page refresh, so reopening it at once works.
  finally{delete shipResetDialog.dataset.busy;}
  await loadSuperadminShips();
  saShipMessage(op&&op.state!=='preview'?'The reset still needs to be completed or rolled back.':'Reset cancelled. No deployment data was removed.');
}
document.getElementById('sa-ship-reset-cancel').addEventListener('click',cancelShipReset);
shipResetDialog.addEventListener('cancel',event=>{event.preventDefault();void cancelShipReset();});
shipResetDialog.addEventListener('close',()=>{document.getElementById('sa-ship-reset-password').value='';document.getElementById('sa-ship-reset-confirmation').value='';});
shipResetForm.addEventListener('submit',async event=>{
  event.preventDefault();if(shipResetDialog.dataset.busy)return;
  shipResetDialog.dataset.busy='true';const button=document.getElementById('sa-ship-reset-submit');button.disabled=true;
  const password=document.getElementById('sa-ship-reset-password');
  document.getElementById('sa-ship-reset-error').textContent='';
  try {
    if(!saShipState.resetOperation){showShipResetPreview(await saShipRequest('reset/preview',{password:password.value}));saShipMessage('Reset preview is open. Operational work is paused until confirmation or cancellation.');}
    else {
      await saShipRequest('reset/'+saShipState.resetOperation.operation_id+'/execute',{password:password.value,confirmation:document.getElementById('sa-ship-reset-confirmation').value});
      shipResetDialog.close();clearUserScopedClientState();updateHeaderForUser();await loadSuperadminShips();saShipMessage('Reset recorded. Restart NAVIKA, then select Refresh to verify completion before registering another ship.');
    }
  }catch(error){document.getElementById('sa-ship-reset-error').textContent=error.message;}
  finally{password.value='';delete shipResetDialog.dataset.busy;button.disabled=false;}
});

// ---- Fresh-authentication actions (activation retry, roll back) ----------------------------
const shipAuthDialog=document.getElementById('sa-ship-auth-dialog');
function openShipAuthDialog(action,operation) {
  const op=saShipState.status?.operations.find(item=>item.operation_id===operation);if(!op)return;
  saShipState.authOperation={action,operation};document.getElementById('sa-ship-auth-form').reset();
  const confirm=action==='activate';document.getElementById('sa-ship-confirmation-label').hidden=!confirm;
  document.getElementById('sa-ship-confirmation').required=confirm;
  document.getElementById('sa-ship-auth-context').textContent=confirm?'Activate the prepared data. Type ACTIVATE '+op.ship_id+' to confirm.':'Roll back to the state before this '+(op.kind==='reset'?'reset':'migration')+'. Verified backups are used; nothing else changes.';
  document.getElementById('sa-ship-auth-error').textContent='';shipAuthDialog.showModal();
}
shipAuthDialog.querySelector('[data-auth-cancel]').addEventListener('click',()=>{if(!shipAuthDialog.dataset.busy)shipAuthDialog.close();});
shipAuthDialog.addEventListener('cancel',event=>{if(shipAuthDialog.dataset.busy)event.preventDefault();});
shipAuthDialog.addEventListener('close',()=>{document.getElementById('sa-ship-password').value='';document.getElementById('sa-ship-confirmation').value='';});
document.getElementById('sa-ship-auth-form').addEventListener('submit',async event=>{
  event.preventDefault();if(shipAuthDialog.dataset.busy)return;shipAuthDialog.dataset.busy='true';
  const password=document.getElementById('sa-ship-password'),op=saShipState.authOperation;
  try {
    const path=op.action==='activate'?'migration/'+op.operation+'/activate':'operations/'+op.operation+'/rollback';
    await saShipRequest(path,{password:password.value,...(op.action==='activate'?{confirmation:document.getElementById('sa-ship-confirmation').value}:{})});
    shipAuthDialog.close();resetImportedPresentation();await loadSuperadminShips();
  }catch(error){document.getElementById('sa-ship-auth-error').textContent=error.message;}
  finally{password.value='';delete shipAuthDialog.dataset.busy;}
});
document.getElementById('imports-discover').addEventListener('click',loadImportStaging);
document.getElementById('sa-ship-imports').addEventListener('toggle',event=>{if(event.currentTarget.open)void loadImportStaging();});
