/* Browser checks of the Logbook page interactions with fixture Logbook APIs;
   operational records are untouched. Run with PLAYWRIGHT_MODULE pointing to an
   installed Playwright package and the NAVIKA server on NAVIKA_PREVIEW_URL. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');

const fixture = () => [
  { ser:'288', record_type:'defect', date_occurred:'2026-10-07', defect:'Digital Receiver Card replacement', undertaken_by:'admin', completed_on:'2026-10-07', work_status:'Completed' },
  { ser:'287', record_type:'defect', date_occurred:'2026-10-07', defect:'FSU Global Failure', cause:'RFOU Global RF level failure alarm', undertaken_by:'admin', completed_on:'2026-10-08', work_status:'Completed' },
  { ser:'286', record_type:'maintenance', date_occurred:'2026-10-05', defect:'Quarterly antenna drive inspection', undertaken_by:'technician', completed_on:'2026-10-05', work_status:'Completed' },
  { ser:'285', record_type:'defect', date_occurred:'2026-10-03', defect:'Transmitter power drop', undertaken_by:'admin', completed_on:'', work_status:'Work in progress' },
  { ser:'284', record_type:'maintenance', date_occurred:'2026-10-01', defect:'Cooling fan replacement', undertaken_by:'technician', completed_on:'', work_status:'Awaiting parts' },
];
let records = fixture();
const calls = [];

// The Ref cell also carries the source badge ("Local"); read only the record number.
const rowRefs = page => page.locator('#logbook-body .lb-ref').evaluateAll(cells => cells.map(c => (c.textContent.match(/#\d+/) || [""])[0]));
const loaded = page => page.waitForFunction(() => !logbookLoadInFlight);
// Filters and search run on the server (debounced), so wait for the rows to settle.
async function expectRows(page, expected, message) {
  let rows = [];
  for (let i = 0; i < 50; i++) { rows = await rowRefs(page); if (JSON.stringify(rows) === JSON.stringify(expected)) return; await page.waitForTimeout(100); }
  assert.deepEqual(rows, expected, message);
}

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (url.pathname === '/' || url.pathname.startsWith('/static/')) return route.continue();
    calls.push({ method:route.request().method(), path:url.pathname, body:route.request().postData() });
    let body = { success:true };
    if (url.pathname === '/logbook/list') {
      const req = route.request().postDataJSON();
      const list = records.filter(e => !req.record_type || e.record_type === req.record_type);
      const bucket = m => ({ count:m.length, sl_nos:m.map(e => e.ser) });
      body = { success:true, entries:list, summary:{ month:req.month, year:req.year, brought_forward:bucket([]),
        occurred:bucket(list), rectified:bucket(list.filter(e => e.completed_on)), outstanding:bucket(list.filter(e => !e.completed_on)) } };
    } else if (url.pathname === '/library/logs') {
      // The server-paged listing (paged-library.js) with the same rules as
      // library_index.listing: type, status and search filters; per-type
      // counts that leave out the type filter; the month summary.
      const p = url.searchParams;
      const type = p.get('record_type') || '', status = p.get('status') || 'all', q = (p.get('q') || '').toLowerCase();
      const matchesOthers = e => (status === 'open' ? !e.completed_on : status === 'resolved' ? Boolean(e.completed_on) : status === 'spares' ? Boolean(String(e.spares_used || '').trim()) : true)
        && (!q || [e.ser, e.defect, e.cause, e.undertaken_by].some(v => String(v || '').toLowerCase().includes(q)));
      const others = records.filter(matchesOthers);
      const list = others.filter(e => !type || e.record_type === type);
      const counts = others.reduce((c, e) => ({ ...c, [e.record_type]: (c[e.record_type] || 0) + 1 }), {});
      const typed = records.filter(e => !type || e.record_type === type);
      const bucket = m => ({ count:m.length, sl_nos:m.map(e => e.ser) });
      const offset = Number(p.get('offset') || 0), limit = Number(p.get('limit') || 25);
      body = { items:list.slice(offset, offset + limit), total:list.length, catalogue_total:records.length, offset, limit, sources:[],
        facets:{ record_type:counts }, choices:{},
        maintenance_completed:records.filter(e => e.record_type === 'maintenance' && e.completed_on).length,
        summary:{ month:Number(p.get('month') || 10), year:Number(p.get('year') || 2026), brought_forward:bucket([]),
          occurred:bucket(typed), rectified:bucket(typed.filter(e => e.completed_on)), outstanding:bucket(typed.filter(e => !e.completed_on)) } };
    } else if (url.pathname === '/logbook/delete') {
      const { ser } = route.request().postDataJSON();
      records = records.filter(e => e.ser !== ser);
      body = { success:true, message:`Entry ${ser} deleted` };
    } else if (url.pathname === '/logbook/import') {
      body = { success:true, message:'Imported 2 historical records' };
    }
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(body) });
  });
  try {
    await page.goto(process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030');
    await page.evaluate(() => {
      currentUser = { username:'page-fixture', role:'admin', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      logbookMonth = 10; logbookYear = 2026;
      showScreen('logbook'); openLogbook();
    });
    await loaded(page);

    // Sidebar follows the route.
    assert.equal(await page.locator('#app-sidebar [data-screen="logbook"]').getAttribute('aria-current'), 'page');

    // Summary cards, tab counts and charts.
    assert.deepEqual(await page.locator('#logbook-kpis .wp-kpi b').allTextContents(), ['2','3','3','2']);
    assert.deepEqual(await page.locator('[data-logbook-count]').allTextContents(), ['5','2','3'], 'Maintenance tab counts every maintenance record it lists, open and completed');
    assert.deepEqual(await page.locator('.logbook-pie strong').allTextContents(), ['5','5']);
    await expectRows(page, ['#288','#287','#286','#285','#284']);

    // Search, status filter and tabs combine.
    await page.fill('#logbook-search', 'admin');
    await expectRows(page, ['#288','#287','#285']);
    await page.selectOption('#logbook-status-filter', 'open');
    await expectRows(page, ['#285']);
    await page.fill('#logbook-search', 'zzz');
    assert.equal(await page.locator('#logbook-body .wp-empty b').textContent(), 'No records found');
    await page.fill('#logbook-search', '');
    await page.selectOption('#logbook-status-filter', 'all');

    // Cards filter the table.
    await page.click('[data-logbook-kpi="open"]');
    await expectRows(page, ['#285','#284']);
    assert.equal(await page.inputValue('#logbook-status-filter'), 'open');
    await page.click('[data-logbook-kpi="defect"]');
    await loaded(page);
    assert.equal(await page.locator('[data-logbook-view="history"]').getAttribute('aria-selected'), 'true');
    await expectRows(page, ['#288','#287','#285']);
    await page.click('[data-logbook-kpi="resolved"]');
    await expectRows(page, ['#288','#287']);
    await page.click('[data-logbook-kpi="maintenance"]');
    await loaded(page);
    await expectRows(page, ['#286','#284'], 'Maintenance lists open drafts and completed work');
    assert.deepEqual(await page.locator('[data-logbook-count]').allTextContents(), ['5','2','3'], 'Counts stay live across views');
    // Status cards filter within the Maintenance view.
    await page.click('[data-logbook-kpi="open"]');
    await loaded(page);
    assert.equal(await page.locator('[data-logbook-view="maintenance"]').getAttribute('aria-selected'), 'true');
    await expectRows(page, ['#284']);
    await page.selectOption('#logbook-status-filter', 'all');
    await page.click('[data-logbook-view="all"]');
    await loaded(page);

    // View opens the side panel; Escape closes it.
    await page.click('#logbook-body button.view >> nth=0');
    assert.equal(await page.locator('#logbook-detail-overlay').isVisible(), true);
    assert.equal(await page.locator('#logbook-detail-title').textContent(), 'Record #288 - Completed');
    await page.waitForTimeout(400); // slide-in animation
    const panel = await page.locator('#logbook-detail-overlay .wp-drawer').boundingBox();
    assert.ok(Math.round(panel.x + panel.width) === 1440 && panel.height === 900, 'Details open as a full-height right panel');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#logbook-detail-overlay').isVisible(), false);

    // Import pop-up closes with X, outside click and Escape; Download and Import reach the API.
    for (const close of ['x', 'outside', 'escape']) {
      await page.click('#logbook-import-open');
      assert.equal(await page.locator('#logbook-import-card').isVisible(), true);
      if (close === 'x') await page.click('#logbook-import-card [data-logbook-import-close]');
      if (close === 'outside') await page.mouse.click(30, 450);
      if (close === 'escape') await page.keyboard.press('Escape');
      assert.equal(await page.locator('#logbook-import-card').isVisible(), false, `Import closes with ${close}`);
    }
    await page.click('#logbook-import-open');
    await page.click('#logbook-import-template-btn');
    await page.waitForFunction(() => document.getElementById('logbook-import-message').textContent.length > 0);
    assert.ok(calls.some(c => c.path === '/logbook/import/template'), 'Download sample Excel calls the template API');
    await page.setInputFiles('#logbook-import-file', { name:'history.csv', mimeType:'text/csv', buffer:Buffer.from('date_occurred,defect\n2026-01-01,Test\n') });
    assert.equal(await page.locator('#logbook-import-filename').textContent(), 'history.csv');
    await page.click('#logbook-import-btn');
    await page.waitForFunction(() => document.getElementById('logbook-import-card').hidden);
    assert.ok(calls.some(c => c.path === '/logbook/import' && c.method === 'POST'));
    assert.equal(await page.locator('#page-toast').textContent(), 'Imported 2 historical records');

    // New entry and Edit open the existing form.
    await page.click('#logbook-new-entry-btn');
    assert.equal(await page.locator('#logbook-add-card').isVisible(), true);
    await page.keyboard.press('Escape');
    await page.click('#logbook-body button.edit >> nth=0');
    assert.equal(await page.inputValue('#lb-add-defect'), 'Digital Receiver Card replacement');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#logbook-add-card').isVisible(), false);

    // Delete asks first; cancelling keeps the record, confirming deletes it.
    page.once('dialog', dialog => dialog.dismiss());
    await page.click('#logbook-body button.remove >> nth=0');
    assert.ok(!calls.some(c => c.path === '/logbook/delete'), 'Cancelled delete sends nothing');
    page.once('dialog', dialog => dialog.accept());
    await page.click('#logbook-body button.remove >> nth=0');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Entry 288 deleted');
    await loaded(page);
    await expectRows(page, ['#287','#286','#285','#284']);
    assert.equal(await page.locator('[data-logbook-count="all"]').textContent(), '4');

    // Phone: the sidebar is a drawer opened from the menu button; the right column sits below the table.
    await page.setViewportSize({ width:390, height:844 });
    await page.waitForTimeout(350);
    assert.equal(await page.locator('#app-sidebar').getAttribute('aria-hidden'), 'true');
    await page.click('#sidebar-toggle');
    assert.equal(await page.locator('#app-sidebar').getAttribute('aria-hidden'), 'false');
    await page.locator('#sidebar-scrim').click({ position:{ x:380, y:420 } });
    assert.equal(await page.locator('#app-sidebar').getAttribute('aria-hidden'), 'true');
    const [records_, rail] = await Promise.all(['.lb-records', '.lb-rail'].map(s => page.locator(s).boundingBox()));
    assert.ok(rail.y > records_.y + records_.height - 1, 'Charts move below the table');
    assert.ok(rail.x >= 0 && rail.x + rail.width <= 390, 'Charts fit the phone width');

    assert.deepEqual(errors, []);
    console.log('PASS logbook filters, cards, side panel, import pop-up, new/edit/delete, toast and phone drawer');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
