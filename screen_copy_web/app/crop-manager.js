/*
 * Derived from CastSurface (MIT, Copyright 2026 Ajay Kumar).
 * NAVIKA uses its responsive presentation logic only; USB/ADB remains owned
 * exclusively by the NAVIKA Quest Gateway.
 */
const STORAGE_KEY = "navika-quest-operator-view-v4";
const FIT_STORAGE_KEY = "navika-quest-fit-mode-v2";
const ZOOM_X_STORAGE_KEY = "navika-quest-zoom-x-v1";
// Bumped to v2: the default height trim changed (73% -> 80%) and this key
// existing already meant "resume whatever was saved," which would otherwise
// have kept showing 73% for anyone who'd already tuned it in the old app.
const ZOOM_Y_STORAGE_KEY = "navika-quest-zoom-y-v2";
export const ZOOM_MIN = 0.35, ZOOM_MAX = 1;
// Confirmed on-device: right eye, trimmed to 80% width / 80% height, clears
// the black margin cleanly. Still just a default — both sliders stay fully
// adjustable live in the panel. "Both eyes" always shows the full, uncropped
// combined frame — a per-eye trim doesn't make sense against the side-by-side
// source, so that view ignores zoomX/zoomY entirely (see #crop()).
const ZOOM_X_DEFAULT = 0.8, ZOOM_Y_DEFAULT = 0.8;

/**
 * Centers an undistorted Quest mirror. Single-eye is the default, matching
 * Meta's own casting app (Right/Left Eye + a Cropped/Cinematic 16:9 view)
 * rather than the raw dual-eye side-by-side frame.
 *
 * Trimming the black margin a lens-warped per-eye render always carries is
 * NOT a plain aspect-ratio crop: on this hardware the margin is almost all
 * horizontal (wide black bars either side) with very little vertical margin,
 * so a single symmetric "16:9 crop" mostly just trimmed height and left the
 * side bars untouched. There's no public calibration for exactly where the
 * flat sweet spot sits within the fisheye render, and it can plausibly vary
 * by headset/firmware — so instead of guessing fixed presets again, width
 * and height are trimmed independently and live, via two sliders the
 * operator drags while watching the actual feed until the bars are gone.
 * Whatever they land on is remembered per-browser.
 */
export class CropManager {
  constructor({ container }) {
    this.container = container;
    this.view = this.#loadView();
    this.fitMode = this.#loadFitMode();
    this.zoomX = this.#loadZoom(ZOOM_X_STORAGE_KEY, ZOOM_X_DEFAULT);
    this.zoomY = this.#loadZoom(ZOOM_Y_STORAGE_KEY, ZOOM_Y_DEFAULT);
    this.frameWidth = 0; this.frameHeight = 0;
    this.frame = null; this.canvas = null; this.backdrop = null; this.backdropContext = null;
    this.resizeObserver = null; this.lastBackdropAt = 0;
  }

  get selectedView() { return this.view; }
  get selectedFitMode() { return this.fitMode; }
  get selectedZoomX() { return this.zoomX; }
  get selectedZoomY() { return this.zoomY; }
  get canvasElement() { return this.canvas; }

  attach(canvas) {
    this.detach();
    this.canvas = canvas;
    this.frame = document.createElement("div");
    this.frame.className = "crop-frame";
    this.backdrop = document.createElement("canvas");
    this.backdrop.className = "crop-backdrop";
    const viewport = document.createElement("div");
    viewport.className = "crop-viewport";
    this.frame.style.cssText = "position:relative;display:block;overflow:hidden;flex:0 0 auto;";
    viewport.style.cssText = "position:relative;width:100%;height:100%;overflow:hidden;";
    canvas.style.cssText = "position:absolute;display:block;max-width:none;max-height:none;visibility:visible;";
    viewport.append(canvas);
    this.frame.append(viewport);
    this.backdropContext = this.backdrop.getContext("2d", { alpha: false });
    this.container.replaceChildren(this.backdrop, this.frame);
    this.resizeObserver = new ResizeObserver(() => this.#fit());
    this.resizeObserver.observe(this.container);
    this.resizeObserver.observe(this.container.parentElement);
    this.apply();
  }

  detach() {
    this.resizeObserver?.disconnect(); this.resizeObserver = null;
    this.frame = this.canvas = this.backdrop = this.backdropContext = null;
    this.frameWidth = this.frameHeight = this.lastBackdropAt = 0;
  }

  select(view) {
    if (!["left", "right", "both"].includes(view)) return;
    this.view = view;
    try { localStorage.setItem(STORAGE_KEY, view); } catch {}
    this.apply();
  }

  selectFitMode(mode) {
    if (!['fit', 'fill'].includes(mode)) return;
    this.fitMode = mode;
    try { localStorage.setItem(FIT_STORAGE_KEY, mode); } catch {}
    this.apply();
  }

  selectZoomX(value) { this.zoomX = this.#clampZoom(value); this.#saveZoom(ZOOM_X_STORAGE_KEY, this.zoomX); this.apply(); }
  selectZoomY(value) { this.zoomY = this.#clampZoom(value); this.#saveZoom(ZOOM_Y_STORAGE_KEY, this.zoomY); this.apply(); }

  getRecordingSource() {
    if (!this.canvas || !this.frameWidth || !this.frameHeight) return null;
    return { canvas: this.canvas, ...this.#crop() };
  }

  setFrameSize(width, height) {
    if (width === this.frameWidth && height === this.frameHeight) return;
    this.frameWidth = width; this.frameHeight = height; this.apply();
  }

  apply() { this.#fit(); }

  /**
   * Keeps the complete, undistorted eye image in front while softly filling a
   * wide display behind it. This removes empty side pillars without enlarging
   * or cutting the operator's actual headset view.
   */
  drawBackdrop() {
    if (!this.backdrop || !this.backdropContext || !this.canvas || !this.frameWidth || !this.frameHeight) return;
    const now = performance.now();
    if (now - this.lastBackdropAt < 100) return; // presentation only; never compete with the live decoder
    this.lastBackdropAt = now;
    const stage = this.container.parentElement;
    const width = Math.max(1, Math.floor(stage.clientWidth));
    const height = Math.max(1, Math.floor(stage.clientHeight));
    if (this.backdrop.width !== width || this.backdrop.height !== height) {
      this.backdrop.width = width; this.backdrop.height = height;
    }
    const crop = this.#crop();
    const scale = Math.max(width / crop.width, height / crop.height);
    const drawWidth = crop.width * scale;
    const drawHeight = crop.height * scale;
    const x = (width - drawWidth) / 2;
    const y = (height - drawHeight) / 2;
    const context = this.backdropContext;
    context.save();
    context.clearRect(0, 0, width, height);
    context.filter = "blur(28px) saturate(1.15) brightness(.6)";
    context.drawImage(this.canvas, crop.x, crop.y, crop.width, crop.height, x, y, drawWidth, drawHeight);
    context.restore();
    const shade = context.createLinearGradient(0, 0, width, 0);
    shade.addColorStop(0, "rgba(4, 15, 28, .42)");
    shade.addColorStop(.5, "rgba(4, 15, 28, .04)");
    shade.addColorStop(1, "rgba(4, 15, 28, .42)");
    context.fillStyle = shade;
    context.fillRect(0, 0, width, height);
  }

  #crop() {
    const eye = this.#eyeCrop();
    if (this.view === "both") return eye; // always the full combined frame, uncropped
    const width = Math.max(1, Math.floor(eye.width * this.zoomX));
    const height = Math.max(1, Math.floor(eye.height * this.zoomY));
    return {
      width, height,
      x: eye.x + Math.floor((eye.width - width) / 2),
      y: eye.y + Math.floor((eye.height - height) / 2),
    };
  }

  #eyeCrop() {
    if (this.view === "both") return { width: this.frameWidth, height: this.frameHeight, x: 0, y: 0 };
    const width = Math.floor(this.frameWidth / 2);
    return { width, height: this.frameHeight, x: this.view === "right" ? this.frameWidth - width : 0, y: 0 };
  }

  #fit() {
    if (!this.frame || !this.canvas || !this.frameWidth || !this.frameHeight) return;
    const crop = this.#crop();
    const stage = this.container.parentElement;
    const scale = (this.fitMode === 'fill' ? Math.max : Math.min)(stage.clientWidth / crop.width, stage.clientHeight / crop.height);
    this.frame.style.width = `${Math.max(1, Math.floor(crop.width * scale))}px`;
    this.frame.style.height = `${Math.max(1, Math.floor(crop.height * scale))}px`;
    this.canvas.style.width = `${Math.max(1, Math.floor(this.frameWidth * scale))}px`;
    this.canvas.style.height = `${Math.max(1, Math.floor(this.frameHeight * scale))}px`;
    this.canvas.style.left = `-${Math.floor(crop.x * scale)}px`;
    this.canvas.style.top = `-${Math.floor(crop.y * scale)}px`;
    this.drawBackdrop();
  }

  #clampZoom(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return ZOOM_X_DEFAULT;
    return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, number));
  }

  #saveZoom(key, value) {
    try { localStorage.setItem(key, String(value)); } catch {}
  }

  #loadZoom(key, fallback) {
    try {
      const value = Number(localStorage.getItem(key));
      return Number.isFinite(value) && value >= ZOOM_MIN && value <= ZOOM_MAX ? value : fallback;
    } catch { return fallback; }
  }

  #loadView() {
    try {
      const value = localStorage.getItem(STORAGE_KEY);
      return ["left", "right", "both"].includes(value) ? value : "right";
    } catch { return "right"; }
  }

  #loadFitMode() {
    try {
      const value = localStorage.getItem(FIT_STORAGE_KEY);
      return ['fit', 'fill'].includes(value) ? value : 'fit';
    } catch { return 'fit'; }
  }
}
