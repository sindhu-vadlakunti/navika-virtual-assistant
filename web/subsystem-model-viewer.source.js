import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const MODEL_ROOT = "/static/subsystem-models";

// This is the single source of truth for walkthrough model associations.
// glTF binary (.glb) — the format the web 3D stack is actually built for: compact,
// fast to parse, correct PBR materials and color management out of the box. Matches
// the "3D ASR 3D Models" folder the backend serves at MODEL_ROOT.
const SUBSYSTEM_MODELS = Object.freeze({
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

// Shared across every load — Draco only kicks in if a given .glb actually used
// mesh compression on export; harmless (never invoked) otherwise.
const dracoLoader = new DRACOLoader();
dracoLoader.setDecoderPath("/static/assets/draco/");

// Default start view: straight-on, gentle high tilt, camera on the -Z side. glTF's
// convention is that a model's front faces -Z, so the camera has to sit on -Z looking
// back toward +Z to see that front — a +Z camera (looking the other way) sees the back,
// which is what was happening. Not every source model will honor that convention
// perfectly — add a per-code override here once you've seen a specific one open backward
// anyway, e.g. DAVC: { x: 0, y: 0.16, z: 1 }.
const VIEW_DIRECTION_OVERRIDES = {};
function viewDirectionFor(code) {
  const o = VIEW_DIRECTION_OVERRIDES[code];
  return o ? new THREE.Vector3(o.x, o.y, o.z).normalize() : new THREE.Vector3(0, 0.16, -1).normalize();
}

class SubsystemModelViewer {
  constructor({ canvas, stage, message, status }) {
    this.canvas = canvas;
    this.stage = stage;
    this.message = message;
    this.status = status;
    this.currentCode = null;
    this.model = null;
    this.loadToken = 0;
    this.defaultView = null;
    this.visible = true;
    this.frameId = 0;

    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.02;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(35, 1, 0.01, 10000);
    this.camera.position.set(3, 2, 4);

    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.075;
    this.controls.enablePan = false;
    this.controls.screenSpacePanning = false;

    this.addLighting();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(stage);

    this.visibilityObserver = new IntersectionObserver(([entry]) => {
      this.visible = entry.isIntersecting;
      if (this.visible) this.startRendering();
      else this.stopRendering();
    }, { threshold: 0.01 });
    this.visibilityObserver.observe(stage);
    this.resize();
  }

  addLighting() {
    // Balanced studio lighting preserves shading on pale equipment instead of
    // washing large white panels into the background.
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x314d6c, 1.45));

    const key = new THREE.DirectionalLight(0xffffff, 3.35);
    key.position.set(4, 6, 5);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.near = 0.1;
    key.shadow.camera.far = 100;
    this.scene.add(key);

    const fill = new THREE.DirectionalLight(0xc8e0ff, 1.25);
    fill.position.set(-5, 3, 4);
    this.scene.add(fill);

    const rim = new THREE.DirectionalLight(0xd7e9ff, 1.35);
    rim.position.set(-3, 4, -5);
    this.scene.add(rim);
  }

  resize() {
    const width = Math.max(1, this.stage.clientWidth);
    const height = Math.max(1, this.stage.clientHeight);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  }

  async show(code) {
    const normalizedCode = String(code || "").trim().toUpperCase();
    const url = SUBSYSTEM_MODELS[normalizedCode];
    const token = ++this.loadToken;
    this.currentCode = normalizedCode;
    this.disposeCurrentModel();

    if (!url) {
      this.setState("unavailable", "3D model not available for this subsystem.");
      return;
    }

    this.setState("loading", "Loading 3D model…");

    try {
      const object = await this.loadGltf(url, token);
      if (token !== this.loadToken) {
        this.disposeObject(object);
        return;
      }

      this.prepareModel(object);
      this.model = object;
      this.scene.add(object);
      this.fitCamera(object, normalizedCode);
      this.setState("ready", "");
      this.startRendering();
    } catch (error) {
      if (token !== this.loadToken) return;
      console.error(`Could not load ${normalizedCode} walkthrough model`, error);
      this.setState("error", "The 3D model could not be loaded.");
    }
  }

  loadGltf(url, token) {
    return new Promise((resolve, reject) => {
      const loader = new GLTFLoader();
      loader.setDRACOLoader(dracoLoader);
      loader.load(
        url,
        (gltf) => resolve(gltf.scene),
        (event) => {
          if (token !== this.loadToken || !event.total) return;
          const percent = Math.min(99, Math.round((event.loaded / event.total) * 100));
          this.message.textContent = `Loading 3D model… ${percent}%`;
        },
        reject,
      );
    });
  }

  prepareModel(object) {
    object.traverse((child) => {
      if (!child.isMesh) return;
      child.castShadow = true;
      child.receiveShadow = true;
      const materials = Array.isArray(child.material) ? child.material : [child.material];
      materials.filter(Boolean).forEach((material) => {
        if (material.map) {
          material.map.colorSpace = THREE.SRGBColorSpace;
          material.map.anisotropy = Math.min(4, this.renderer.capabilities.getMaxAnisotropy());
        }
        // A near-mirror roughness (common on exported PBR materials that never had a real
        // environment map in mind) throws sharp, blown-out specular hotspots under our
        // three-point directional rig — easy to mistake for a texture/UV problem. Floor it.
        if ("roughness" in material && material.roughness < 0.4) material.roughness = 0.4;
        material.needsUpdate = true;
      });
    });
  }

  fitCamera(object, code) {
    object.updateMatrixWorld(true);
    let box = new THREE.Box3().setFromObject(object);
    const center = box.getCenter(new THREE.Vector3());
    object.position.sub(center);
    object.updateMatrixWorld(true);
    box = new THREE.Box3().setFromObject(object);

    const size = box.getSize(new THREE.Vector3());
    const verticalFov = THREE.MathUtils.degToRad(this.camera.fov);
    const fitHeight = size.y / (2 * Math.tan(verticalFov / 2));
    const fitWidth = size.x / (2 * Math.tan(verticalFov / 2) * this.camera.aspect);
    // Keep enough depth clearance for orbiting while allowing the model to
    // occupy most of the enlarged canvas instead of appearing as a thumbnail.
    const depthAllowance = size.z * 0.12;
    const distance = Math.max(fitHeight, fitWidth) * 1.1 + depthAllowance;
    const direction = viewDirectionFor(code);

    this.camera.position.copy(direction.multiplyScalar(Math.max(distance, 1)));
    this.camera.near = Math.max(distance / 1000, 0.01);
    this.camera.far = Math.max(distance * 100, 100);
    this.camera.updateProjectionMatrix();
    this.controls.target.set(0, 0, 0);
    this.controls.minDistance = Math.max(distance * 0.3, 0.05);
    this.controls.maxDistance = distance * 4;
    this.controls.update();
    this.defaultView = { position: this.camera.position.clone(), target: this.controls.target.clone() };
  }

  // Restores the camera that fitCamera chose for the current model.
  resetView() {
    if (!this.model || !this.defaultView) return;
    this.camera.position.copy(this.defaultView.position);
    this.controls.target.copy(this.defaultView.target);
    this.controls.update();
  }

  setState(state, text) {
    this.stage.dataset.state = state;
    this.status.dataset.state = state;
    this.status.textContent = state === "ready" ? "Ready" : state === "loading" ? "Loading" : "Unavailable";
    this.message.textContent = text;
    this.message.hidden = !text;
  }

  startRendering() {
    if (!this.visible || this.frameId) return;
    const render = () => {
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
      this.frameId = requestAnimationFrame(render);
    };
    render();
  }

  stopRendering() {
    if (!this.frameId) return;
    cancelAnimationFrame(this.frameId);
    this.frameId = 0;
  }

  clear() {
    this.loadToken += 1;
    this.currentCode = null;
    this.stopRendering();
    this.disposeCurrentModel();
    this.renderer.renderLists.dispose();
    this.setState("waiting", "Select a subsystem to view its model.");
  }

  disposeCurrentModel() {
    if (this.model) {
      this.scene.remove(this.model);
      this.disposeObject(this.model);
      this.model = null;
      this.defaultView = null;
    }
  }

  disposeObject(object) {
    object.traverse((child) => {
      if (!child.isMesh) return;
      child.geometry?.dispose();
      const materials = Array.isArray(child.material) ? child.material : [child.material];
      materials.filter(Boolean).forEach((material) => {
        Object.values(material).forEach((value) => {
          if (value?.isTexture) value.dispose();
        });
        material.dispose();
      });
    });
  }
}

const canvas = document.getElementById("tour-model-canvas");
const stage = document.getElementById("tour-model-stage");
const message = document.getElementById("tour-model-message");
const status = document.getElementById("tour-model-status");

if (canvas && stage && message && status) {
  const viewer = new SubsystemModelViewer({ canvas, stage, message, status });
  window.SubsystemModelViewer = Object.freeze({
    show: (code) => viewer.show(code),
    clear: () => viewer.clear(),
    resetView: () => viewer.resetView(),
    models: SUBSYSTEM_MODELS,
  });

  window.addEventListener("navika:subsystem-model", (event) => {
    const code = event.detail?.code;
    if (code) viewer.show(code);
    else viewer.clear();
  });
}

export { SUBSYSTEM_MODELS, SubsystemModelViewer };
