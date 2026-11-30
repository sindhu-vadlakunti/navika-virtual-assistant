/* Browser checks of the real Home markup, stylesheet and MP4s.
   All API calls use fixtures; no operational records or sessions are written.
   Run with PLAYWRIGHT_MODULE pointing to an installed Playwright package. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const base = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const output = process.env.NAVIKA_QA_DIR || path.join(os.tmpdir(), 'navika-command-center-qa-v4');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const viewports = [[1920,1080], [1600,900], [1440,900], [1366,768], [1280,720], [1024,768], [900,768], [768,1024], [390,844]];

async function main() {
  fs.mkdirSync(output, { recursive:true });
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage();
  const errors = [];
  const apiCalls = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (url.pathname === '/' || url.pathname.startsWith('/static/')) return route.continue();
    apiCalls.push({ method:route.request().method(), path:url.pathname });
    const body = url.pathname === '/assistant/conversations' ? { conversations:[] }
      : url.pathname === '/assistant/conversations/saved-ui' ? { id:'saved-ui', title:'Existing conversation', messages:[{ id:'prior-query', role:'user', content:'Previous question', status:'complete', timestamp:'2026-10-09T03:00:00Z' }] }
      : url.pathname === '/reference/gallery/videos' ? { videos:[] }
      : url.pathname === '/reference/gallery/photos' ? { photos:[] }
      : url.pathname === '/reference/gallery/video-tags' ? { tags:[] }
      : url.pathname === '/reference/safety' ? { precautions:[] }
      : url.pathname === '/reference/tools' ? { tools:[] }
      : { success:true };
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(body) });
  });
  try {
    await page.goto(base, { waitUntil:'domcontentloaded' });
    await page.waitForFunction(() => typeof showHub === 'function');
    await page.evaluate(() => {
      currentUser = { username:'ui-fixture', role:'superadmin', token:'fixture-only', permissions:[] };
      document.getElementById('loading-screen').style.display = 'none';
      updateHeaderForUser();
      showHub();
      startHomeIdle();
    });
    await page.waitForFunction(() => {
      const video = document.getElementById('home-navika-idle-video');
      return video.readyState >= 2 && video.currentTime > 0;
    }, { timeout:30000 });

    for (const [width,height] of viewports) {
      await page.setViewportSize({ width,height });
      await page.evaluate(() => { showHub(); setTechnicalLibraryFolder(false); });
      if (width <= 860) {
        await page.locator('#sidebar-toggle').click();
        assert.equal(await page.locator('#sidebar-toggle').getAttribute('aria-expanded'), 'true');
        assert.equal(await page.locator('#app-sidebar').getAttribute('aria-hidden'), 'false');
      }
      await page.locator('#technical-library-toggle').click();
      await page.waitForFunction(() => document.querySelector('#technical-library-toggle').getAttribute('aria-expanded') === 'true');
      await page.waitForFunction(() => new DOMMatrix(getComputedStyle(document.querySelector('.side-library-parent i')).transform).a < -.99);
      const layout = await page.evaluate(() => {
        const rect = selector => {
          const b = document.querySelector(selector).getBoundingClientRect();
          return { left:b.left,top:b.top,right:b.right,bottom:b.bottom,width:b.width,height:b.height };
        };
        const video = document.querySelector('#home-navika-idle-video');
        const style = getComputedStyle(video);
        return { visual:rect('.hub-navika-panel'), welcome:rect('.hub-welcome-panel'), header:rect('#hub-screen .panel-header'),
          prompt:rect('#home-prompt-input'), cta:rect('#home-start-chat-btn'), sidebar:rect('#app-sidebar'), heading:rect('.hub-welcome-panel h2'),
          screenScroll:document.querySelector('#hub-screen').scrollTop, grid:rect('.hub-overview-layout'),
          fit:style.objectFit, background:getComputedStyle(document.querySelector('#app-sidebar')).backgroundImage,
          videoWidth:video.videoWidth, videoHeight:video.videoHeight, documentWidth:document.documentElement.scrollWidth };
      });
      assert.equal(layout.fit, 'contain', 'The whole video must remain visible');
      assert.ok(layout.background.includes('linear-gradient'), 'Sidebar must use the requested blue gradient');
      assert.ok(layout.videoWidth > 0 && layout.videoHeight > 0, 'Real MP4 must decode');
      assert.ok(layout.documentWidth <= width, 'No horizontal document overflow');
      assert.ok(layout.header.top >= 0, 'Header must not clip at the top of the page');
      for (const name of ['visual','welcome','prompt','cta','header']) {
        assert.ok(layout[name].left >= 0 && layout[name].right <= width + 1, `${name} stays inside ${width}px viewport`);
      }
      if (width > 760) {
        assert.ok(layout.visual.right <= layout.welcome.left + 1, 'Video and prompt must not overlap');
        assert.ok(layout.cta.bottom <= height, 'Desktop CTA remains above the fold');
        assert.ok(layout.visual.top >= layout.header.bottom - 1, 'Video must not overlap header');
        assert.ok(layout.visual.bottom <= height, 'Full video stays above the fold');
      } else {
        assert.ok(layout.visual.bottom <= layout.welcome.top + 1, 'Stacked video and prompt must not overlap');
        assert.ok(layout.heading.top >= layout.visual.bottom, 'Heading must be visible below the video');
      }
      await page.locator('#technical-library-toggle').blur();
      await page.mouse.move(width - 5, height - 5);
      if (width !== 1366) {
        await page.evaluate(() => setTechnicalLibraryFolder(false));
        await page.waitForFunction(() => new DOMMatrix(getComputedStyle(document.querySelector('.side-library-parent i')).transform).a > .99);
      }
      await page.screenshot({ path:path.join(output, `${width}x${height}.png`), fullPage:true });
      if (width <= 860) {
        await page.locator('#sidebar-scrim').click({ position:{ x:width - 10,y:Math.round(height / 2) } });
        assert.equal(await page.locator('#sidebar-toggle').getAttribute('aria-expanded'), 'false');
        assert.equal(await page.locator('#app-sidebar').getAttribute('aria-hidden'), 'true');
      }
      if (width <= 760) {
        await page.locator('#home-start-chat-btn').evaluate(el => el.scrollIntoView({ block:'center' }));
        const contentWidth = await page.evaluate(() => document.getElementById('hub-screen').getBoundingClientRect().width);
        assert.equal(Math.round(contentWidth), width, 'Closed mobile drawer leaves the full content width available');
        await page.screenshot({ path:path.join(output, `${width}x${height}-prompt.png`) });
      }
      console.log(`PASS ${width}x${height}: full video, stable ${width > 760 ? 'desktop' : 'stacked'} layout`);
    }

    await page.setViewportSize({ width:1366,height:768 });
    await page.evaluate(() => setTechnicalLibraryFolder(false));
    assert.equal(await page.locator('#technical-library-links').isVisible(), false);
    assert.equal(await page.locator('#technical-library-links').evaluate(el => el.inert), true);
    await page.locator('#technical-library-toggle').focus();
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#technical-library-toggle').getAttribute('aria-expanded'), 'true');
    assert.equal(await page.locator('#technical-library-links').evaluate(el => el.inert), false);
    await page.locator('[data-library-screen="safety-library"]').click();
    assert.equal(await page.locator('#safety-library-screen').isVisible(), true);
    assert.equal(await page.locator('[data-library-screen="safety-library"]').getAttribute('aria-current'), 'page');
    await page.locator('[data-screen="hub"]').click();
    await page.locator('#technical-library-toggle').click();
    assert.equal(await page.locator('#technical-library-toggle').getAttribute('aria-expanded'), 'false');
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.dataset.screen), 'documents', 'Tab must skip collapsed children');

    // Quick-start buttons put a starting phrase in the box, focused, cursor at the end.
    for (const [label, phrase] of [['Report a fault', 'I want to report a fault: '], ['Maintenance steps', 'Show me the steps for '], ['Find a document', 'Find the technical document for ']]) {
      await page.locator('.home-quick-starts button', { hasText:label }).click();
      const state = await page.evaluate(() => { const input = document.getElementById('home-prompt-input'); return { value:input.value, focused:document.activeElement === input, start:input.selectionStart, end:input.selectionEnd }; });
      assert.deepEqual(state, { value:phrase, focused:true, start:phrase.length, end:phrase.length }, `${label} quick start`);
    }

    await page.locator('#home-prompt-input').fill('Check the radar cooling pressure.');
    await page.locator('#home-start-chat-btn').click();
    await page.waitForFunction(() => document.getElementById('question-input').value === 'Check the radar cooling pressure.');
    assert.equal(await page.locator('#app').isVisible(), true);
    assert.equal(await page.locator('#home-prompt-input').inputValue(), '');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'question-input');
    assert.ok(!apiCalls.some(call => call.method === 'POST'), 'Starting a conversation must not auto-send or write data');
    await page.locator('[data-screen="hub"]').click();
    await page.locator('#home-start-chat-btn').click();
    assert.equal(await page.locator('#app').isVisible(), true, 'Empty Home prompt still opens Assistant');

    await page.evaluate(() => {
      currentUser = { username:'saved-fixture', role:'superadmin', token:'fixture-only', permissions:[] };
      sessionStorage.setItem('navika_active_conversation:saved-fixture', 'saved-ui');
      showHub();
    });
    await page.locator('#home-prompt-input').fill('New draft after restoring history');
    await page.locator('#home-start-chat-btn').click();
    await page.waitForFunction(() => document.getElementById('question-input').value === 'New draft after restoring history');
    assert.equal(await page.locator('#assistant-conversation-title').textContent(), 'Existing conversation');
    assert.ok((await page.locator('#chat-log .msg.user').textContent()).startsWith('Previous question'));

    await page.evaluate(() => { showHub(); startHomeIntro(); });
    await page.waitForFunction(() => homeNavikaVideo.readyState >= 2 && homeNavikaVideo.currentTime > 0);
    await page.evaluate(() => homeNavikaVideo.dispatchEvent(new Event('ended')));
    await page.waitForFunction(() => homeVideoMode === 'idle' && homeNavikaIdleVideo.currentTime > 0);
    await page.locator('[data-screen="app"]').click();
    assert.equal(await page.locator('#home-navika-idle-video').evaluate(video => video.paused), true);

    await page.evaluate(() => {
      currentUser = { username:'reader-fixture', role:'user', token:'fixture-only', permissions:[] };
      updateHeaderForUser(); showHub();
    });
    assert.equal(await page.locator('.side-admin-navigation').isVisible(), false);
    await page.evaluate(() => showScreen('admin'));
    assert.equal(await page.locator('#admin-panel').isVisible(), false, 'Admin remains role gated');
    await page.evaluate(() => showScreen('superadmin'));
    assert.equal(await page.locator('#superadmin-panel').isVisible(), false, 'Super Admin remains role gated');
    await page.locator('#home-prompt-input').fill('Private draft');
    await page.evaluate(() => logout());
    assert.equal(await page.locator('#home-prompt-input').inputValue(), '', 'Logout clears Home drafts');
    assert.equal(await page.locator('#auth-screen').isVisible(), true);
    assert.deepEqual(errors, [], 'No browser JavaScript errors');
    console.log('PASS library keyboard/child navigation, draft handoff including saved history, empty action, MP4 handoff/pause, role gating, logout');
    console.log(`Screenshots: ${output}`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error);process.exitCode = 1; });
