const VERTEX_SHADER = `attribute vec2 position; varying highp vec2 uv; void main() { gl_Position = vec4(position, 0., 1.); uv = vec2((position.x + 1.) / 2., (1. - position.y) / 2.); }`;
const FRAGMENT_SHADER = `varying highp vec2 uv; uniform sampler2D videoTexture; void main() { gl_FragColor = texture2D(videoTexture, uv); }`;

/**
 * Presents at most one VideoFrame per animation frame. Ownership of a frame
 * passed to offer() transfers here and it is always closed exactly once.
 */
export class VideoRenderer {
  /** @param {{mode?: "auto" | "webgl" | "bitmap", minimumDimension?: number, onCanvasChanged?: (canvas: HTMLCanvasElement) => void, onSizeChanged?: (width: number, height: number) => void, onFrameRendered?: () => void, onFailure?: (error: unknown) => void}} options */
  constructor(options = {}) {
    this.mode = options.mode ?? "auto";
    this.minimumDimension = options.minimumDimension ?? 1;
    this.onCanvasChanged = options.onCanvasChanged ?? (() => {});
    this.onSizeChanged = options.onSizeChanged ?? (() => {});
    this.onFrameRendered = options.onFrameRendered ?? (() => {});
    this.onFailure = options.onFailure ?? (() => {});
    this.pendingFrame = null;
    this.rafId = 0;
    this.rendering = false;
    this.suspended = false;
    this.disposed = false;
    this.epoch = 0;
    this.width = 0;
    this.height = 0;
    this.stats = { received: 0, rendered: 0, dropped: 0, failures: 0 };
    this.#createBackend(this.mode === "bitmap" ? "bitmap" : "webgl");
  }

  /** @param {VideoFrame} frame */
  offer(frame) {
    this.stats.received++;
    if (this.disposed || this.suspended || !this.#validFrame(frame)) return this.#drop(frame);
    if (this.pendingFrame) this.#drop(this.pendingFrame);
    this.pendingFrame = frame;
    this.#requestFrame();
  }

  /** Prevent an in-flight asynchronous bitmap conversion from presenting stale output. */
  suspend() {
    this.suspended = true;
    this.epoch++;
    if (this.pendingFrame) { this.#drop(this.pendingFrame); this.pendingFrame = null; }
  }
  resume() { if (!this.disposed) { this.suspended = false; this.#requestFrame(); } }

  dispose() {
    this.disposed = true;
    this.suspend();
    if (this.rafId) cancelAnimationFrame(this.rafId);
    this.rafId = 0;
    this.#destroyBackend();
  }

  #requestFrame() {
    if (!this.rafId && !this.rendering && !this.suspended && this.pendingFrame) {
      this.rafId = requestAnimationFrame(() => { this.rafId = 0; void this.#renderLatest(); });
    }
  }

  async #renderLatest() {
    if (this.rendering || this.suspended || this.disposed) return;
    const frame = this.pendingFrame;
    this.pendingFrame = null;
    if (!frame) return;
    this.rendering = true;
    const epoch = this.epoch;
    try {
      this.#resizeFor(frame.displayWidth, frame.displayHeight);
      // Bitmap conversion is async. If newer output arrived while it was being
      // converted, discard this bitmap instead of briefly presenting stale video.
      await this.backend.draw(frame, () => !this.disposed && !this.suspended && epoch === this.epoch && !this.pendingFrame);
      if (!this.suspended && epoch === this.epoch) { this.stats.rendered++; this.onFrameRendered(); }
    } catch (error) {
      this.stats.failures++;
      this.#handleFailure(error);
    } finally {
      frame.close();
      this.rendering = false;
      this.#requestFrame();
    }
  }

  /** @param {number} width @param {number} height */
  #resizeFor(width, height) {
    if (width === this.width && height === this.height) return;
    // A compositor's transient zero/1px surface is not a usable video format.
    if (width < this.minimumDimension || height < this.minimumDimension) throw new Error(`Rejected invalid video frame size ${width}x${height}`);
    this.width = width;
    this.height = height;
    this.canvas.width = width;
    this.canvas.height = height;
    this.backend.resize();
    this.onSizeChanged(width, height);
  }

  #validFrame(frame) { return frame.displayWidth >= this.minimumDimension && frame.displayHeight >= this.minimumDimension; }
  #drop(frame) { this.stats.dropped++; frame.close(); }

  #handleFailure(error) {
    // A lost WebGL context is recoverable without touching the decoder.
    if (this.backend.kind === "webgl" && this.mode === "auto") {
      try { this.#createBackend("bitmap"); return; } catch (fallbackError) { error = fallbackError; }
    }
    this.onFailure(error);
  }

  #createBackend(kind) {
    this.#destroyBackend();
    const canvas = document.createElement("canvas");
    let backend;
    if (kind === "webgl") {
      try { backend = new WebGlBackend(canvas); } catch (error) {
        if (this.mode === "webgl") throw error;
        backend = new BitmapBackend(canvas);
      }
    } else backend = new BitmapBackend(canvas);
    this.canvas = canvas;
    this.backend = backend;
    this.width = 0;
    this.height = 0;
    canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); this.#handleFailure(new Error("WebGL context lost")); }, { once: true });
    this.onCanvasChanged(canvas);
  }
  #destroyBackend() { this.backend?.dispose(); this.backend = null; }
}

class WebGlBackend {
  constructor(canvas) {
    this.kind = "webgl";
    this.gl = canvas.getContext("webgl2", { alpha: false, antialias: false, powerPreference: "high-performance", failIfMajorPerformanceCaveat: true }) || canvas.getContext("webgl", { alpha: false, antialias: false, powerPreference: "high-performance", failIfMajorPerformanceCaveat: true });
    if (!this.gl) throw new Error("WebGL is unavailable");
    const gl = this.gl;
    const program = gl.createProgram();
    const vertex = this.#shader(gl.VERTEX_SHADER, VERTEX_SHADER);
    const fragment = this.#shader(gl.FRAGMENT_SHADER, FRAGMENT_SHADER);
    gl.attachShader(program, vertex); gl.attachShader(program, fragment); gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || "WebGL program link failed");
    gl.useProgram(program);
    this.program = program; this.vertex = vertex; this.fragment = fragment;
    this.buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, -1, 1, 1, 1, 1, -1]), gl.STATIC_DRAW);
    const location = gl.getAttribLocation(program, "position"); gl.enableVertexAttribArray(location); gl.vertexAttribPointer(location, 2, gl.FLOAT, false, 0, 0);
    this.texture = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, this.texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.uniform1i(gl.getUniformLocation(program, "videoTexture"), 0);
  }
  // Changing canvas.width / height resets WebGL's current state. Rebind the
  // complete pipeline so the first decoded Quest frame cannot leave a blank
  // black canvas after its native dimensions are known.
  resize() { this.#bindPipeline(); }
  draw(frame) {
    const gl = this.gl;
    this.#bindPipeline();
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, frame);
    gl.drawArrays(gl.TRIANGLE_FAN, 0, 4);
  }
  dispose() { const gl = this.gl; if (!gl) return; gl.deleteTexture(this.texture); gl.deleteBuffer(this.buffer); gl.deleteProgram(this.program); gl.deleteShader(this.vertex); gl.deleteShader(this.fragment); this.gl = null; }
  #bindPipeline() {
    const gl = this.gl;
    if (!gl) return;
    gl.useProgram(this.program);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
    const location = gl.getAttribLocation(this.program, "position");
    gl.enableVertexAttribArray(location);
    gl.vertexAttribPointer(location, 2, gl.FLOAT, false, 0, 0);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    gl.uniform1i(gl.getUniformLocation(this.program, "videoTexture"), 0);
    gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);
  }
  #shader(type, source) { const shader = this.gl.createShader(type); this.gl.shaderSource(shader, source); this.gl.compileShader(shader); if (!this.gl.getShaderParameter(shader, this.gl.COMPILE_STATUS)) throw new Error(this.gl.getShaderInfoLog(shader) || "WebGL shader compile failed"); return shader; }
}

class BitmapBackend {
  constructor(canvas) { this.kind = "bitmap"; this.context = canvas.getContext("bitmaprenderer", { alpha: false }); if (!this.context) throw new Error("bitmaprenderer is unavailable"); }
  resize() {}
  async draw(frame, canPresent) { const bitmap = await createImageBitmap(frame); try { if (canPresent()) this.context.transferFromImageBitmap(bitmap); } finally { bitmap.close(); } }
  dispose() { this.context = null; }
}
