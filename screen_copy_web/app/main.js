import { CropManager } from "./crop-manager.js?v=quest-live-view13";
import { ConnectionManager } from "./connection-manager.js?v=quest-live-view9";
import { createLogger } from "./logger.js";

const ui = {
  connectBtn: document.getElementById("connectBtn"),
  statusDot: document.getElementById("statusDot"), statusText: document.getElementById("statusText"),
  videoContainer: document.getElementById("video-container"), placeholder: document.getElementById("placeholder"),
  stageCard: document.getElementById("stageCard"), fullScreenBtn: document.getElementById("fullScreenBtn"),
  stageState: document.getElementById("stageState"), usbState: document.getElementById("usbState"),
  videoState: document.getElementById("videoState"), bridgeState: document.getElementById("bridgeState"),
  fpsValue: document.getElementById("fpsValue"), droppedValue: document.getElementById("droppedValue"),
  recordingControls: document.getElementById("recordingControls"), recordStartBtn: document.getElementById("recordStartBtn"),
  recordStopBtn: document.getElementById("recordStopBtn"), recordingState: document.getElementById("recordingState"),
  recordingTimer: document.getElementById("recordingTimer"),
};

const cropManager = new CropManager({ container: ui.videoContainer });
// Right eye, trimmed to 80% x 73%, is the confirmed-good default (see
// crop-manager.js). CropManager remembers whatever the operator last picked
// (see its own #loadView/#loadZoom), so nothing is forced here beyond that.
// Recording belongs to the NAVIKA page, not to this transport/display
// package.
cropManager.selectFitMode("fit");
const connection = new ConnectionManager({ ui, cropManager, log: createLogger(document.getElementById("log")) });

const EYE_LABEL = { left: "Left eye", right: "Right eye", both: "Both eyes" };
const viewSummary = document.getElementById("viewSummary");
const eyeButtons = document.querySelectorAll("[data-eye]");
const zoomXSlider = document.getElementById("zoomXSlider");
const zoomYSlider = document.getElementById("zoomYSlider");
const zoomXValue = document.getElementById("zoomXValue");
const zoomYValue = document.getElementById("zoomYValue");

function syncViewControls() {
  const isBoth = cropManager.selectedView === "both";
  eyeButtons.forEach(btn => btn.classList.toggle("active", btn.dataset.eye === cropManager.selectedView));
  // "Both eyes" always shows the full combined frame — a per-eye trim
  // doesn't apply to it (see CropManager#crop), so the sliders show 100%
  // and are disabled rather than displaying a crop that isn't actually
  // happening.
  const xPercent = isBoth ? 100 : Math.round(cropManager.selectedZoomX * 100);
  const yPercent = isBoth ? 100 : Math.round(cropManager.selectedZoomY * 100);
  if (zoomXSlider) { zoomXSlider.value = String(xPercent); zoomXSlider.disabled = isBoth; }
  if (zoomYSlider) { zoomYSlider.value = String(yPercent); zoomYSlider.disabled = isBoth; }
  if (zoomXValue) zoomXValue.textContent = `${xPercent}%`;
  if (zoomYValue) zoomYValue.textContent = `${yPercent}%`;
  if (viewSummary) {
    const cropNote = !isBoth && (xPercent < 100 || yPercent < 100) ? ` (cropped ${xPercent}% × ${yPercent}%)` : "";
    viewSummary.innerHTML = `<b>SHOWING</b>${EYE_LABEL[cropManager.selectedView]}${cropNote}. Use Full Screen for a TV-size view.`;
  }
}
eyeButtons.forEach(btn => btn.addEventListener("click", () => { cropManager.select(btn.dataset.eye); syncViewControls(); }));
zoomXSlider?.addEventListener("input", () => { cropManager.selectZoomX(Number(zoomXSlider.value) / 100); syncViewControls(); });
zoomYSlider?.addEventListener("input", () => { cropManager.selectZoomY(Number(zoomYSlider.value) / 100); syncViewControls(); });
syncViewControls();

ui.connectBtn.addEventListener("click", () => void (connection.isStreaming ? connection.stopStreaming() : connection.startStreaming()));
ui.recordStartBtn.addEventListener("click", () => {
  window.parent?.postMessage({ type: "navika-quest-recording-action", action: "start" }, window.location.origin);
});
ui.recordStopBtn.addEventListener("click", () => {
  window.parent?.postMessage({ type: "navika-quest-recording-action", action: "stop" }, window.location.origin);
});

document.addEventListener("quest-screen-cast:status", event => {
  const live = event.detail?.state === "connected";
  ui.recordingControls.hidden = !live;
  if (!live) {
    ui.recordStartBtn.disabled = true;
    ui.recordStopBtn.disabled = true;
    ui.recordingState.textContent = "Start streaming to record";
    ui.recordingTimer.textContent = "00:00";
  }
});
window.addEventListener("message", event => {
  if (event.origin !== window.location.origin || event.data?.type !== "navika-quest-recording-state") return;
  const state = event.data;
  ui.recordingControls.hidden = !state.visible;
  ui.recordStartBtn.disabled = !state.canRecord || state.recording;
  ui.recordStopBtn.disabled = !state.recording;
  ui.recordStartBtn.classList.toggle("active", Boolean(state.recording));
  ui.recordStartBtn.textContent = state.recording ? "RECORDING" : "RECORD DISPLAY";
  ui.recordingState.textContent = state.message || "Live display ready";
  ui.recordingTimer.textContent = state.timer || "00:00";
});

function setPseudoFullscreen(active) {
  ui.stageCard.classList.toggle("pseudo-fullscreen", active);
  ui.fullScreenBtn.textContent = active ? "EXIT FULL SCREEN" : "FULL SCREEN";
  requestAnimationFrame(() => cropManager.apply());
}

ui.fullScreenBtn.addEventListener("click", async () => {
  if (ui.stageCard.classList.contains("pseudo-fullscreen")) return setPseudoFullscreen(false);
  if (document.fullscreenElement) { try { await document.exitFullscreen(); } catch {} return; }
  if (!document.fullscreenEnabled) return setPseudoFullscreen(true);
  try { await ui.stageCard.requestFullscreen(); } catch { setPseudoFullscreen(true); }
});
document.addEventListener("fullscreenchange", () => {
  ui.fullScreenBtn.textContent = document.fullscreenElement === ui.stageCard ? "EXIT FULL SCREEN" : "FULL SCREEN";
  requestAnimationFrame(() => cropManager.apply());
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && ui.stageCard.classList.contains("pseudo-fullscreen")) setPseudoFullscreen(false);
});

// Establish the wired guidance bridge only. It never starts the display.
setTimeout(() => void connection.connect(), 250);
window.addEventListener("pagehide", () => { void connection.teardown({ disconnect: false }); }, { once: true });
window.QuestScreenCast = Object.freeze({
  connect: () => connection.connect(),
  connectAuthorized: () => connection.connectAuthorized(),
  startStreaming: () => connection.startStreaming(),
  stopStreaming: () => connection.stopStreaming(),
  disconnect: () => connection.teardown(),
});
