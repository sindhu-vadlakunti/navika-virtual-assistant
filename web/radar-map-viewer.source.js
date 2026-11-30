import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";

// Live 3D models for the Radar System Map's "How the radar team works" diagram. The
// diagram is read-only: models are not clickable or draggable (the subsystem cards above
// it open each guide). Kept separate from subsystem-model-viewer.source.js (the full
// detail-page viewer) so nothing here can regress the subsystem tour.
//
// No post-processing on purpose: bloom forces its output opaque and would paint a black
// box over the transparent stage. Plain renderer.render() keeps alpha intact.

const MODEL_ROOT = "/static/subsystem-models";
const MODEL_URLS = Object.freeze({
  AAG: `${MODEL_ROOT}/AAG.glb`,
  ADPG: `${MODEL_ROOT}/ADPG.glb`,
  CPR: `${MODEL_ROOT}/CPR.glb`,
  DAVC: `${MODEL_ROOT}/DAVC.glb`,
  EC: `${MODEL_ROOT}/EC.glb`,
  EDR: `${MODEL_ROOT}/EDR.glb`,
  EMCU: `${MODEL_ROOT}/EMCU.glb`,
  PAU: `${MODEL_ROOT}/PAU.glb`,
  PCR: `${MODEL_ROOT}/PCR.glb`,
  TCU: `${MODEL_ROOT}/TCU.glb`,
  UPS: `${MODEL_ROOT}/UPS.glb`,
});

const dracoLoader = new DRACOLoader();
dracoLoader.setDecoderPath("/static/assets/draco/");

// Same convention as subsystem-model-viewer.source.js — camera sits on -Z looking back
// toward +Z, matching glTF's "front faces -Z" convention. Keep any per-code front-view
// corrections in sync between the two once a model's true forward axis is known.
const VIEW_DIRECTION_OVERRIDES = {};
function viewDirectionFor(code) {
  const o = VIEW_DIRECTION_OVERRIDES[code];
  return o ? new THREE.Vector3(o.x, o.y, o.z).normalize() : new THREE.Vector3(0, 0.16, -1).normalize();
}

// ---- Grid stage --------------------------------------------------------------------
// Every machine in the flow diagram shows its own live 3D model, borderless, with
// no card chrome — the model just floats over the stage. Eleven separate WebGL contexts
// would risk hitting the browser's per-page context ceiling (and each new context has
// real setup cost), so instead this is ONE renderer + ONE canvas covering the whole
// stage; each subsystem gets its own Scene/Camera and is painted into its card's own
// screen rectangle each frame via the scissor test — the standard Three.js technique
// for "many independent 3D previews sharing one page." See threejs.org's
// "multiple elements" example for the same pattern.

// Same neutral rig as the subsystem detail viewer, so the grey equipment reads as grey
// rather than taking on a blue cast from coloured fill and rim lights.
function addGridLighting(scene) {
  scene.add(new THREE.HemisphereLight(0xffffff, 0x314d6c, 1.45));
  const key = new THREE.DirectionalLight(0xffffff, 3.2);
  key.position.set(4, 6, 5);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xc8e0ff, 1.2);
  fill.position.set(-5, 2, 4);
  scene.add(fill);
  const rim = new THREE.DirectionalLight(0xd7e9ff, 1.35);
  rim.position.set(-3, 5, -6);
  scene.add(rim);
}

function prepareGridMaterials(object) {
  object.traverse((child) => {
    if (!child.isMesh) return;
    const materials = Array.isArray(child.material) ? child.material : [child.material];
    materials.filter(Boolean).forEach((material) => {
      if (material.map) material.map.colorSpace = THREE.SRGBColorSpace;
      if ("roughness" in material && material.roughness < 0.4) material.roughness = 0.4;
      material.needsUpdate = true;
    });
  });
}

function fitGridCamera(camera, object, direction) {
  object.updateMatrixWorld(true);
  let box = new THREE.Box3().setFromObject(object);
  const center = box.getCenter(new THREE.Vector3());
  object.position.sub(center);
  object.updateMatrixWorld(true);
  box = new THREE.Box3().setFromObject(object);

  const size = box.getSize(new THREE.Vector3());
  const verticalFov = THREE.MathUtils.degToRad(camera.fov);
  const aspect = camera.aspect || 1;
  const fitHeight = size.y / (2 * Math.tan(verticalFov / 2));
  const fitWidth = size.x / (2 * Math.tan(verticalFov / 2) * aspect);
  // Diagram models should read as equipment, not thumbnails. The previous 1.3 margin left
  // too much empty space around narrow racks and made their details difficult to recognise.
  const distance = Math.max(fitHeight, fitWidth) * 0.98 + size.z * 0.08;

  camera.position.copy(direction.multiplyScalar(Math.max(distance, 1)));
  camera.near = Math.max(distance / 1000, 0.01);
  camera.far = Math.max(distance * 100, 100);
  camera.lookAt(0, 0, 0);
  camera.updateProjectionMatrix();
}

class GridStage {
  constructor(canvas) {
    this.canvas = canvas;
    this.entries = new Map(); // code -> { scene, camera, mount, loaded }
    this.renderFrame = null;

    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.02;
    this.renderer.setScissorTest(true);

    const watchTarget = canvas.parentElement || canvas;
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(watchTarget);
    this.resize();
  }

  resize() {
    const parent = this.canvas.parentElement || this.canvas;
    const width = Math.max(1, parent.clientWidth);
    const height = Math.max(1, parent.clientHeight);
    this.renderer.setSize(width, height, false);
    this.scheduleRender();
  }

  // Reuses an already-loaded scene if this code was rendered before (e.g. the card
  // layer got regenerated) — only the DOM anchor reference is swapped, nothing reloads.
  ensureSlot(code, mountEl) {
    let entry = this.entries.get(code);
    if (entry) {
      entry.mount = mountEl;
      if (entry.loaded) mountEl.classList.add("is-ready");
      return entry;
    }
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(32, 1, 0.01, 10000);
    addGridLighting(scene);
    entry = { scene, camera, mount: mountEl, object: null, loaded: false, loadingPromise: null };
    this.entries.set(code, entry);
    return entry;
  }

  // script.js calls initGrid() once for the initial subsystem list and again once the
  // richer per-subsystem details arrive — both regenerate the card layer, so loadSlot
  // gets asked to load the same code twice in close succession. Without tracking the
  // in-flight promise, the second call would start its OWN fetch+parse, and if both
  // finished, both copies of the model would land in the same scene — a doubled/ghosted
  // model. Every caller sharing this one promise makes a second overlapping load a no-op.
  loadSlot(code) {
    const entry = this.entries.get(code);
    if (!entry) return Promise.resolve(false);
    if (entry.loaded) return Promise.resolve(true);
    if (entry.loadingPromise) return entry.loadingPromise;
    if (!MODEL_URLS[code]) return Promise.resolve(false);

    entry.loadingPromise = (async () => {
      try {
        const gltf = await new Promise((resolve, reject) => {
          const loader = new GLTFLoader();
          loader.setDRACOLoader(dracoLoader);
          loader.load(MODEL_URLS[code], resolve, undefined, reject);
        });
        const object = gltf.scene;
        prepareGridMaterials(object);
        entry.scene.add(object);
        fitGridCamera(entry.camera, object, viewDirectionFor(code));
        entry.object = object;
        entry.loaded = true;
        entry.mount?.classList.add("is-ready");
        this.scheduleRender();
        return true;
      } catch (error) {
        console.warn(`Radar map grid: ${code} model unavailable (will keep showing its label)`, error);
        return false;
      } finally {
        entry.loadingPromise = null;
      }
    })();

    return entry.loadingPromise;
  }

  scheduleRender() {
    if (this.renderFrame) return;
    this.renderFrame = requestAnimationFrame(() => {
      this.renderFrame = null;
      this.renderAll();
    });
  }

  renderAll() {
    const stage = this.canvas.parentElement || this.canvas;
    const stageRect = stage.getBoundingClientRect();
    const canvasHeight = this.canvas.clientHeight;
    this.entries.forEach((entry) => {
      if (!entry.loaded || !entry.mount) return;
      const r = entry.mount.getBoundingClientRect();
      const w = Math.round(r.width), h = Math.round(r.height);
      if (w <= 0 || h <= 0) return;
      const x = Math.round(r.left - stageRect.left);
      const yTop = Math.round(r.top - stageRect.top);
      const yBottom = canvasHeight - (yTop + h); // WebGL viewport/scissor origin is bottom-left
      entry.camera.aspect = w / h;
      entry.camera.updateProjectionMatrix();
      this.renderer.setScissor(x, yBottom, w, h);
      this.renderer.setViewport(x, yBottom, w, h);
      this.renderer.render(entry.scene, entry.camera);
    });
  }
}

let gridStage = null;

function initGrid(entries) {
  const canvas = document.getElementById("radar-grid-canvas");
  if (!canvas || !entries?.length) return;
  if (!gridStage) gridStage = new GridStage(canvas);
  const toLoad = [];
  entries.forEach(({ code, mount }) => {
    if (!mount) return;
    const entry = gridStage.ensureSlot(code, mount);
    if (!entry.loaded) toLoad.push(code);
  });
  gridStage.scheduleRender(); // repaint immediately with whatever's already loaded
  toLoad.forEach((code) => gridStage.loadSlot(code));
}

function refreshGrid() {
  gridStage?.scheduleRender();
}

window.RadarMapViewer = Object.freeze({ initGrid, refreshGrid });
