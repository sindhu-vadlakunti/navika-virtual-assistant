/* Requires the disposable server from backend/test_phase1_security.py.
   Refuses to run against an ordinary NAVIKA installation. */
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const BASE = process.env.NAVIKA_PREVIEW_URL;

async function main() {
  assert.ok(BASE, 'Set NAVIKA_PREVIEW_URL to the disposable server URL');
  const health = await (await fetch(BASE + '/health')).json();
  assert.equal(health.phase1_disposable, true, 'Refusing non-disposable storage');
  const browser = await chromium.launch({ channel: process.env.NAVIKA_BROWSER || 'msedge', headless: true });
  try {
    const page = await browser.newPage();
    const operationalRequests = [];
    page.on('request', request => {
      if (/\/(quest\/viewer|usb\/bridge\/status|maintenance\/schedule|reference\/tools)/.test(request.url())) {
        operationalRequests.push(request.url());
      }
    });
    await page.goto(BASE);
    await page.waitForFunction(() => document.getElementById('auth-screen').style.display === 'flex');
    assert.deepEqual(operationalRequests, [], 'No operational polling/iframe before login');
    assert.equal(await page.evaluate(async () => (await fetch('/quest/recordings/sample/file')).status), 401);
    assert.equal(await page.evaluate(async () => {
      const response = await fetch('/login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: 'operator', password: 'browser-test-password' }) });
      window.phase1Login = await response.json();
      return window.phase1Login.success;
    }), true);
    assert.equal(await page.evaluate(() => document.cookie.includes('navika_media_session')), false);
    const range = await page.evaluate(async () => {
      const response = await fetch('/quest/recordings/sample/file', { headers: { Range: 'bytes=0-15' } });
      return { status: response.status, bytes: (await response.arrayBuffer()).byteLength };
    });
    assert.deepEqual(range, { status: 206, bytes: 16 });
    await page.evaluate(() => {
      const video = document.createElement('video');
      video.id = 'phase1-video'; video.muted = true; video.autoplay = true;
      video.src = '/quest/recordings/sample/file'; document.body.append(video);
      video.play().catch(() => {});
    });
    await page.waitForFunction(() => document.getElementById('phase1-video').currentTime > .25);
    await page.evaluate(() => {
      currentUser = { username: 'operator', ...window.phase1Login };
      showScreen('documents'); openDocuments();
    });
    await page.getByText('Browser document', { exact: true }).first().waitFor();
    await page.evaluate(async () => fetch('/logout', { method: 'POST',
      headers: { Authorization: 'Bearer ' + window.phase1Login.token } }));
    assert.equal(await page.evaluate(async () =>
      (await fetch('/quest/recordings/sample/file', { cache: 'no-store' })).status), 401);
    console.log('PASS Phase 1 browser: deferred polling, real login, HttpOnly media cookie, range requests, advancing MP4, Documents, logout revocation');
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
