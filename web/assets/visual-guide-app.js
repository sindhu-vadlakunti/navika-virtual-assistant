/* Quest Visual Guidance app (Platform Admin, Ship and Storage page). Installs or upgrades the
   NAVIKA Visual Guidance Unity build from visual_guide_apk/ on the USB-connected Quest.
   GET /platform/visual-guide-app -> versions and next action; POST .../install starts a
   gateway job that this page follows through .../job until it is done or failed. */
const vgApp = { status: null, timer: null, loading: false, generation: 0, lastBytes: null, followed: null };
const VG_ACTIVE = ["connecting", "copying", "verifying", "removing", "installing"];
const VG_STEPS = [["connecting", "Connect"], ["copying", "Copy to headset"], ["verifying", "Verify copy"], ["installing", "Install"], ["done", "Done"]];
const VG_REPLACEABLE = ["signature_mismatch", "version_downgrade"];
const vgEl = id => document.getElementById(id);
const vgBytes = value => { const n = Number(value) || 0; return n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(2) + " GB" : (n / 1024 ** 2).toFixed(n >= 100 * 1024 ** 2 ? 0 : 1) + " MB"; };
const vgDate = value => { const date = new Date(value); return value && !Number.isNaN(date.getTime()) ? date.toLocaleString() : value || ""; };
const vgVersion = app => app ? (app.version_name || String(app.version_code)) + " (build " + app.version_code + ")" : "";
const vgRows = rows => rows.filter(([, value]) => value !== "" && value !== null && value !== undefined)
  .map(([label, value, title]) => '<dt>' + label + '</dt><dd' + (title ? ' title="' + escapeHtml(title) + '"' : "") + '>' + escapeHtml(String(value)) + '</dd>').join("");

async function loadVisualGuideApp({ check = true } = {}) {
  if (currentUser?.role !== "superadmin" || vgApp.loading) return;
  vgApp.loading = true;
  const generation = vgApp.generation;
  const button = vgEl("vg-app-check");
  button.disabled = true;
  if (check && !VG_ACTIVE.includes(vgApp.status?.job?.state)) vgEl("vg-app-summary").textContent = "Checking the headset…";
  try {
    const data = await saShipRequest("visual-guide-app" + (check ? "?check=true" : ""));
    if (generation !== vgApp.generation || currentUser?.role !== "superadmin") return;
    vgApp.status = data;
    renderVisualGuideApp(data);
    if (VG_ACTIVE.includes(data.job?.state)) followVisualGuideJob();
  } catch (error) { vgEl("vg-app-summary").textContent = error.message; }
  finally { vgApp.loading = false; button.disabled = false; }
}

function renderVisualGuideApp(data) {
  const app = data.bundle || {}, installed = data.installed, headset = data.headset || {}, next = data.next || {};
  vgEl("vg-app-pc-version").textContent = app.version_code ? vgVersion(app) : "No app file";
  vgEl("vg-app-pc").innerHTML = vgRows([["File", app.file_name], ["Size", app.size ? vgBytes(app.size) : ""],
    ["Added", vgDate(app.modified)], ["Build ID", app.sha256 ? app.sha256.slice(0, 12) : "", app.sha256],
    ["Other files", (app.other_files || []).join(", ")]]);
  const hsVersion = vgEl("vg-app-hs-version");
  if (!headset.connected) hsVersion.textContent = "Headset not connected";
  else if (!installed) hsVersion.textContent = "Not checked";
  else hsVersion.textContent = installed.installed ? vgVersion(installed) : "Not installed";
  vgEl("vg-app-hs").innerHTML = vgRows([["Headset", headset.connected ? headset.device_name || "Quest" : headset.message],
    ["Updated", installed?.installed ? vgDate(installed.last_update) : ""],
    ["Build ID", installed?.sha256 ? installed.sha256.slice(0, 12) : "", installed?.sha256]]);
  vgEl("vg-app").dataset.action = next.action || "";
  const job = data.job || {};
  const active = VG_ACTIVE.includes(job.state);
  vgEl("vg-app-summary").textContent = active ? "" : next.summary || "";
  const install = vgEl("vg-app-install");
  install.hidden = active || !["install", "upgrade", "reinstall", "up_to_date"].includes(next.action);
  install.textContent = next.label || "Install";
  install.disabled = next.action === "up_to_date";
  install.toggleAttribute("data-unavailable", next.action === "up_to_date");
  // An older file, or a copy signed with another key, can only replace the app by removing it first.
  vgEl("vg-app-replace").hidden = active || !(next.action === "downgrade" || (job.state === "failed" && VG_REPLACEABLE.includes(job.code)));
  renderVisualGuideJob(job);
  const history = data.history || [];
  vgEl("vg-app-history").hidden = !history.length;
  vgEl("vg-app-history").querySelector("ul").innerHTML = history.map(item => '<li><b>' + escapeHtml(vgDate(item.ts)) + '</b> · ' +
    escapeHtml(item.result === "installed" ? (item.from_version ? "Upgraded " + item.from_version + " → " + item.to_version : "Installed " + item.to_version) : "Failed to install " + item.to_version) +
    ' (build ' + escapeHtml(String(item.to_version_code)) + ') on ' + escapeHtml(item.device_name || "Quest") + ' by ' + escapeHtml(item.actor || "") +
    (item.result === "installed" ? "" : ' · <span class="vg-app-error">' + escapeHtml(item.message || item.code || "") + '</span>') + '</li>').join("");
}

function renderVisualGuideJob(job) {
  const panel = vgEl("vg-app-progress");
  const shown = VG_ACTIVE.includes(job.state) || ((job.state === "done" || job.state === "failed") && vgApp.followed === job.id);
  panel.hidden = !shown;
  if (!shown) return;
  const state = job.state === "removing" ? "installing" : job.state;
  const current = job.state === "failed" ? -1 : VG_STEPS.findIndex(([key]) => key === state);
  vgEl("vg-app-steps").innerHTML = VG_STEPS.map(([, label], index) => '<li class="' + (index < current || job.state === "done" ? "is-done" : index === current ? "is-current" : "") + '"' + (index === current ? ' aria-current="step"' : "") + '>' + label + '</li>').join("");
  const total = job.bytes_total || 0, sent = job.bytes_sent || 0;
  // Copying is the long part, so it fills most of the bar; verify and install share the rest.
  const percent = { connecting: 2, copying: 2 + (total ? sent / total : 0) * 78, verifying: 84, removing: 88, installing: 90, done: 100 }[job.state] ?? 0;
  const bar = vgEl("vg-app-bar");
  bar.dataset.state = job.state;
  bar.setAttribute("aria-valuenow", String(Math.round(percent)));
  bar.firstElementChild.style.width = (job.state === "failed" ? 100 : percent) + "%";
  let text = job.message || "";
  if (job.state === "copying" && total) {
    const now = Date.now(), last = vgApp.lastBytes;
    if (last && last.id === job.id && now > last.at && sent > last.sent) last.rate = 0.6 * (last.rate || (sent - last.sent) / ((now - last.at) / 1000)) + 0.4 * ((sent - last.sent) / ((now - last.at) / 1000));
    vgApp.lastBytes = { id: job.id, at: now, sent, rate: last?.id === job.id ? last.rate : 0 };
    const rate = vgApp.lastBytes.rate;
    text = "Copying " + vgBytes(sent) + " of " + vgBytes(total) + " (" + Math.floor(sent / total * 100) + "%)" +
      (rate > 0 ? " · " + vgBytes(rate) + "/s · about " + Math.max(1, Math.round((total - sent) / rate)) + " s left" : "");
  } else if (job.state === "done") {
    text = "Installed " + vgVersion(job.installed) + " on " + (job.device_name || "the headset") + ".";
  }
  vgEl("vg-app-progress-text").textContent = text;
  vgEl("vg-app-progress-text").classList.toggle("vg-app-error", job.state === "failed");
}

function followVisualGuideJob() {
  clearTimeout(vgApp.timer);
  const generation = vgApp.generation;
  const tick = async () => {
    try {
      const job = await saShipRequest("visual-guide-app/job");
      if (generation !== vgApp.generation) return;
      vgApp.followed = job.id;
      if (vgApp.status) vgApp.status.job = job;
      renderVisualGuideJob(job);
      if (VG_ACTIVE.includes(job.state)) { vgApp.timer = setTimeout(tick, 600); return; }
      await loadVisualGuideApp({ check: false });
      if (job.state === "failed") vgEl("vg-app-summary").textContent = job.message;
    } catch (error) {
      if (generation === vgApp.generation) { vgEl("vg-app-progress-text").textContent = error.message; vgApp.timer = setTimeout(tick, 2000); }
    }
  };
  vgApp.timer = setTimeout(tick, 300);
}

async function startVisualGuideInstall(replace) {
  const data = vgApp.status;
  if (!data?.bundle?.available) return;
  if (replace && !window.confirm("Replace the Visual Guidance app on the headset with " + vgVersion(data.bundle) + "?\n\nThe app is removed first, so its data on the headset (for example pairing) is cleared.")) return;
  vgEl("vg-app-install").disabled = vgEl("vg-app-replace").disabled = true;
  try {
    const job = await saShipRequest("visual-guide-app/install", { sha256: data.bundle.sha256, replace });
    vgApp.followed = job.id;
    vgApp.lastBytes = null;
    data.job = job;
    renderVisualGuideApp(data);
    followVisualGuideJob();
  } catch (error) {
    vgEl("vg-app-summary").textContent = error.message;
    if (error.code === "install_busy") followVisualGuideJob();
  } finally { vgEl("vg-app-install").disabled = vgEl("vg-app-install").hasAttribute("data-unavailable"); vgEl("vg-app-replace").disabled = false; }
}

function resetVisualGuideApp() {
  vgApp.generation++;
  clearTimeout(vgApp.timer);
  Object.assign(vgApp, { status: null, timer: null, loading: false, lastBytes: null, followed: null });
  for (const id of ["vg-app-pc", "vg-app-hs", "vg-app-summary", "vg-app-progress-text"]) vgEl(id).textContent = "";
  vgEl("vg-app-pc-version").textContent = vgEl("vg-app-hs-version").textContent = "…";
  vgEl("vg-app-progress").hidden = vgEl("vg-app-install").hidden = vgEl("vg-app-replace").hidden = true;
}

vgEl("vg-app-check").addEventListener("click", () => loadVisualGuideApp());
vgEl("vg-app-install").addEventListener("click", () => startVisualGuideInstall(false));
vgEl("vg-app-replace").addEventListener("click", () => startVisualGuideInstall(true));
