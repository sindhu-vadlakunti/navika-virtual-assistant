/* Browser checks of the sign-in screen against the running server (real boot,
   real /login and /server-time). Wrong-password logins go to the real server
   for both roles; the one successful login is answered by a fixture, since
   the test has no real password. Set NAVIKA_SHOTS=<dir> to save screenshots. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const SHOTS = process.env.NAVIKA_SHOTS || '';
// Other screens' media that is not in this checkout; unrelated to sign-in.
const KNOWN_MISSING = /navika-human-v1\.png|navika-news-original\.mp4/;

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const context = await browser.newContext({ viewport:{ width:1440, height:900 } });
  await context.addInitScript(() => localStorage.setItem('navika_remembered_username', 'stale-user'));
  const page = await context.newPage();
  const errors = [];
  const expiredLogouts = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('response', r => {
    // The successful-login fixture deliberately has no server session/token.
    if (r.url() === BASE + '/logout' && r.status() === 401) return expiredLogouts.push(r.status());
    if (r.status() >= 400 && !KNOWN_MISSING.test(r.url()) && !r.url().endsWith('/login')) errors.push(`${r.status()} ${r.url()}`);
  });
  const logins = [];
  let fixtureLogin = false;
  await page.route('**/login', async route => {
    logins.push(JSON.parse(route.request().postData()));
    await new Promise(r => setTimeout(r, 400)); // long enough to see the loading state
    if (!fixtureLogin) return route.continue();
    return route.fulfill({ contentType:'application/json', body:JSON.stringify({ success:true, role:'user', token:null, permissions:[] }) });
  });
  const shot = async name => { if (SHOTS) { await page.waitForTimeout(300); await page.screenshot({ path:path.join(SHOTS, `login-${name}.png`) }); } };
  const shown = () => page.waitForFunction(() => document.getElementById('auth-screen').style.display === 'flex', null, { timeout:120000 });
  const msg = () => page.locator('#login-error').textContent();
  try {
    await page.goto(BASE);
    await shown();
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(700); // card rise animation

    // ---- Content, order and focus on load.
    assert.equal(await page.evaluate(() => document.activeElement.id), 'login-username', 'Username focused on load');
    assert.equal(await page.inputValue('#login-username'), '', 'Old saved username is cleared on load');
    assert.equal(await page.evaluate(() => localStorage.getItem('navika_remembered_username')), null);
    assert.equal(await page.locator('#login-remember, #login-forgot').count(), 0);
    assert.doesNotMatch(await page.locator('#auth-screen').innerText(), /PlatformAdmin|superadmin|Ship Super Admin|Platform Super Admin/i);
    assert.equal(await page.locator('#login-title').textContent(), 'NAVIKA');
    assert.equal(await page.locator('.login-brand p').textContent(), '3D ASR Radar Virtual Assistant');
    assert.match(await page.locator('.login-logo img').getAttribute('src'), /NavikaLogo|branding/);
    assert.equal(await page.locator('#auth-role-toggle').getAttribute('role'), 'tablist');
    assert.equal(await page.locator('#auth-role-desc').textContent(), 'Access the radar maintenance assistant');
    assert.equal(await page.getAttribute('#login-username', 'autocomplete'), 'username');
    assert.equal(await page.getAttribute('#login-password', 'autocomplete'), 'current-password');
    assert.equal(await page.getAttribute('#login-error', 'role'), 'alert');
    assert.match(await page.locator('.login-foot').textContent(), /Restricted access\. Authorized Indian Navy personnel only\./);
    assert.equal(await page.locator('.login-need').textContent(), 'Need access? Contact your administrator.');
    assert.equal(await page.getAttribute('#login-username', 'placeholder'), 'Username');
    assert.equal(await page.locator('label[for="login-username"]').textContent(), 'Username', 'Label kept for screen readers');
    assert.equal(await page.locator('#login-btn-label').textContent(), 'Login');
    const serverClock = await page.evaluate(async () => (await (await fetch('/server-time')).json()));
    const serverTime = serverClock.time;
    assert.match(serverTime, /^\d{2}:\d{2}:\d{2}$/);
    if (serverClock.date) {
      assert.match(serverClock.date, /^[A-Z][a-z]+day, \d{1,2} [A-Z][a-z]+ \d{4}$/);
      await page.waitForFunction(d => document.getElementById('auth-server-date').textContent === d, serverClock.date);
    }
    await page.waitForFunction(() => /^\d{2}:\d{2}:\d{2}$/.test(document.getElementById('auth-server-clock').textContent));
    const clock = await page.locator('#auth-server-clock').evaluate(el => { const s = getComputedStyle(el); return { bg:s.backgroundColor, border:s.borderTopWidth, anim:s.animationName, nums:s.fontVariantNumeric }; });
    assert.deepEqual(clock, { bg:'rgba(0, 0, 0, 0)', border:'0px', anim:'none', nums:'tabular-nums' }, 'Plain clock');
    assert.equal(await page.locator('.login-tag--top').isVisible(), true);
    // Background video: muted, looping, actually playing, and faded in over the photo.
    await page.waitForFunction(() => { const v = document.getElementById('login-video'); return !v.paused && v.currentTime > 0.5; }, null, { timeout:30000 });
    assert.deepEqual(await page.$eval('#login-video', v => ({ muted:v.muted, loop:v.loop, src:new URL(v.currentSrc).pathname, playing:v.parentElement.classList.contains('is-playing') })),
      { muted:true, loop:true, src:'/static/assets/Login_Background.mp4', playing:true });
    await page.waitForTimeout(900); // fade-in
    assert.equal(await page.$eval('.login-video', v => getComputedStyle(v).opacity), '1');
    await shot('1440');

    // ---- Roles: tabs, hint, arrow keys.
    await page.click('#role-admin-btn');
    assert.equal(await page.getAttribute('#role-admin-btn', 'aria-selected'), 'true');
    assert.equal(await page.getAttribute('#role-user-btn', 'aria-selected'), 'false');
    assert.equal(await page.locator('#auth-role-desc').textContent(), 'Access the radar maintenance assistant');
    assert.equal(await page.locator('#login-btn-label').textContent(), 'Login');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'login-username');
    await page.focus('#role-admin-btn');
    await page.keyboard.press('ArrowLeft');
    assert.equal(await page.getAttribute('#role-user-btn', 'aria-selected'), 'true');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'role-user-btn');

    // ---- Empty fields, show/hide and Caps Lock.
    assert.equal(await page.locator('#login-btn-label').textContent(), 'Login');
    await page.click('#login-btn');
    assert.equal(await page.locator('#login-username-msg').textContent(), 'Enter your username.');
    assert.equal(await page.locator('#login-password-msg').textContent(), 'Enter your password.', 'Both empty fields are marked');
    assert.equal(await page.locator('#login-username-wrap').evaluate(el => el.classList.contains('is-bad')), true);
    assert.equal(await page.evaluate(() => document.activeElement.id), 'login-username');
    await page.fill('#login-username', 'nobody-here');
    assert.equal(await page.locator('#login-username-msg').textContent(), '', 'Typing clears the field message');
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#login-password-msg').textContent(), 'Enter your password.');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'login-password');
    await shot('1440-error');
    await page.fill('#login-password', 'secret');
    await page.click('#login-password-toggle');
    assert.equal(await page.getAttribute('#login-password', 'type'), 'text');
    assert.equal(await page.getAttribute('#login-password-toggle', 'aria-pressed'), 'true');
    await page.click('#login-password-toggle');
    assert.equal(await page.getAttribute('#login-password', 'type'), 'password');
    // Headless browsers do not report the real Caps Lock key, so send the key events it would.
    const caps = on => page.$eval('#login-password', (el, on) => el.dispatchEvent(new KeyboardEvent('keyup', { key:'a', modifierCapsLock:on, bubbles:true })), on);
    await caps(true);
    assert.equal(await page.locator('#login-password-msg').textContent(), 'Caps Lock is on.', 'Caps Lock warning');
    assert.equal(await page.locator('#login-password-msg').evaluate(el => el.classList.contains('is-warn')), true);
    await caps(false);
    assert.equal(await page.locator('#login-password-msg').textContent(), '');

    // ---- Wrong password, real server, both roles: message, button back, role sent.
    for (const role of ['user', 'admin']) {
      await page.click(`#role-${role}-btn`);
      await page.fill('#login-username', 'nobody-here');
      await page.fill('#login-password', 'definitely-wrong');
      await page.keyboard.press('Enter');
      await page.waitForFunction(() => document.getElementById('login-btn').disabled);
      assert.equal(await page.locator('#login-btn-label').textContent(), 'Signing in');
      assert.equal(await page.locator('.login-spinner').isVisible(), true, 'Spinner while signing in');
      if (role === 'user') await shot('1440-loading');
      await page.waitForFunction(() => !document.getElementById('login-btn').disabled);
      assert.ok((await msg()).length > 0, `${role}: failure message`);
      assert.equal(await page.locator('#login-btn-label').textContent(), 'Login');
      assert.equal(await page.inputValue('#login-password'), '', 'Password cleared after a failed login');
      assert.equal(await page.evaluate(() => document.getElementById('auth-screen').style.display), 'flex');
      assert.deepEqual(logins.at(-1), { username:'nobody-here', password:'definitely-wrong', expected_role:role });
    }
    console.log(`real server says: "${await msg()}"`);

    // ---- Successful sign-in (fixture): username is never persisted.
    fixtureLogin = true;
    await page.click('#role-user-btn');
    await page.fill('#login-username', 'technician1');
    await page.fill('#login-password', 'right-password');
    await page.click('#login-btn');
    await page.waitForFunction(() => document.getElementById('auth-screen').style.display === 'none');
    assert.equal(await page.$eval('#login-video', v => v.paused), true, 'Video pauses once signed in');
    assert.equal(await page.evaluate(() => localStorage.getItem('navika_remembered_username')), null);
    assert.ok(!JSON.stringify(await page.evaluate(() => localStorage)).includes('right-password'), 'The password is never stored');
    await page.evaluate(() => logout());
    await shown();
    assert.equal(await page.inputValue('#login-username'), '');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'login-username', 'Username focused after sign-out');
    fixtureLogin = false;
    assert.deepEqual(expiredLogouts, [401], 'Tokenless UI fixture confirms expired-session logout');

    // ---- Layout: card on screen, no sideways scroll, corner labels hidden below 640px.
    for (const [w, h] of [[1920, 1080], [1000, 800], [390, 844], [360, 740]]) {
      await page.setViewportSize({ width:w, height:h });
      await page.waitForTimeout(300);
      const layout = await page.evaluate(() => {
        const screen = document.getElementById('auth-screen');
        const card = document.querySelector('.login-card').getBoundingClientRect();
        return { overflow:screen.scrollWidth > screen.clientWidth || document.documentElement.scrollWidth > innerWidth, left:card.left, right:card.right };
      });
      assert.equal(layout.overflow, false, `${w}px: no sideways scroll`);
      assert.ok(layout.left >= 0 && layout.right <= w, `${w}px: card fits`);
      assert.equal(await page.locator('.login-tag--top').isVisible(), w >= 640, `${w}px: corner labels`);
      await shot(String(w));
    }

    // ---- Reduced motion: no sweep, rise or shake.
    await page.emulateMedia({ reducedMotion:'reduce' });
    assert.equal(await page.$eval('.login-card', el => getComputedStyle(el).animationName), 'none');
    await page.waitForTimeout(200);
    assert.deepEqual(await page.$eval('#login-video', v => ({ paused:v.paused, opacity:getComputedStyle(v).opacity })), { paused:true, opacity:'1' }, 'A still frame instead of the moving video');

    assert.deepEqual(errors, []);
    console.log('PASS login: content + order, focus on load, plain server clock, role tabs + hint + arrow keys, empty-field errors, show/hide, no remembered username or password reset controls, stale username cleared, wrong password on the real server (user + admin) with loading state, 1920/1440/1000/390/360, reduced motion');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
