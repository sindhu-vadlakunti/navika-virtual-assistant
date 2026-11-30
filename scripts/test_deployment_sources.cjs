/* Browser rendering acceptance with synthetic source fixtures; no live writes. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const base = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';

(async () => {
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/') return route.fulfill({contentType: 'text/html', body: fs.readFileSync(path.join(root, 'web/index.html'), 'utf8')});
    if (url.pathname === '/static/script.js') return route.fulfill({contentType:'application/javascript', body:fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '')});
    if (url.pathname.startsWith('/static/')) {
      const file = path.join(root, 'web', url.pathname.slice('/static/'.length));
      if (fs.existsSync(file) && fs.statSync(file).isFile()) return route.fulfill({path:file});
    }
    if (!url.pathname.startsWith('/static/')) return route.fulfill({json: {success:true, local_ship:null, categories:[], files:[], items:[], videos:[], tags:[], folders:[], settings:{}}});
    return route.continue();
  });
  try {
    await page.goto(base);
    await page.evaluate(() => {
      currentUser = {username:'browser-fixture', role:'user', token:'fixture', permissions:[]};
      loadingScreen.style.display = 'none';
      toolsDataCache = [
        {id:'d', name:'Default meter', category:'Meters'},
        {id:'l', name:'Local meter', category:'Meters', _provenance:{source:'local',ship_name:'Ship A'}},
        {id:'i', name:'Imported meter', category:'Meters', imported:true, provenance:{source_ship_id:'ship-b',source_name:'Ship B'}}
      ];
      toolsCatalogMeta = {}; refDataLoaded.tools = true;
      openLibrarySection('tools-library'); renderTools();
    });
    assert.equal(await page.locator('.tools-card').count(), 3);
    assert.equal(await page.locator('.provenance-badge--default').count(), 1);
    assert.equal(await page.locator('.provenance-badge--local').count(), 1);
    assert.equal(await page.locator('.imported-badge').count(), 1);
    const source = page.getByRole('combobox', {name:'Tools source'});
    for (const value of ['default','local','imported','ship-b']) {
      await source.selectOption(value);
      assert.equal(await page.locator('.tools-card').count(), 1, value);
    }
    await source.selectOption('all');
    await page.locator('#tools-search').fill('Imported');
    await page.waitForTimeout(180);
    assert.equal(await page.locator('.tools-card').count(), 1);
    await page.locator('#tools-search').fill('');
    await page.waitForTimeout(180);
    for (const width of [1440,390]) {
      await page.setViewportSize({width,height:1000});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `${width}px overflow`);
    }
    assert.deepEqual(errors, []);
    console.log('PASS source badges, All/Default/Local/Imported/specific ship filters, debounced search, desktop/mobile overflow, no page errors');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
