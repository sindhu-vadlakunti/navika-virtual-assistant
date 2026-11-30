/* Real browser scroll regression checks with fixture APIs; no user data is written. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const output = path.join(os.tmpdir(), 'navika-assistant-scroll-qa');
const messages = Array.from({ length:12 }, (_, i) => ({
  id:`message-${i}`, role:i % 2 ? 'assistant' : 'user', status:'complete',
  content:i % 2 ? Array(12).fill('Inspect the equipment and follow the approved technical reference.').join('\n') : `Technical question ${i / 2 + 1}`,
  timestamp:'2026-10-09T03:00:00Z', metadata:{}
}));

async function main() {
  fs.mkdirSync(output, { recursive:true });
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (url.pathname === '/' || url.pathname.startsWith('/static/')) return route.continue();
    const body = url.pathname === '/assistant/conversations/scroll-fixture'
      ? { id:'scroll-fixture', title:'Scroll verification', messages }
      : url.pathname === '/assistant/conversations' ? { conversations:[] } : { success:true };
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(body) });
  });
  const geometry = () => page.evaluate(() => {
    const composer = document.querySelector('.assistant-composer').getBoundingClientRect();
    const last = document.querySelector('#chat-log .msg:last-child')?.getBoundingClientRect();
    return { y:scrollY, max:document.documentElement.scrollHeight - innerHeight,
      width:document.documentElement.scrollWidth, logY:chatLog.scrollTop,
      overflow:getComputedStyle(chatLog).overflowY,
      composer:{ top:composer.top, bottom:composer.bottom, left:composer.left, right:composer.right },
      lastBottom:last?.bottom, headerTop:document.querySelector('.assistant-page-header').getBoundingClientRect().top,
      viewportHeight:innerHeight };
  });
  try {
    await page.goto(process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030');
    await page.evaluate(async () => {
      currentUser = { username:'scroll-fixture', role:'superadmin', token:'fixture-only' };
      loadingScreen.style.display = 'none';
      showScreen('app');
      await initializeAssistantHistory();
    });
    for (const [width,height] of [[1920,1080],[1366,768],[1280,720],[900,768],[390,844]]) {
      await page.setViewportSize({ width,height });
      await page.evaluate(() => openSavedConversation('scroll-fixture'));
      await page.waitForFunction(() => scrollY > 100 && Math.abs(scrollY - (document.documentElement.scrollHeight - innerHeight)) < 3);
      await page.evaluate(() => Promise.all(document.getAnimations().filter(a => a.effect?.target?.matches('#chat-log .msg')).map(a => a.finished)));
      let layout = await geometry();
      assert.equal(layout.overflow, 'visible');
      assert.equal(layout.logY, 0, 'No nested chat scroll');
      assert.ok(layout.width <= width, 'No horizontal overflow');
      assert.ok(layout.lastBottom < layout.composer.top, 'Final reply stays above input');
      assert.ok(layout.composer.left >= 0 && layout.composer.right <= width, 'Input fits viewport');
      assert.ok(layout.composer.bottom <= layout.viewportHeight, 'Input stays inside the viewport');
      assert.ok(Math.abs(layout.headerTop) < 1, 'Header stays pinned while the conversation scrolls');
      await page.screenshot({ path:path.join(output, `${width}x${height}-bottom.png`) });
      await page.evaluate(() => scrollTo({ top:0, behavior:'instant' }));
      const before = await geometry();
      // Wheel in the page margin, outside the centered chat column.
      await page.mouse.move(width - 8, height / 2);
      await page.mouse.wheel(0, 550);
      await page.waitForFunction(() => scrollY > 100);
      layout = await geometry();
      assert.equal(layout.logY, 0);
      assert.ok(Math.abs(layout.composer.top - before.composer.top) < 1, `Input remains anchored: ${JSON.stringify({before,layout})}`);
      await page.screenshot({ path:path.join(output, `${width}x${height}-scroll.png`) });
      await page.locator('#assistant-voice-toggle').click();
      await page.waitForFunction(() => !document.getElementById('assistant-voice-settings').hidden);
      await page.waitForFunction(() => parseFloat(app.style.getPropertyValue('--assistant-composer-height')) === document.querySelector('.assistant-composer').offsetHeight);
      await page.evaluate(() => scrollAssistantToBottom());
      await page.waitForFunction(() => Math.abs(scrollY - (document.documentElement.scrollHeight - innerHeight)) < 3);
      layout = await geometry();
      assert.ok(layout.lastBottom < layout.composer.top, `Expanded microphone controls do not cover reply: ${JSON.stringify(layout)}`);
      await page.locator('#assistant-voice-toggle').click();
      await page.evaluate(() => {
        addUserMessage('Another question');
        addBotMessage({ response:'Latest reply remains accessible.', saved_history:true });
      });
      await page.waitForFunction(() => Math.abs(scrollY - (document.documentElement.scrollHeight - innerHeight)) < 3);
      layout = await geometry();
      assert.ok(layout.lastBottom < layout.composer.top, 'New replies scroll into view above input');
      await page.evaluate(() => { openAssistantHistory(); });
      assert.equal(await page.locator('#assistant-history-drawer').evaluate(el => el.open), true);
      await page.keyboard.press('Escape');
      await page.evaluate(() => { clearUserScopedClientState({ clearCaches:false }); scrollTo(0,0); });
      assert.equal(await page.locator('#assistant-welcome').isVisible(), true);
      if (width === 1366) await page.screenshot({ path:path.join(output, '1366x768-welcome.png'), fullPage:true });
      await page.evaluate(() => showHub());
      assert.equal(await page.locator('.assistant-composer').isVisible(), false);
      await page.evaluate(() => showScreen('app'));
      console.log(`PASS ${width}x${height}: document scroll, pinned header, anchored input, history, new replies, voice controls`);
    }
    assert.deepEqual(errors, []);
    console.log(`Screenshots: ${output}`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
