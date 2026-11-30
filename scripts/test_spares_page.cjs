/* Browser checks of the Spares & requirements page. The real catalogue and
   consumption data come from the running server; the stock endpoints are
   fixtures with the server's rules (admin-only adjust, never below zero), so
   no real stock is changed. Set NAVIKA_SHOTS=<dir> to save screenshots. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const SHOTS = process.env.NAVIKA_SHOTS || '';

const REASONS = { add:['Received from store', 'Returned to stock', 'Other'], remove:['Used (not in a Logbook record)', 'Damaged or lost', 'Issued to another unit', 'Other'], set:['Stock-take count', 'Correction', 'Other'] };
const stock = { 'ONB-014':3, 'ONB-005':1, 'ONB-021':0, '104100002589':5 };
const movements = [
  { id:'m3', at:'2026-10-19T10:00:00', part_id:'ONB-005', part_name:'Digital Synthesizer Card', delta:-1, type:'logbook', reason:'Used in Logbook #7', note:'', logbook_ser:'07', by:'ajay', stock_after:1 },
  { id:'m2', at:'2026-10-17T09:00:00', part_id:'ONB-014', part_name:'Contactor', delta:-2, type:'logbook', reason:'Used in Logbook #6', note:'', logbook_ser:'06', by:'ajay', stock_after:3, warning:'Logbook record #06 records 2 used, but only 1 was in stock. Check the count.' },
  { id:'m1', at:'2026-10-15T08:00:00', part_id:'ONB-014', part_name:'Contactor', delta:5, type:'add', reason:'Received from store', note:'DN 4411', logbook_ser:null, by:'admin', stock_after:5 },
];
const calls = [];

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  let role = 'admin';
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    if (p === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (p === '/' || p.startsWith('/static/') || p.startsWith('/reference/') || url.host !== new URL(BASE).host) return route.continue();
    const json = (data, status = 200) => route.fulfill({ status, contentType:'application/json', body:JSON.stringify(data) });
    const body = route.request().postData() ? route.request().postDataJSON() : null;
    calls.push({ path:p, body });
    if (p === '/spares/stock') return json({ success:true, tracking_started:'2026-10-01T00:00:00', stock:{ ...stock }, last_change:{ 'ONB-005':'2026-10-19T10:00:00', 'ONB-014':'2026-10-17T09:00:00' }, movements, has_movements:movements.length > 0, reasons:REASONS, can_adjust:role === 'admin' });
    const history = p.match(/^\/spares\/stock\/(.+)\/history$/);
    if (history) return json({ success:true, movements:movements.filter(m => m.part_id === decodeURIComponent(history[1])) });
    const adjust = p.match(/^\/spares\/stock\/(.+)\/adjust$/);
    if (adjust) {
      if (role !== 'admin') return json({ detail:'Administrator access required' }, 403);
      const id = decodeURIComponent(adjust[1]), current = stock[id] || 0;
      const next = body.mode === 'add' ? current + body.quantity : body.mode === 'remove' ? current - body.quantity : body.quantity;
      if (next < 0) return json({ detail:`You cannot remove more than the stock on hand (${current}).` }, 400);
      stock[id] = next;
      movements.unshift({ id:`m${movements.length + 1}`, at:new Date().toISOString(), part_id:id, part_name:id, delta:next - current, type:body.mode, reason:body.reason, note:body.note, logbook_ser:null, by:'admin', stock_after:next });
      return json({ success:true, stock:next, movement:movements[0] });
    }
    return json({ success:true, message:'OK' });
  });
  const shot = async name => { if (SHOTS) { await page.waitForTimeout(300); await page.screenshot({ path:path.join(SHOTS, `spares-${name}.png`) }); } };
  const open = async (who) => {
    role = who;
    await page.evaluate(r => {
      currentUser = { username:r === 'admin' ? 'admin' : 'ajay', role:r, token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      updateHeaderForUser?.();
      sparesView = 'catalogue';
      showScreen('spares');
      openSpares();
    }, who);
    await page.waitForSelector('.spares-card');
    await page.waitForFunction(() => sparesStock.loaded);
  };
  const toast = () => page.locator('#page-toast').textContent();
  try {
    await page.goto(BASE);
    const catalogue = await page.evaluate(async () => (await (await fetch('/reference/spares')).json()).items);
    assert.ok(catalogue.length >= 200, 'Real catalogue loaded');
    await open('admin');

    // ---- Summary cards follow the status rule on real catalogue data.
    const expect = { in:0, low:0, out:0 };
    for (const item of catalogue) {
      const n = stock[item.id] || 0, req = Number(item.quantity);
      expect[n <= 0 ? 'out' : (Number.isFinite(req) && n < req ? 'low' : 'in')] += 1;
    }
    assert.deepEqual(await page.locator('#spares-kpis b').allTextContents(), [String(catalogue.length), String(expect.in), String(expect.low), String(expect.out)]);
    assert.equal(await page.locator('#spares-stock-notice').isHidden(), true, 'No "not counted" notice once stock has history');
    assert.equal(await page.locator('.spares-card').count(), 24, 'First page of 24 cards');
    assert.ok(await page.locator('#spares-catalogue-foot .spares-pager').isVisible(), 'Pager for 200+ parts');
    assert.equal(await page.locator('.wp-top h1').filter({ hasText:'Find the part you need' }).count(), 1);
    const onb14 = page.locator('.spares-card[data-spares-part="ONB-014"]');
    assert.match(await onb14.locator('.spares-stockbox').textContent(), /3in stock\s*In stock/);
    assert.equal(await onb14.locator('.spares-tile--electrical').count(), 1, 'Contactor gets the electrical tile');
    assert.equal(await page.locator('.spares-card[data-spares-part="ONB-005"] .spares-tile--board').count(), 1, 'Card gets the board tile');
    assert.equal(await page.locator('.spares-card[data-spares-part="ONB-021"] .wp-chip--red').textContent(), 'Out of stock');
    assert.equal(await page.locator('.spares-card [data-spares-adjust]').count(), 24, 'Administrators see Adjust stock on each card');
    await shot('1440-catalogue-admin');

    // ---- Filters work together: category, search, stock card, pages.
    const timing = await page.evaluate(() => { const t = performance.now(); for (let i = 0; i < 20; i++) renderSpares(); return (performance.now() - t) / 20; });
    assert.ok(timing < 50, `Catalogue renders quickly (${timing.toFixed(1)} ms)`);
    // Every page number is shown, with labelled Previous / Next and the range.
    const pages = Math.ceil(catalogue.length / 24);
    assert.equal(await page.locator('#spares-catalogue-foot .spares-page-numbers .spares-page').count(), pages, 'All page numbers shown');
    assert.equal(await page.locator('#spares-catalogue-foot .spares-page--nav').first().textContent(), '‹ Previous');
    assert.equal(await page.locator('#spares-catalogue-head p').textContent(), `Showing 1–24 of ${catalogue.length} parts`);
    await page.click(`#spares-catalogue-foot [aria-label="Page 2 of ${pages}"]`);
    assert.equal(await page.locator('#spares-catalogue-foot [aria-current="page"]').textContent(), '2');
    assert.equal(await page.locator('#spares-catalogue-head p').textContent(), `Showing 25–48 of ${catalogue.length} parts`);
    await page.click(`#spares-catalogue-foot [aria-label="Page ${pages} of ${pages}"]`);
    assert.equal(await page.locator('#spares-catalogue-foot [aria-label="Next page"]').isDisabled(), true);
    await page.selectOption('[data-spares-per-page="catalogue"]', '0');
    assert.equal(await page.locator('.spares-card').count(), catalogue.length, 'Per page: All');
    assert.equal(await page.locator('#spares-catalogue-foot .spares-pager').count(), 0);
    await page.selectOption('[data-spares-per-page="catalogue"]', '24');

    // Every filter shows its count; counts follow the other filters.
    const bySection = {};
    for (const item of catalogue) bySection[item.location] = (bySection[item.location] || 0) + 1;
    assert.equal(await page.locator('[data-spares-section="all"] i').textContent(), String(catalogue.length));
    assert.equal(await page.locator('[data-spares-section="Critical onboard"] i').textContent(), String(bySection['Critical onboard']));
    const high = catalogue.filter(item => item.criticality === 'HIGH');
    assert.equal(await page.locator('#spares-criticality-filter option[value="HIGH"]').textContent(), `High (${high.length})`);
    assert.equal(await page.locator('#spares-criticality-filter option[value="all"]').textContent(), `All priority levels (${catalogue.length})`);
    assert.equal(await page.locator('#spares-stock-filter option[value="out"]').textContent(), `Out of stock (${expect.out})`);
    await page.click('[data-spares-section="Critical onboard"]');
    assert.equal(await page.locator('#spares-kpi-all').textContent(), String(bySection['Critical onboard']), 'Approved parts card counts the category');
    assert.equal(await page.locator('#spares-kpi-all-note').textContent(), 'Matching the filters');
    assert.equal(await page.locator('#spares-criticality-filter option[value="HIGH"]').textContent(), `High (${high.filter(item => item.location === 'Critical onboard').length})`);
    assert.equal(await page.locator('#spares-catalogue-head p').textContent(), `Showing 1–${Math.min(24, bySection['Critical onboard'])} of ${bySection['Critical onboard']} parts`);
    assert.equal(await page.locator('[data-spares-section="Workshop tools"] i').textContent(), String(bySection['Workshop tools']), 'Other categories keep their own counts');
    await shot('1440-counts');
    await page.click('[data-spares-section="all"]');
    await page.click('[data-spares-section="Workshop tools"]');
    assert.ok((await page.locator('.spares-card .wp-chip--green').allTextContents()).every(t => t === 'Workshop tools'));
    assert.equal(await page.locator('#spares-catalogue-foot [aria-current="page"]').count() <= 1, true);
    await page.click('[data-spares-section="all"]');
    await page.fill('#spares-search', 'contactor');
    assert.ok(await page.locator('.spares-card').count() >= 2);
    await page.fill('#spares-search', '');
    await page.click('[data-spares-kpi="low"]');
    assert.equal(await page.locator('#spares-stock-filter').inputValue(), 'low');
    assert.equal(await page.locator('.spares-card').count(), expect.low);
    await page.click('[data-spares-kpi="all"]');
    await page.fill('#spares-search', 'zzzz');
    assert.equal(await page.locator('.spares-empty b').textContent(), 'No parts found');
    await page.fill('#spares-search', '');

    // ---- Part details panel: keyboard opens it; history; Escape closes.
    await page.locator('.spares-card[data-spares-part="ONB-014"]').focus();
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.getElementById('spares-part-dialog').open);
    await page.locator('.spares-history-row').first().waitFor();
    assert.match(await page.locator('#spares-part-history').textContent(), /Used in Logbook #06/);
    assert.match(await page.locator('#spares-part-history').textContent(), /only 1 was in stock/);
    assert.equal(await page.locator('#spares-part-body .spares-drawer-foot [data-spares-adjust]').count(), 1);
    const drawer = await page.locator('#spares-part-dialog').boundingBox();
    assert.ok(drawer.x + drawer.width >= 1439 && drawer.width <= 501, 'Panel sits on the right');
    await shot('1440-drawer-admin');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#spares-part-dialog').evaluate(d => d.open), false);

    // ---- Adjust stock popup: closes four ways; live preview; save.
    for (const close of ['x', 'cancel', 'backdrop', 'escape']) {
      await onb14.locator('[data-spares-adjust]').click();
      assert.equal(await page.locator('#spares-adjust-dialog').evaluate(d => d.open), true);
      if (close === 'x') await page.click('#spares-adjust-dialog .wp-x');
      if (close === 'cancel') await page.locator('#spares-adjust-dialog .spares-modal-foot [data-spares-close]').click();
      if (close === 'backdrop') await page.mouse.click(30, 450);
      if (close === 'escape') await page.keyboard.press('Escape');
      assert.equal(await page.locator('#spares-adjust-dialog').evaluate(d => d.open), false, `Closes with ${close}`);
    }
    await onb14.locator('[data-spares-adjust]').click();
    assert.equal(await page.locator('#spares-adjust-meta').textContent(), 'ONB-014 · Current stock: 3 · Required: 1');
    await page.click('[data-spares-mode="remove"]');
    await page.fill('#spares-adjust-qty', '5');
    assert.match(await page.locator('#spares-adjust-preview').textContent(), /cannot remove more than the stock on hand \(3\)/);
    assert.equal(await page.locator('#spares-adjust-save').isDisabled(), true, 'Cannot go below zero');
    await page.fill('#spares-adjust-qty', '3');
    assert.match(await page.locator('#spares-adjust-preview').textContent(), /This will leave none in stock0/);
    await page.click('[data-spares-mode="set"]');
    assert.equal(await page.locator('#spares-adjust-qty').inputValue(), '3');
    assert.equal(await page.locator('#spares-adjust-save').isDisabled(), true, 'Same count is not a change');
    assert.deepEqual(await page.locator('#spares-adjust-reason option').allTextContents(), REASONS.set);
    await page.click('[data-spares-mode="add"]');
    await page.fill('#spares-adjust-qty', '2');
    await page.click('#spares-adjust-more');
    assert.match(await page.locator('#spares-adjust-preview').textContent(), /New stock level6/);
    await page.fill('#spares-adjust-note', 'DN 5521');
    await shot('1440-adjust');
    await page.click('#spares-adjust-save');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Stock updated: 6 in stock');
    assert.equal(await page.locator('#spares-adjust-dialog').evaluate(d => d.open), false);
    assert.deepEqual(calls.find(c => c.path === '/spares/stock/ONB-014/adjust').body, { mode:'add', quantity:3, reason:'Received from store', note:'DN 5521' });
    await page.waitForFunction(() => /6in stock/.test(document.querySelector('.spares-card[data-spares-part="ONB-014"] .spares-stockbox').textContent));

    // ---- Stock tab: table with pages, recent changes.
    await page.click('[data-spares-view="stock"]');
    assert.equal(await page.locator('#spares-stock-body tr').count(), 25);
    assert.equal(await page.locator('#spares-stock-count').textContent(), `Showing 1–25 of ${catalogue.length} parts`);
    assert.equal(await page.locator('#spares-stock-pager .spares-page-numbers .spares-page').count(), Math.ceil(catalogue.length / 25));
    assert.match(await page.locator('#spares-stock-note').textContent(), /Administrators can also add stock/);
    assert.equal(await page.locator('#spares-stock-body [data-spares-adjust]').count(), 25);
    assert.match(await page.locator('#spares-movements-body').textContent(), /Used in Logbook #07/);
    assert.match(await page.locator('#spares-movements-body tr').first().textContent(), /\+3\s*Received from storeDN 5521/);
    await page.locator('#spares-stock-body [data-spares-view-part]').first().click();
    assert.equal(await page.locator('#spares-part-dialog').evaluate(d => d.open), true);
    await page.keyboard.press('Escape');
    await shot('1440-stock-admin');

    // ---- Consumption tab: summary, table and subsystem cards from the Logbook.
    await page.click('[data-spares-view="consumption"]');
    await page.waitForFunction(() => consumptionLoaded);
    assert.equal(await page.locator('#spares-kpis').isHidden(), true);
    assert.equal(await page.locator('#spares-filters').isHidden(), true);
    assert.match(await page.locator('#consumption-summary').textContent(), /used across recorded work/);
    assert.ok(await page.locator('#consumption-table-body tr').count() >= 1);
    await shot('1440-consumption');

    // ---- Technician: same data, no adjust anywhere.
    await open('user');
    assert.equal(await page.locator('[data-spares-adjust]:visible').count(), 0, 'No Adjust buttons for technicians');
    await page.locator('.spares-card').first().click();
    await page.locator('.spares-lock').waitFor();
    assert.equal(await page.locator('.spares-lock').textContent(), 'Only administrators can change stock.');
    await page.keyboard.press('Escape');
    await page.click('[data-spares-view="stock"]');
    assert.match(await page.locator('#spares-stock-note').textContent(), /Only administrators can change stock/);
    assert.equal(await page.locator('#spares-stock-body [data-spares-view-part]').count(), 25, 'Technicians can still view');
    await page.evaluate(() => openSpareAdjust('ONB-014'));
    assert.equal(await page.locator('#spares-adjust-dialog').evaluate(d => d.open), false, 'The popup will not open for technicians');
    await shot('1440-stock-user');

    // ---- Not counted yet: a clear notice.
    const saved = movements.splice(0);
    await page.click('[data-spares-view="catalogue"]');
    await page.evaluate(() => loadSparesStock());
    await page.locator('#spares-stock-notice', { hasText:'Stock has not been counted yet' }).waitFor();
    movements.push(...saved);

    // ---- Phone: one column, tables scroll sideways, no page overflow.
    await page.setViewportSize({ width:390, height:844 });
    await page.waitForTimeout(300);
    const cards = await page.locator('.spares-card').evaluateAll(list => list.slice(0, 2).map(c => c.getBoundingClientRect().x));
    assert.equal(Math.round(cards[0]), Math.round(cards[1]), 'One column on a phone');
    // Phones: Previous, a "Page n of N" dropdown and Next, on one row.
    assert.equal(await page.locator('#spares-catalogue-foot .spares-page-numbers').isHidden(), true);
    await page.selectOption('#spares-catalogue-foot [data-spares-page-select]', '3');
    assert.match(await page.locator('#spares-catalogue-head p').textContent(), /^Showing 49–72 of/);
    const navRows = await page.locator('#spares-catalogue-foot .spares-pager > *:visible').evaluateAll(list => new Set(list.map(e => Math.round(e.getBoundingClientRect().top / 10))).size);
    assert.equal(navRows, 1, 'Pager fits on one row');
    assert.equal(await page.evaluate(() => { const s = document.getElementById('spares-screen'); return s.scrollWidth > s.clientWidth; }), false, 'No sideways page overflow');
    await shot('390-catalogue');
    await page.click('[data-spares-view="stock"]');
    assert.equal(await page.locator('.spares-table-wrap').first().evaluate(w => w.scrollWidth > w.clientWidth), true, 'Table scrolls sideways');
    assert.equal(await page.evaluate(() => { const s = document.getElementById('spares-screen'); return s.scrollWidth > s.clientWidth; }), false);
    assert.equal(await page.locator('#sidebar-toggle').isVisible(), true, 'Menu button opens the drawer');
    await shot('390-stock');

    assert.deepEqual(errors, []);
    console.log('PASS spares: real catalogue, status rule and cards, tiles, filter counts, all page numbers + per page, part panel (keyboard, history), adjust popup (4 close paths, preview, below-zero block, save), stock + recent changes, consumption, technician read-only, not-counted notice, phone layout');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
