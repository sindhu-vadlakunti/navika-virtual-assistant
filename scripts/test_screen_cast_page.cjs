/* Browser checks of the Screen Cast page (Quest live view). The real cast
   panel code runs against fixture /quest/* responses and a fixture gateway
   WebSocket that streams real H.264 (encoded in the browser with WebCodecs),
   so the real decoder and renderer draw the picture. No headset is needed and
   no real device is touched. Set NAVIKA_SHOTS=<dir> to save screenshots. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const SHOTS = process.env.NAVIKA_SHOTS || '';

const quest = { connected:false, state:'disconnected' };
let cast;
const resetCast = () => { cast = { cast_state:'stopped', diagnostic_message:'', target:{ width:1920, height:1080 }, actual:null, dropped_frames:0, recording:{ active:false }, last_recording:null }; };
resetCast();
const fail = { start:false, screenshot:false };
const calls = [];
const status = () => ({
  success:true, connected:quest.connected, state:quest.state, device_name:quest.connected ? 'Quest 3S' : '',
  gateway_running:true, gateway_port:8765, diagnostic_message:quest.connected ? 'Quest connected.' : 'No Quest found. Connect the USB data cable.',
  navika_cast:cast,
});

async function encodeStream(page) {
  // 2 s of 1920x1080 H.264 (Annex-B, keyframe every 30 frames), base64 per access unit.
  return page.evaluate(async () => {
    const canvas = new OffscreenCanvas(1920, 1080);
    const g = canvas.getContext('2d');
    const units = [];
    const encoder = new VideoEncoder({
      output: chunk => { const data = new Uint8Array(chunk.byteLength); chunk.copyTo(data); let s = ''; for (const b of data) s += String.fromCharCode(b); units.push({ key:chunk.type === 'key', data:btoa(s) }); },
      error: e => { throw e; },
    });
    encoder.configure({ codec:'avc1.640028', width:1920, height:1080, bitrate:4_000_000, framerate:30, avc:{ format:'annexb' } });
    for (let i = 0; i < 60; i++) {
      const grad = g.createLinearGradient(0, 0, 1920, 1080);
      grad.addColorStop(0, '#0a1f45'); grad.addColorStop(1, '#10356d');
      g.fillStyle = grad; g.fillRect(0, 0, 1920, 1080);
      g.fillStyle = '#4db3ff'; g.fillRect(200 + i * 20, 420, 240, 240);
      g.fillStyle = '#fff'; g.font = 'bold 72px sans-serif'; g.fillText('NAVIKA TEST FEED', 640, 260);
      // A full-width bar along each edge, so cropping would be visible.
      g.fillStyle = '#e5342d'; g.fillRect(0, 0, 1920, 12); g.fillRect(0, 1068, 1920, 12); g.fillRect(0, 0, 12, 1080); g.fillRect(1908, 0, 12, 1080);
      const frame = new VideoFrame(canvas, { timestamp:i * 33333 });
      encoder.encode(frame, { keyFrame:i % 30 === 0 });
      frame.close();
    }
    await encoder.flush();
    return units;
  });
}

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const context = await browser.newContext({ viewport:{ width:1920, height:1080 } });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));

  let units = [];
  await context.routeWebSocket(/:8765\/v1\/navika-cast/, ws => {
    let timer = null, n = 0, pts = 0;
    ws.send(JSON.stringify({ type:'video-config', codec:'avc1.640028', width:1920, height:1080 }));
    timer = setInterval(() => {
      if (cast.cast_state !== 'streaming' || !units.length) return;
      const unit = units[n++ % units.length];
      const data = Buffer.from(unit.data, 'base64');
      const head = Buffer.alloc(9); head[0] = unit.key ? 1 : 0; head.writeBigUInt64BE(BigInt(pts += 33333), 1);
      ws.send(Buffer.concat([head, data]));
    }, 33);
    ws.onClose(() => clearInterval(timer));
  });
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    if (p === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (p === '/quest/viewer') return route.fulfill({ status:302, headers:{ location:'/screen-cast/cast/?v=test' } });
    if (p === '/' || p.startsWith('/static/') || p.startsWith('/screen-cast/') || url.host !== new URL(BASE).host) return route.continue();
    const body = route.request().postData() ? route.request().postDataJSON() : null;
    calls.push({ path:p, body });
    const json = (data, status = 200) => route.fulfill({ status, contentType:'application/json', body:JSON.stringify(data) });
    if (p === '/quest/status' || p === '/quest/connect') return json(status());
    if (p === '/usb/bridge/status') return json({ connected:quest.connected, device_name:'Quest 3S' });
    if (p === '/quest/start-cast') {
      await new Promise(r => setTimeout(r, 400));
      if (fail.start) return json({ detail:{ code:'no_quest', message:'No Quest found. Check the USB data cable.' } }, 409);
      cast.cast_state = 'awaiting_consent'; cast.diagnostic_message = 'Waiting for the wearer to approve screen sharing.';
      return json(status());
    }
    if (p === '/quest/stop-cast') { resetCast(); return json(status()); }
    if (p === '/quest/start-recording') {
      const started_at = new Date(Date.now() - 65_000).toISOString();
      cast.recording = { active:true, id:'rec1', started_at };
      return json({ recording_id:'rec1', started_at });
    }
    if (p === '/quest/stop-recording') {
      cast.recording = { active:false };
      return json({ recording:{ id:'rec1', file:'rec1.mp4', url:'/quest/recordings/rec1/file', duration_s:70, width:1920, height:1080 } });
    }
    if (p === '/quest/screenshot') {
      if (fail.screenshot) return json({ detail:{ code:'no_frame_yet', message:'No full picture yet. Try again in a second.' } }, 409);
      return json({ url:'/static/quest-screenshots/s1.png', width:1920, height:1080 });
    }
    if (p.startsWith('/quest/recordings/')) return p.endsWith('/save') ? json({ success:true }) : route.fulfill({ status:404, body:'' });
    return json({ success:true, message:'OK' });
  });

  const shot = async name => { if (SHOTS) { await page.waitForTimeout(250); await page.screenshot({ path:path.join(SHOTS, `cast-${name}.png`) }); } };
  try {
    await page.goto(BASE);
    units = await encodeStream(page);
    assert.ok(units.length >= 60 && units[0].key, 'Fixture H.264 stream encoded');
    await page.evaluate(() => {
      currentUser = { username:'ajay', role:'user', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      updateHeaderForUser?.();
      showScreen('screen-cast');
    });
    const frame = page.frameLocator('#screen-cast-frame');
    const inFrame = fn => page.frame({ url:/screen-cast\/cast/ }).evaluate(fn);
    const toast = () => page.locator('#page-toast').textContent();
    const chip = page.locator('#cast-usb-chip');

    // ---- No headset: red chip, "Quest not connected" on the stage.
    await page.waitForFunction(() => document.getElementById('cast-usb-chip').dataset.state === 'disconnected');
    assert.equal(await page.locator('#cast-usb-chip-text').textContent(), 'Quest not connected. Connect the USB cable.');
    assert.equal(await frame.locator('#castEmptyTitle').textContent(), 'Quest not connected');
    assert.equal(await frame.locator('#castHeadsetState').textContent(), 'Not found');
    assert.equal(await frame.locator('#castUsbState').textContent(), 'Not connected');
    await shot('1920-disconnected');

    // ---- Connected, cast off: the real headset name, one Start cast button (under the stage).
    quest.connected = true; quest.state = 'ready';
    await page.waitForFunction(() => document.getElementById('cast-usb-chip').dataset.state === 'connected', null, { timeout:5000 });
    assert.equal(await page.locator('#cast-usb-chip-text').textContent(), 'Quest 3S connected by USB');
    assert.equal(await page.locator('.wp-top h1').filter({ hasText:'Quest live view' }).count(), 1);
    assert.equal(await page.locator('#screen-cast-screen .wp-eyebrow').first().textContent(), 'Screen cast');
    await frame.locator('#castEmptyTitle', { hasText:'Quest cast is off' }).waitFor();
    assert.equal(await frame.locator('#castEmptyText').textContent(), 'Press Start cast below. The wearer approves screen sharing once in the headset.');
    assert.deepEqual(await frame.locator('#castSteps li').allTextContents(), ['1Connect the USB cable', '2Press Start cast', '3Wearer approves']);
    assert.equal(await frame.getByRole('button', { name:/start cast/i }).count(), 1, 'Exactly one Start cast button');
    assert.equal(await frame.locator('#castStage button', { hasText:/start cast/i }).count(), 0, 'No Start cast inside the stage');
    assert.equal(await frame.locator('#castHeadsetNote').textContent(), 'Quest 3S');
    assert.equal(await frame.locator('#castBadgeText').textContent(), 'Stopped');
    assert.equal(await frame.locator('#castBadge').getAttribute('aria-live'), 'polite');
    for (const id of ['#castRecToggle', '#castShot']) {
      assert.equal(await frame.locator(id).isDisabled(), true);
      assert.equal(await frame.locator(id).getAttribute('title'), 'Start the cast first');
    }
    assert.deepEqual(await frame.locator('#castFps, #castRes, #castDropped').allTextContents(), ['--', '--', '--']);
    await shot('1920-off');

    // ---- Start: "Starting..." while the request runs, then Connecting with the consent prompt.
    await frame.locator('#castToggle').click();
    assert.equal(await frame.locator('#castToggle').textContent(), 'Starting...');
    assert.equal(await frame.locator('#castToggle').isDisabled(), true, 'No duplicate start');
    assert.equal(await frame.locator('#castBadgeText').textContent(), 'Connecting');
    await frame.locator('#castToggle', { hasText:'Stop cast' }).waitFor();
    assert.equal(await frame.locator('#castConnecting').isVisible(), true);
    assert.equal(await frame.locator('#castConnectingTitle').textContent(), 'Connecting to the headset...');
    assert.match(await frame.locator('#castConnectingText').textContent(), /allow screen sharing/);
    assert.equal(await frame.locator('#castShareState').textContent(), 'Waiting');
    assert.equal(await frame.locator('#castRecToggle').isDisabled(), true);
    assert.notEqual(await toast(), 'Cast started', 'No success before the stream is live');
    await shot('1920-connecting');

    // ---- Wearer approves: the real stream arrives, the picture is drawn, Live.
    cast.cast_state = 'streaming'; cast.diagnostic_message = 'Streaming';
    cast.actual = { width:1920, height:1080, codec:'avc1.640028', fps:30 }; cast.dropped_frames = 2;
    await frame.locator('#castBadgeText', { hasText:'Live' }).waitFor({ timeout:10000 });
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Cast started');
    assert.equal(await frame.locator('#castConnecting').isHidden(), true);
    assert.equal(await frame.locator('#castEmpty').isHidden(), true);
    await frame.locator('#castFps', { hasText:'30' }).waitFor(); // next status poll
    assert.deepEqual(await frame.locator('#castFps, #castRes, #castDropped').allTextContents(), ['30', '1920×1080', '2']);
    assert.deepEqual(await frame.locator('#castFps2, #castRes2, #castDropped2').allTextContents(), ['30', '1920×1080', '2']);
    assert.equal(await frame.locator('#castShareState').textContent(), 'Streaming');
    const geometry = await inFrame(() => {
      const stage = document.getElementById('castStage').getBoundingClientRect();
      const canvas = document.querySelector('#castStage canvas');
      const box = canvas.getBoundingClientRect();
      return { ratio:stage.width / stage.height, fit:getComputedStyle(canvas).objectFit, same:Math.abs(box.width - stage.width) < 1 && Math.abs(box.height - stage.height) < 1, size:[canvas.width, canvas.height] };
    });
    // Sample what is on screen: the stream's red edge bars must all be visible.
    const png = (await frame.locator('#castStage').screenshot()).toString('base64');
    Object.assign(geometry, await page.evaluate(async src => {
      const img = new Image(); img.src = 'data:image/png;base64,' + src; await img.decode();
      const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
      const g = c.getContext('2d'); g.drawImage(img, 0, 0);
      const px = (x, y) => [...g.getImageData(Math.round(x), Math.round(y), 1, 1).data].slice(0, 3);
      return { top:px(img.width / 2, 3), left:px(3, img.height / 2), bottom:px(img.width / 2, img.height - 4), right:px(img.width - 4, img.height / 2) };
    }, png));
    assert.ok(Math.abs(geometry.ratio - 16 / 9) < 0.01, `Stage is 16:9 (${geometry.ratio})`);
    assert.equal(geometry.fit, 'contain');
    assert.ok(geometry.same, 'Picture fills the 16:9 stage');
    assert.deepEqual(geometry.size, [1920, 1080], 'Canvas keeps the stream size');
    for (const edge of ['top', 'left', 'bottom', 'right']) assert.ok(geometry[edge][0] > 150 && geometry[edge][1] < 110, `${edge} edge visible, not cropped (${geometry[edge]})`);
    assert.equal(await frame.locator('#castRecToggle').isDisabled(), false);
    assert.equal(await frame.locator('#castRecToggle').getAttribute('title'), '');
    await shot('1920-live');

    // ---- Recording: red pulsing button, REC timer from the gateway's start time.
    await frame.locator('#castRecToggle').click();
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Recording started');
    await frame.locator('#castRecLabel', { hasText:'Stop recording' }).waitFor();
    assert.equal(await frame.locator('#castRecToggle').evaluate(b => b.classList.contains('cast-btn--recording')), true);
    assert.equal(await frame.locator('#castHudRec').isVisible(), true);
    assert.match(await frame.locator('#castHudRecTime').textContent(), /^REC 01:0[5-7]$/);
    assert.match(await frame.locator('#castRecState').textContent(), /^Recording 01:0[5-7]$/);
    await page.waitForTimeout(1600);
    assert.match(await frame.locator('#castHudRecTime').textContent(), /^REC 01:0[6-9]$/, 'Timer advances with real time');
    await shot('1920-recording');

    // ---- Screenshot: flash and toast only on success; failure shows the reason.
    await frame.locator('#castShot').click();
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Screenshot saved');
    assert.equal(await frame.locator('#castFlash').evaluate(f => f.classList.contains('cast-flash--go')), true);
    await frame.locator('#castNote', { hasText:'Screenshot saved (1920×1080). Open' }).waitFor();
    assert.equal(await frame.locator('#castNote a').getAttribute('href'), '/static/quest-screenshots/s1.png');
    await frame.locator('#castFlash').evaluate(f => f.classList.remove('cast-flash--go'));
    await page.evaluate(() => { document.getElementById('page-toast').textContent = ''; });
    fail.screenshot = true;
    await frame.locator('#castShot').click();
    await frame.locator('#castNote', { hasText:'No full picture yet' }).waitFor();
    assert.equal(await frame.locator('#castNote').evaluate(n => n.classList.contains('cast-note--error')), true);
    assert.equal(await frame.locator('#castFlash').evaluate(f => f.classList.contains('cast-flash--go')), false, 'No flash on failure');
    assert.equal(await toast(), '', 'No success toast on failure');
    fail.screenshot = false;

    // ---- Stop recording: the save dialog opens; saving confirms with a toast.
    await frame.locator('#castRecToggle').click();
    await page.locator('#quest-recording-overlay').waitFor({ state:'visible' });
    await frame.locator('#castRecLabel', { hasText:'Start recording' }).waitFor();
    assert.equal(await frame.locator('#castHudRec').isHidden(), true);
    await page.fill('#quest-recording-name', 'AAG cable inspection');
    await page.locator('#quest-recording-form button[type="submit"]').click();
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Recording saved');
    assert.deepEqual(calls.find(c => c.path === '/quest/recordings/rec1/save').body, { name:'AAG cable inspection', tags:'Quest, live cast' });

    // ---- Full screen shows the stage only; leaving it restores the page.
    await frame.locator('#castFullscreen').click();
    await page.waitForFunction(() => document.getElementById('screen-cast-frame').contentDocument.fullscreenElement?.id === 'castStage');
    await inFrame(() => document.exitFullscreen());
    await page.waitForFunction(() => !document.getElementById('screen-cast-frame').contentDocument.fullscreenElement);

    // ---- Stop cast.
    await frame.locator('#castToggle', { hasText:'Stop cast' }).click();
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Cast stopped');
    await frame.locator('#castBadgeText', { hasText:'Stopped' }).waitFor();
    await frame.locator('#castEmptyTitle', { hasText:'Quest cast is off' }).waitFor();
    assert.equal(await frame.locator('#castRecToggle').isDisabled(), true);
    assert.deepEqual(await frame.locator('#castFps, #castRes, #castDropped').allTextContents(), ['--', '--', '--']);

    // ---- A failed start says why and never shows Live.
    fail.start = true;
    await frame.locator('#castToggle').click();
    await frame.locator('#castEmptyTitle', { hasText:'Cast needs attention' }).waitFor();
    assert.equal(await frame.locator('#castEmptyText').textContent(), 'No Quest found. Check the USB data cable.');
    assert.equal(await frame.locator('#castToggle').textContent(), 'Start cast again');
    assert.equal(await frame.locator('#castBadgeText').textContent(), 'Stopped');
    fail.start = false;

    // ---- Layout: side by side on wide windows, stacked below 1180px.
    const layout = async () => inFrame(() => {
      const main = document.querySelector('.cast-main').getBoundingClientRect();
      const rail = document.querySelector('.cast-rail').getBoundingClientRect();
      const stage = document.getElementById('castStage').getBoundingClientRect();
      return { side:rail.left >= main.right - 1, below:rail.top >= main.bottom - 1, ratio:stage.width / stage.height, overflow:document.documentElement.scrollWidth > document.documentElement.clientWidth };
    });
    for (const [w, h, stacked] of [[1920, 1080, false], [1366, 768, false], [1000, 800, true], [390, 844, true]]) {
      await page.setViewportSize({ width:w, height:h });
      await page.waitForTimeout(400);
      const l = await layout();
      assert.equal(stacked ? l.below : l.side, true, `${w}px: cards ${stacked ? 'below' : 'beside'} the cast card`);
      assert.ok(Math.abs(l.ratio - 16 / 9) < 0.01, `${w}px: stage stays 16:9`);
      assert.equal(l.overflow, false, `${w}px: no sideways overflow in the panel`);
      const pageOverflow = await page.evaluate(() => document.getElementById('screen-cast-screen').scrollWidth > document.getElementById('screen-cast-screen').clientWidth);
      assert.equal(pageOverflow, false, `${w}px: no sideways page overflow`);
      if (stacked) {
        const fits = await page.evaluate(() => { const f = document.getElementById('screen-cast-frame'); return Math.abs(f.getBoundingClientRect().height - f.contentDocument.querySelector('.cast-page').getBoundingClientRect().height) < 2; });
        assert.ok(fits, `${w}px: the page scrolls as one (frame sized to its content)`);
      }
      await shot(`${w}-off`);
    }
    // Below 860px the sidebar is a drawer behind the menu button.
    assert.equal(await page.locator('#sidebar-toggle').isVisible(), true, 'Menu button on a phone');

    assert.deepEqual(errors, []);
    console.log('PASS screen cast: real headset chip, off/connecting/live states, one Start cast, live H.264 picture 16:9 uncropped, real stats, recording timer, screenshot flash only on success, save toast, full screen, stop, failed start, 1920/1366/1000/390 layouts');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
