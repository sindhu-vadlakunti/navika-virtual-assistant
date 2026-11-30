/* Browser checks of the Tools & equipment page against the real tool list
   (/reference/tools, read-only). Set NAVIKA_SHOTS=<dir> to save screenshots. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const SHOTS = process.env.NAVIKA_SHOTS || '';

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/static/script.js*', route => route.fulfill({ contentType:'application/javascript', body:script }));
  const shot = async name => { if (SHOTS) { await page.waitForTimeout(300); await page.screenshot({ path:path.join(SHOTS, `tools-${name}.png`) }); } };
  try {
    await page.goto(BASE);
    const data = await page.evaluate(async () => (await (await fetch('/reference/tools')).json()).data);
    const tools = data.tools;
    assert.ok(tools.length >= 10, 'Real tool list loaded');
    await page.evaluate(() => {
      currentUser = { username:'ajay', role:'user', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      updateHeaderForUser?.();
      openLibrarySection('tools-library');
    });
    await page.waitForSelector('.tools-card');
    await page.evaluate(() => document.fonts.ready);

    // ---- Header, sidebar, every real tool and category with counts.
    assert.equal(await page.locator('#tools-library-screen .wp-top h1').textContent(), 'What you need for the job');
    assert.equal(await page.locator('#tools-library-screen .wp-eyebrow').first().textContent(), 'Tools & equipment');
    assert.equal(await page.locator('[data-library-screen="tools-library"]').getAttribute('aria-current'), 'page', 'Sidebar marks Tools & equipment');
    assert.equal(await page.locator('.tools-card').count(), tools.length);
    assert.equal(await page.locator('#tools-count').textContent(), `${tools.length} tools and equipment`);
    const categories = [...new Set(tools.map(t => t.category))];
    const chips = await page.locator('.tools-chip').allTextContents();
    assert.equal(chips[0], `All${tools.length}`);
    assert.deepEqual(chips.slice(1), categories.map(c => `${c}${tools.filter(t => t.category === c).length}`));
    assert.equal(await page.evaluate(() => [...document.querySelectorAll('.tools-chip')].every(c => c.getBoundingClientRect().right <= innerWidth)), true, 'Every category chip is visible on desktop');

    // ---- Card content: photo or icon, spec or "Not recorded", quantity.
    const first = tools[0];
    const card = page.locator('.tools-card').first();
    assert.equal(await card.locator('.tools-card-copy b').textContent(), first.name);
    assert.equal(await card.locator('.tools-cat').textContent(), first.category);
    assert.equal(await card.locator('.tools-qty > span').textContent(), first.quantity);
    const withPhoto = tools.filter(t => t.image_url).length;
    assert.equal(await page.locator('.tools-tile--photo img').count(), withPhoto, 'Real photos shown where they exist');
    assert.equal(await page.locator('.tools-tile:not(.tools-tile--photo) svg').count(), tools.length - withPhoto, 'Icon tile otherwise');
    assert.equal(await page.locator('.tools-nr').count(), tools.filter(t => !t.specification).length, '"Not recorded" when no specification');
    await page.waitForFunction(() => [...document.querySelectorAll('.tools-tile--photo img')].slice(0, 6).every(img => img.complete && img.naturalWidth > 0), null, { timeout:10000 });
    await shot('1440');

    // ---- Category chip, search with highlight, "/" shortcut, empty state.
    await page.click('[data-tools-category="Measurement"]');
    const measurement = tools.filter(t => t.category === 'Measurement');
    assert.equal(await page.locator('.tools-card').count(), measurement.length);
    assert.equal(await page.locator('#tools-count').textContent(), `${measurement.length} of ${tools.length} tools shown`);
    assert.equal(await page.locator('[data-tools-category="Measurement"]').getAttribute('aria-pressed'), 'true');
    await page.click('[data-tools-category="All"]');
    await page.locator('body').click({ position:{ x:5, y:5 } });
    await page.keyboard.press('/');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'tools-search');
    await page.keyboard.type('multimeter');
    const matches = tools.filter(t => `${t.name} ${t.usage} ${t.specification} ${t.category}`.toLowerCase().includes('multimeter'));
    assert.equal(await page.locator('.tools-card').count(), matches.length);
    assert.equal((await page.locator('.tools-card mark').first().textContent()).toLowerCase(), 'multimeter');
    await page.fill('#tools-search', 'zzzz');
    assert.equal(await page.locator('#tools-empty').isVisible(), true);
    await shot('empty');
    await page.click('#tools-clear');
    assert.equal(await page.locator('.tools-card').count(), tools.length);
    assert.equal(await page.inputValue('#tools-search'), '');

    // ---- Choosing a card opens nothing: the cards are information only.
    await page.locator('.tools-card').nth(1).click();
    await page.waitForTimeout(300);
    assert.equal(await page.locator('#tool-detail-overlay').isHidden(), true, 'No popup when a tool is chosen');
    assert.equal(await page.locator('.tools-card button, button.tools-card').count(), 0);

    // ---- The manual's source and notes.
    assert.match(await page.locator('#tools-source').textContent(), new RegExp(data.document_number.replace(/[()]/g, '\\$&')));
    assert.equal(await page.locator('#tools-notes-list li').count(), data.notes.length);

    // ---- Layout at 1920 / 1366 / 1000 / 390: no sideways overflow.
    for (const [w, h, cols] of [[1920, 1080, 4], [1366, 768, 2], [1000, 800, 1], [390, 844, 1]]) {
      await page.setViewportSize({ width:w, height:h });
      await page.waitForTimeout(300);
      const layout = await page.evaluate(() => {
        const s = document.getElementById('tools-library-screen');
        const cards = [...document.querySelectorAll('.tools-card')].slice(0, 6).map(c => c.offsetTop); // offsetTop ignores the hover lift
        return { overflow:s.scrollWidth > s.clientWidth, firstRow:cards.filter(t => t === cards[0]).length };
      });
      assert.equal(layout.overflow, false, `${w}px: no sideways overflow`);
      assert.equal(layout.firstRow, cols, `${w}px: ${cols} card(s) per row`);
      await shot(String(w));
    }
    assert.equal(await page.locator('#sidebar-toggle').isVisible(), true, 'Menu button on a phone');

    assert.deepEqual(errors, []);
    console.log(`PASS tools & equipment: ${tools.length} real tools, ${categories.length} category chips with counts, photos/icons, Not recorded specs, filter + search highlight + / shortcut + empty state, no popup on cards, manual notes, 1920/1366/1000/390`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
