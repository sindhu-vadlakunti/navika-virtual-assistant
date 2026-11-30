/* Logout ordering/failure regression against the disposable Phase 1 fixture. */
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const BASE = process.env.NAVIKA_PREVIEW_URL;

async function main() {
  assert.ok(BASE);
  assert.equal((await (await fetch(BASE + '/health')).json()).phase1_disposable, true);
  const browser = await chromium.launch({ channel: process.env.NAVIKA_BROWSER || 'msedge', headless: true });
  let passed = 0;
  try {
    for (const mode of ['ordered', 'network', 'server', 'recording', 'expired']) {
      const context = await browser.newContext();
      const page = await context.newPage();
      await page.goto(BASE);
      await page.waitForFunction(() => document.getElementById('auth-screen').style.display === 'flex');
      await page.evaluate(async () => {
        const response = await fetch('/login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username: 'operator', password: 'browser-test-password' }) });
        const login = await response.json();
        if (!login.success) throw new Error('Fixture login failed');
        currentUser = { username: 'operator', ...login };
        showScreen('documents');
      });
      assert.ok((await context.cookies()).some(c => c.name === 'navika_media_session' && c.httpOnly));
      const calls = [];
      let releaseStop;
      let stopReached;
      const reached = new Promise(resolve => { stopReached = resolve; });
      const release = new Promise(resolve => { releaseStop = resolve; });
      if (mode === 'ordered' || mode === 'recording') {
        await page.evaluate(() => { questCastRecording = { id: 'fixture-recording', startedAt: Date.now() }; });
        await page.route('**/quest/stop-recording', async route => {
          calls.push('stop'); stopReached();
          assert.ok(route.request().headers().authorization?.startsWith('Bearer '));
          if (mode === 'ordered') await release;
          calls.push('stop-response');
          await route.fulfill({ status: mode === 'recording' ? 500 : 200,
            contentType: 'application/json', body: '{}' });
        });
      }
      await page.route('**/logout', async route => {
        calls.push('logout');
        if (mode === 'network') return route.abort('failed');
        if (mode === 'server') return route.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
        return route.continue();
      });
      if (mode === 'expired') {
        await page.evaluate(async () => fetch('/logout', { method: 'POST', headers: authHeaders() }));
        calls.length = 0;
      }
      await page.evaluate(() => { window.logoutResult = logout(); });
      if (mode === 'ordered') {
        await reached;
        assert.deepEqual(calls, ['stop'], 'No revocation while recording shutdown is pending');
        releaseStop();
      }
      const success = await page.evaluate(() => window.logoutResult);
      assert.equal(success, mode === 'ordered' || mode === 'expired');
      assert.equal(await page.locator('#auth-screen').isVisible(), true);
      assert.equal(await page.locator('#documents-screen').isVisible(), false);
      if (success) {
        if (mode === 'ordered') assert.deepEqual(calls, ['stop', 'stop-response', 'logout']);
        assert.equal(await page.evaluate(() => currentUser), null);
        assert.ok(!(await context.cookies()).some(c => c.name === 'navika_media_session'));
        assert.equal(await page.evaluate(async () => (await fetch('/quest/recordings/sample/file')).status), 401);
      } else {
        assert.equal(await page.evaluate(() => Boolean(currentUser) && loginForm.inert), true);
        assert.match(await page.locator('#login-error').textContent(), /not confirmed/i);
        assert.equal(await page.locator('#logout-retry-btn').isVisible(), true);
        if (mode === 'recording') assert.ok(!calls.includes('logout'));
        await page.evaluate(() => showScreen('documents'));
        assert.equal(await page.locator('#documents-screen').isVisible(), false);
        await page.unroute('**/logout');
        await page.unroute('**/quest/stop-recording');
        await page.route('**/quest/stop-recording', route => route.fulfill({ contentType: 'application/json', body: '{}' }));
        await page.click('#logout-retry-btn');
        await page.waitForFunction(() => currentUser === null && !logoutUnconfirmed);
        assert.ok(!(await context.cookies()).some(c => c.name === 'navika_media_session'));
      }
      await context.close();
      passed++;
    }
    console.log(`PASS logout: ${passed} scenarios; ordered recording shutdown, confirmed revocation, network/server/recording failure and retry, expired session, HttpOnly cookie removal`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
