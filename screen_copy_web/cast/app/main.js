import { CastClient } from "./cast-client.js?v=navika-cast-1";

const $ = (id) => document.getElementById(id);
const ui = {
  stage: $("castStage"), empty: $("castEmpty"), emptyTitle: $("castEmptyTitle"), emptyText: $("castEmptyText"), steps: $("castSteps"),
  connecting: $("castConnecting"), connectingTitle: $("castConnectingTitle"), connectingText: $("castConnectingText"),
  badge: $("castBadge"), badgeText: $("castBadgeText"), fullscreen: $("castFullscreen"), exitFs: $("castExitFs"),
  hudRec: $("castHudRec"), hudRecTime: $("castHudRecTime"), flash: $("castFlash"),
  toggle: $("castToggle"), recToggle: $("castRecToggle"), recLabel: $("castRecLabel"), shot: $("castShot"), note: $("castNote"),
  fps: [$("castFps"), $("castFps2")], res: [$("castRes"), $("castRes2")], dropped: [$("castDropped"), $("castDropped2")], targetTip: $("castTargetTip"),
  headsetNote: $("castHeadsetNote"), headsetState: $("castHeadsetState"), usbNote: $("castUsbNote"), usbState: $("castUsbState"),
  shareNote: $("castShareNote"), shareState: $("castShareState"), recNote: $("castRecNote"), recState: $("castRecState"),
  cinematic: $("castCinematic"),
};

const client = new CastClient({ stage: ui.stage });
// Recording/screenshot need the signed-in user; the parent NAVIKA page holds the session.
let parentState = { signedIn: false, recording: null, message: "", busy: false };
let castError = "";
let starting = false;   // Start cast request in flight
let stopping = false;   // Stop cast request in flight
let announcedLive = false;
let modeNote = "";

const BUSY_STATES = new Set(["installing", "launching", "awaiting_consent", "connecting", "stopping"]);
const CONSENT_TEXT = "Put on the Quest and allow screen sharing. Choose “Entire view”. The headset then returns to NAVIKA automatically.";

function fmt(seconds) { const s = Math.max(0, Math.floor(seconds)); return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; }
function setState(el, text, tone) { el.className = `cast-state cast-state--${tone}`; el.innerHTML = "<i></i>"; el.append(text); }
function setText(els, text) { els.forEach((el) => { el.textContent = text; }); }
function toast(text) { if (window.parent !== window) window.parent.postMessage({ type: "navika-cast-toast", text }, window.location.origin); }

function headsetName(status, cast) {
  const device = cast.device;
  return status.device_name || (typeof device === "string" ? device : device?.model || device?.name) || "";
}

function render() {
  const status = client.status || {};
  const cast = client.cast;
  const state = client.castState;
  const live = client.live;
  const checked = Boolean(client.status);
  const busy = BUSY_STATES.has(state);
  const active = busy || state === "streaming" || state === "reconnecting";
  const failed = state === "error" || Boolean(castError);
  if (!active && state !== "error") announcedLive = false;

  // ---- Status badge: Stopped / Connecting / Live
  const badge = live ? ["Live", "live"] : (starting || (active && state !== "stopping")) ? ["Connecting", "wait"] : ["Stopped", "off"];
  if (ui.badgeText.textContent !== badge[0]) ui.badgeText.textContent = badge[0];
  ui.badge.className = `cast-badge cast-badge--${badge[1]}`;
  if (live && !announcedLive) { announcedLive = true; toast("Cast started"); }

  // ---- Stage: off / connecting / live
  const showConnecting = !live && (starting || stopping || (active && !failed));
  ui.connecting.hidden = !showConnecting;
  if (showConnecting) {
    ui.connectingTitle.textContent = stopping || state === "stopping" ? "Stopping the cast..." : "Connecting to the headset...";
    ui.connectingText.textContent = state === "awaiting_consent" ? CONSENT_TEXT : (cast.diagnostic_message || "");
  }
  ui.empty.hidden = live || showConnecting;
  ui.stage.classList.toggle("cast-stage--live", live);
  if (!ui.empty.hidden) {
    let title = "Quest cast is off", text = "Press Start cast below. The wearer approves screen sharing once in the headset.", steps = true, error = false;
    if (failed) { title = "Cast needs attention"; text = castError || cast.diagnostic_message || "The cast stopped. Press Start cast to try again."; steps = false; error = true; }
    else if (checked && !status.connected) { title = "Quest not connected"; text = status.diagnostic_message || "Connect the Quest with a USB data cable and allow USB debugging in the headset."; }
    ui.emptyTitle.textContent = title;
    ui.emptyText.textContent = text;
    ui.steps.hidden = !steps;
    ui.empty.classList.toggle("cast-empty--error", error);
  }

  // ---- Start / Stop cast: one button
  ui.toggle.removeAttribute("aria-busy");
  if (starting) {
    ui.toggle.className = "cast-btn cast-btn--primary";
    ui.toggle.textContent = "Starting...";
    ui.toggle.setAttribute("aria-busy", "true");
    ui.toggle.disabled = true;
  } else if (active) {
    ui.toggle.className = "cast-btn cast-btn--stop";
    ui.toggle.textContent = stopping || state === "stopping" ? "Stopping..." : "Stop cast";
    ui.toggle.disabled = stopping || state === "stopping";
  } else {
    ui.toggle.className = "cast-btn cast-btn--primary";
    ui.toggle.textContent = failed ? "Start cast again" : "Start cast";
    ui.toggle.disabled = status.gateway_running === false;
  }

  // ---- Recording + screenshot
  const recording = cast.recording?.active ? cast.recording : null;
  const elapsed = recording ? fmt((Date.now() - Date.parse(recording.started_at)) / 1000) : "00:00";
  const canCapture = live && parentState.signedIn && !parentState.busy;
  const reason = !live ? "Start the cast first" : !parentState.signedIn ? "Sign in to record or take screenshots" : "";
  ui.recToggle.disabled = recording ? parentState.busy : !canCapture;
  ui.recToggle.classList.toggle("cast-btn--recording", Boolean(recording));
  ui.recLabel.textContent = recording ? "Stop recording" : "Start recording";
  ui.recToggle.title = recording ? "" : reason;
  ui.shot.disabled = !canCapture;
  ui.shot.title = reason;
  ui.hudRec.hidden = !recording;
  ui.hudRecTime.textContent = `REC ${elapsed}`;
  setState(ui.recState, recording ? `Recording ${elapsed}` : "Not recording", recording ? "bad" : "off");
  ui.recNote.textContent = recording ? "Saving headset video" : "Headset's own video";

  // ---- Statistics: real values while the cast runs, "--" otherwise
  const running = state === "streaming" || state === "reconnecting";
  const actual = running ? cast.actual : null;
  setText(ui.fps, live && actual?.fps ? String(actual.fps) : "--");
  setText(ui.res, actual?.width ? `${actual.width}×${actual.height}` : "--");
  setText(ui.dropped, running && cast.dropped_frames != null ? String(cast.dropped_frames) : "--");
  ui.targetTip.textContent = cast.target?.width
    ? `Target quality is ${cast.target.width}×${cast.target.height}. Numbers appear while the cast is running.`
    : "Numbers appear while the cast is running.";

  // ---- Connection rows
  const name = headsetName(status, cast);
  if (!checked) {
    setState(ui.headsetState, "Checking", "off"); ui.headsetNote.textContent = "Checking";
    setState(ui.usbState, "Checking", "off");
  } else if (status.gateway_running === false) {
    setState(ui.headsetState, "Unavailable", "bad"); ui.headsetNote.textContent = "Quest gateway is not running";
    setState(ui.usbState, "Unavailable", "bad");
  } else if (status.connected) {
    setState(ui.headsetState, "Ready", "good"); ui.headsetNote.textContent = name || "Quest";
    setState(ui.usbState, "Connected", "good");
  } else if (status.state === "approve_rsa") {
    setState(ui.headsetState, "Approve USB", "wait"); ui.headsetNote.textContent = name || "Approve USB debugging in the headset";
    setState(ui.usbState, "Waiting", "wait");
  } else if (["usb_detected", "connecting"].includes(status.state)) {
    setState(ui.headsetState, "Checking", "wait"); ui.headsetNote.textContent = name || "Quest found, checking";
    setState(ui.usbState, "Checking", "wait");
  } else {
    setState(ui.headsetState, "Not found", "bad"); ui.headsetNote.textContent = "No Quest detected";
    setState(ui.usbState, "Not connected", "bad");
  }
  ui.usbNote.textContent = "No Wi-Fi or internet needed";

  if (live) { setState(ui.shareState, "Streaming", "good"); ui.shareNote.textContent = "Live view is running"; }
  else if (state === "awaiting_consent") { setState(ui.shareState, "Waiting", "wait"); ui.shareNote.textContent = "Waiting for the wearer to approve"; }
  else if (state === "reconnecting") { setState(ui.shareState, "Reconnecting", "wait"); ui.shareNote.textContent = cast.diagnostic_message || "Waiting for the headset"; }
  else if (state === "stopping") { setState(ui.shareState, "Stopping", "wait"); ui.shareNote.textContent = "Ending the session"; }
  else if (starting || active) { setState(ui.shareState, "Connecting", "wait"); ui.shareNote.textContent = cast.diagnostic_message || "Starting the headset app"; }
  else if (failed) { setState(ui.shareState, "Needs attention", "bad"); ui.shareNote.textContent = castError || cast.diagnostic_message || "The cast stopped"; }
  else { setState(ui.shareState, "Stopped", "off"); ui.shareNote.textContent = "Waiting to start"; }

  // ---- Messages under the controls (errors, screenshot link)
  renderNote();
  notifyParent();
}

function renderNote() {
  ui.note.replaceChildren();
  const message = modeNote || parentState.message || (!parentState.signedIn && client.live ? "Sign in to record or take screenshots." : "");
  if (!message) { ui.note.className = "cast-note"; return; }
  ui.note.append(message);
  const shot = parentState.screenshot;
  if (shot && !modeNote && message.startsWith("Screenshot saved")) {
    const link = document.createElement("a");
    link.href = shot.url; link.target = "_blank"; link.rel = "noopener"; link.textContent = "Open";
    ui.note.append(" ", link);
  }
  ui.note.className = `cast-note${parentState.messageError && !modeNote ? " cast-note--error" : ""}`;
}

// ---------------------------------------------------------------- parent page contract

const LIVE_STATES_UI = new Set(["installing", "launching", "awaiting_consent", "connecting", "reconnecting"]);
let lastPosted = "";
function notifyParent() {
  if (window.parent === window) return;
  const live = client.live;
  const status = client.status;
  const state = live ? "connected" : client.castState === "error" ? "error" : LIVE_STATES_UI.has(client.castState) ? "connecting" : "";
  const text = live ? "Quest cast live" : (client.cast.diagnostic_message || "Quest cast is off");
  // The page header shows the real headset and USB state.
  const quest = status ? { checked: true, connected: Boolean(status.connected), device_name: headsetName(status, client.cast), state: status.state || "", gateway_running: status.gateway_running !== false } : { checked: false };
  const payload = JSON.stringify({ state, text, cast: client.cast, quest });
  if (payload === lastPosted) return;
  lastPosted = payload;
  // Same message Visual Guide and the page already listen for.
  window.parent.postMessage({ type: "navika-quest-screen-cast-status", text, state }, window.location.origin);
  window.parent.postMessage({ type: "navika-cast-status", live, cast: client.cast, quest }, window.location.origin);
}
function askParent(action) {
  window.parent?.postMessage({ type: "navika-cast-action", action }, window.location.origin);
}

function flash() {
  ui.flash.classList.remove("cast-flash--go");
  void ui.flash.offsetWidth;
  ui.flash.classList.add("cast-flash--go");
}

window.addEventListener("message", (event) => {
  if (event.origin !== window.location.origin || event.data?.type !== "navika-cast-state") return;
  parentState = { ...parentState, ...event.data };
  modeNote = "";
  // The parent reports which action just succeeded; only then does the stage flash.
  if (event.data.done === "screenshot") flash();
  if (event.data.refresh) void client.refresh();
  render();
});

// ---------------------------------------------------------------- controls

ui.toggle.addEventListener("click", async () => {
  if (starting || stopping) return;
  const state = client.castState;
  modeNote = "";
  if (BUSY_STATES.has(state) || state === "streaming" || state === "reconnecting") {
    stopping = true;
    render();
    try { await client.stopCast(); castError = ""; toast("Cast stopped"); } catch (error) { castError = error.message; }
    stopping = false;
    askParent("cast-stopped");
  } else {
    castError = "";
    starting = true;
    render();
    try { await client.startCast(); } catch (error) { castError = error.message; }
    starting = false;
  }
  render();
});
ui.recToggle.addEventListener("click", () => {
  if (parentState.busy) return;
  askParent(client.cast.recording?.active ? "stop-recording" : "start-recording");
});
ui.shot.addEventListener("click", () => { if (!parentState.busy) askParent("screenshot"); });
ui.cinematic.addEventListener("click", () => { modeNote = ui.cinematic.title; render(); });

// Fullscreen shows the cast picture only, not the page. Escape leaves it
// (the browser handles real fullscreen; this covers the in-page fallback).
function setPseudoFullscreen(on) { ui.stage.classList.toggle("cast-pseudo-fullscreen", on); }
ui.fullscreen.addEventListener("click", async () => {
  if (!document.fullscreenEnabled) return setPseudoFullscreen(true);
  try { await ui.stage.requestFullscreen(); } catch { setPseudoFullscreen(true); }
});
ui.exitFs.addEventListener("click", async () => {
  if (document.fullscreenElement) { try { await document.exitFullscreen(); } catch {} }
  setPseudoFullscreen(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && ui.stage.classList.contains("cast-pseudo-fullscreen")) setPseudoFullscreen(false);
});

// The narrow layout stacks the cards; the page then sizes this frame to its content.
const narrow = window.matchMedia("(max-width: 931px)");
let lastLayout = "";
function postLayout() {
  if (window.parent === window) return;
  const stacked = narrow.matches;
  const height = stacked ? Math.ceil(document.querySelector(".cast-page").getBoundingClientRect().height) : 0;
  const key = `${stacked}:${height}`;
  if (key === lastLayout) return;
  lastLayout = key;
  window.parent.postMessage({ type: "navika-cast-layout", stacked, height }, window.location.origin);
}
new ResizeObserver(postLayout).observe(document.querySelector(".cast-page"));
narrow.addEventListener("change", postLayout);

client.addEventListener("status", render);
client.addEventListener("live", render);
// The REC timer is computed from the gateway's start time, so it stays exact.
setInterval(() => { if (client.cast.recording?.active) render(); }, 500);

// Establish the wired bridge only (Unity's API path); the cast starts only on Start cast.
client.startPolling();
setTimeout(() => void client.connect().catch(() => {}), 250);

// Same API the NAVIKA page (Visual Guide) already calls on this iframe.
window.QuestScreenCast = Object.freeze({
  connect: () => client.connect().catch(() => false),
  connectAuthorized: () => client.connect().catch(() => false),
  startStreaming: () => client.startCast().then(() => true).catch(() => false),
  stopStreaming: () => client.stopCast().then(() => true).catch(() => false),
  disconnect: () => client.stopCast().then(() => true).catch(() => false),
});
render();
postLayout();
