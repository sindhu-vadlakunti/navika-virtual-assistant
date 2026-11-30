const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../web/node_modules/playwright');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
function timePassword(time) {
  const [hour, minute] = String(time || '').split(':').map(Number);
  assert.ok(Number.isInteger(hour) && Number.isInteger(minute), `Invalid /server-time value: ${time}`);
  return 'Edgeforce@' + `${String(hour).padStart(2, '0')}${String(minute).padStart(2, '0')}`.split('').reverse().join('');
}
function arrayAt(value, key, pathName) {
  assert.ok(value && Array.isArray(value[key]), `${pathName} response did not contain array ${key}; got ${JSON.stringify(value).slice(0, 400)}`);
  return value[key];
}
(async () => {
  const browser = await chromium.launch({ channel: process.env.NAVIKA_BROWSER || 'msedge', headless: true });
  try {
    const page = await browser.newPage();
    page.on('pageerror', error => { throw error; });
    await page.goto(BASE);
    await page.waitForFunction(() => document.getElementById('auth-screen')?.style.display === 'flex', {}, { timeout: 120000 });
    const result = await page.evaluate(async ({ base }) => {
      const arrayAt = (value, key, route) => { if (!value || !Array.isArray(value[key])) throw new Error(`${route} missing array ${key}: ${JSON.stringify(value).slice(0, 400)}`); return value[key]; };
      const call = async (route, options = {}) => {
        const response = await fetch(base + route, options);
        const bodyText = await response.text();
        let body;
        try { body = JSON.parse(bodyText); }
        catch { throw new Error(`${route} returned non-JSON HTTP ${response.status}: ${bodyText.slice(0, 240)}`); }
        if (!response.ok) throw new Error(`${route} returned HTTP ${response.status}: ${JSON.stringify(body).slice(0, 400)}`);
        return body;
      };
      const clock = await call('/server-time');
      const login = await call('/login', { method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ username: 'PlatformAdmin', password: 'Edgeforce@' + String(clock.time).split(':').slice(0,2).map(x => x.padStart(2, '0')).join('').split('').reverse().join(''), expected_role: 'admin' }) });
      if (!login.success || login.role !== 'superadmin' || !login.token) throw new Error('PlatformAdmin developer-time login failed');
      const headers = { Authorization: `Bearer ${login.token}` };
      const [tools, spares, docs, images, videos] = await Promise.all([
        call('/library/tools?limit=1', {headers}), call('/library/spares?limit=1', {headers}),
        call('/documents', {headers}), call('/reference/gallery/images', {headers}),
        call('/reference/gallery/videos', {headers})
      ]);
      const docsRows = arrayAt(docs, 'files', '/documents');
      const imageRows = arrayAt(images, 'images', '/reference/gallery/images');
      const videoRows = arrayAt(videos, 'videos', '/reference/gallery/videos');
      const counts = {
        tools: tools.total, spares: spares.total, documents: docsRows.length,
        documentsDefault: docsRows.filter(item => item?._provenance?.source === 'default' || item?.provenance?.source === 'default').length,
        images: imageRows.length, imagesDefault: imageRows.filter(item => item?._provenance?.source === 'default' || item?.provenance?.source === 'default').length,
        videos: videoRows.length, videosDefault: videoRows.filter(item => item?._provenance?.source === 'default' || item?.provenance?.source === 'default').length
      };
      const ranges = [];
      for (const video of videoRows) {
        if (!video?.url) throw new Error(`Video row has no URL: ${JSON.stringify(video).slice(0, 250)}`);
        const response = await fetch(new URL(video.url, base), { headers: { ...headers, Range: 'bytes=0-1023' } });
        const contentRange = response.headers.get('content-range') || '';
        const totalSize = Number(contentRange.split('/')[1]);
        const buffer = await response.arrayBuffer();
        ranges.push({ name: video.name, url: video.url, status: response.status, rangeBytes: buffer.byteLength, totalSize, contentRange });
      }
      return { counts, ranges, videoRows, token: login.token };
    }, {base: BASE});
    const root = path.resolve(__dirname, '..');
    const processed = path.join(root, 'data', 'Processed_Dataset');
    assert.ok(fs.existsSync(processed), `Missing ${processed}`);
    const processedCount = fs.readdirSync(processed, { recursive: true, withFileTypes: true }).filter(entry => entry.isFile()).length;
    assert.deepEqual(result.counts, {tools:55, spares:215, documents:22, documentsDefault:22,
      images:3976, imagesDefault:3976, videos:3, videosDefault:3}, 'Default catalogue counts/provenance mismatch');
    assert.equal(processedCount, 5374, 'Processed_Dataset file count mismatch');
    assert.equal(result.ranges.length, 3);
    for (const range of result.ranges) {
      assert.equal(range.status, 206, `${range.name}: Range HTTP status`);
      assert.equal(range.rangeBytes, 1024, `${range.name}: returned range length`);
      assert.ok(Number.isSafeInteger(range.totalSize) && range.totalSize > 1024, `${range.name}: invalid total size ${range.contentRange}`);
    }
    const playPage = page;
    const mediaEvents=[]; playPage.on('requestfailed', r => mediaEvents.push({kind:'requestfailed',url:r.url(),error:r.failure()?.errorText})); playPage.on('response', r => { if (r.url().includes('/static/procedure-videos/')) mediaEvents.push({kind:'response',status:r.status(),url:r.url(),range:r.request().headers()['range']||null,contentRange:r.headers()['content-range']||null}); }); playPage.on('console', m => { if (m.type()==='error') mediaEvents.push({kind:'console',text:m.text()}); });
    await playPage.evaluate(url => {
      const video = document.createElement('video'); video.id = 'default-play-check';
      video.controls = true; video.autoplay = true; video.muted = true; video.playsInline = true;
      Object.assign(video.style, {position:'fixed', inset:'10px', width:'900px', height:'500px', zIndex:'999999', background:'#000'});
      video.src = url; document.body.appendChild(video);
    }, new URL(result.videoRows[0].url, BASE).href);
    await playPage.waitForTimeout(12000);
    const playState = await playPage.locator('#default-play-check').evaluate(video => ({readyState:video.readyState,networkState:video.networkState,paused:video.paused,width:video.videoWidth,height:video.videoHeight,currentTime:video.currentTime,duration:video.duration,error:video.error&&{code:video.error.code,message:video.error.message},buffered:video.buffered.length?video.buffered.end(video.buffered.length-1):0}));
    const screenshot = path.join(require('node:os').tmpdir(), 'navika-default-video-play.png');
    await playPage.screenshot({path:screenshot});
    const logoutStatus = await page.evaluate(async token => (await fetch('/logout', {method:'POST', headers:{Authorization:`Bearer ${token}`} })).status, result.token);
    assert.equal(logoutStatus, 200, 'PlatformAdmin probe session was not closed');
    console.log(JSON.stringify({counts:result.counts, processedDatasetFiles:processedCount, ranges:result.ranges, playState, mediaEvents, screenshot, logoutStatus}, null, 2));
    assert.ok(playState.readyState >= 2 && playState.width > 0 && playState.height > 0 && playState.currentTime > 0, `Video did not play: ${JSON.stringify(playState)}`);
  } finally { await browser.close(); }
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
