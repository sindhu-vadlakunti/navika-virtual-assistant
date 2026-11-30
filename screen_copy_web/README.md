# Quest 3 USB Screen Cast

A responsive, black-and-white WebUSB casting UI with only connection controls,
three eye-view presets, and a log panel. It adapts from a desktop side panel to
a stacked layout for smaller browser windows.

This project now runs entirely from local files. It never loads JavaScript from a CDN and it pushes the included Scrcpy 4.1 `scrcpy-server.jar` to the headset when connecting.

## Start locally

Run this once from this folder:

```powershell
npm.cmd run serve
```

Then open `http://127.0.0.1:8080` in Chrome or Edge. Keep the terminal running while using the cast page. Do not open `index.html` directly with `file://`; WebUSB and the local server-binary fetch need the localhost origin.

`npm.cmd run serve` uses the local `node_modules` copy. It does not download anything. The runtime files required for casting are `index.html`, `cast-dependencies.js`, and `scrcpy-server.jar`.

## Integrating with another web project

Serve this folder from a secure origin (or `localhost`) and load `index.html` in
an iframe or as a dedicated route. WebUSB requires a user click in the embedded
page, so call the API from a user-initiated action only:

```js
const cast = document.querySelector("iframe").contentWindow.QuestScreenCast;
await cast.connect();
cast.selectView("both"); // "left", "right", or "both"
await cast.disconnect();
```

The page also emits `quest-screen-cast:status`, `quest-screen-cast:viewchange`,
and `quest-screen-cast:log` events. Their details contain the current status,
selected view, or log message respectively. When embedding cross-origin, use a
same-origin proxy or a small `postMessage` bridge because direct iframe access
is restricted by the browser.

## Updating the local bundle

Only if you intentionally change dependency versions, run:

```powershell
npm.cmd run build
```

This rebuilds `cast-dependencies.js` from the locally installed packages. The package versions are locked in `package-lock.json`.

## Rendering architecture

The video path is split into ES modules in `app/`. `scrcpy-4-1-options.js` adapts
Scrcpy 4.1's session and media-packet format until Tango ADB publishes native
4.x support. `ScrcpyVideoDecoder` applies
bounded WebCodecs backpressure and resumes at a keyframe after a configuration
change. `VideoRenderer` owns every `VideoFrame` and presents through one
`requestAnimationFrame` slot: if several frames arrive before refresh, only the
newest survives. WebGL is preferred and falls back to `bitmaprenderer` after a
real renderer failure; temporary `ImageBitmap` objects are explicitly closed.

The watchdog observes stream progress rather than sampling canvas pixels, so it
does not force GPU readback or reset a healthy decoder.

`scrcpy-server-v3.3.3.jar` is retained as a verified rollback copy and is not
selected by the application.
