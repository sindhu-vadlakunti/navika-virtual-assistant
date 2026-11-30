/* Browser regression checks with fixture Logbook APIs; operational records are untouched. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const output = path.join(os.tmpdir(), 'navika-logbook-chart-qa');
const defects = [1,2].map(i => ({ ser:`D${i}`, record_type:'defect', defect:`Equipment fault ${i}`,
  date_occurred:'2026-10-07', completed_on:'2026-10-08', work_status:'Completed', spares_used:'' }));
const maintenance = { ser:'M1', record_type:'maintenance', defect:'Equipment maintenance',
  date_occurred:'2026-10-08', completed_on:'2026-10-08', work_status:'Completed', spares_used:'Filter' };
let records = defects;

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
    let body = { success:true };
    if (url.pathname === '/logbook/list') {
      const request = route.request().postDataJSON();
      const entries = records.filter(e => !request.record_type || e.record_type === request.record_type);
      const bucket = matches => ({ count:matches.length, sl_nos:matches.map(e => e.ser) });
      const inMonth = value => value.startsWith(`${request.year}-${String(request.month).padStart(2,'0')}`);
      body = { success:true, entries, summary:{ month:request.month, year:request.year,
        brought_forward:bucket([]), occurred:bucket(entries.filter(e => inMonth(e.date_occurred))),
        rectified:bucket(entries.filter(e => inMonth(e.completed_on))), outstanding:bucket([]) } };
    } else if (url.pathname === '/library/logs') {
      // The server-paged listing (paged-library.js): same records and summary rules.
      const p = url.searchParams, type = p.get('record_type') || '';
      const month = Number(p.get('month')), year = Number(p.get('year'));
      const entries = records.filter(e => !type || e.record_type === type);
      const bucket = matches => ({ count:matches.length, sl_nos:matches.map(e => e.ser) });
      const inMonth = value => String(value || '').startsWith(`${year}-${String(month).padStart(2,'0')}`);
      const counts = records.reduce((c, e) => ({ ...c, [e.record_type]: (c[e.record_type] || 0) + 1 }), {});
      body = { items:entries, total:entries.length, catalogue_total:records.length, offset:0, limit:25, sources:[],
        facets:{ record_type:counts }, choices:{},
        summary:{ month, year, brought_forward:bucket([]), occurred:bucket(entries.filter(e => inMonth(e.date_occurred))),
          rectified:bucket(entries.filter(e => inMonth(e.completed_on))), outstanding:bucket([]) } };
    }
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(body) });
  });
  try {
    await page.goto(process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030');
    await page.evaluate(() => {
      currentUser = { username:'chart-fixture', role:'admin', token:'fixture-only' };
      loadingScreen.style.display = 'none';
      showScreen('logbook');
      logbookMonth = 10; logbookYear = 2026;
    });
    for (const [name, entries] of [['two-defects',defects], ['mixed',[...defects,maintenance]], ['empty',[]]]) {
      records = entries;
      for (const [width,height] of [[1920,1080],[1366,768],[390,844]]) {
        await page.setViewportSize({ width,height });
        for (const view of ['all','maintenance','history']) {
          await page.locator(`[data-logbook-view="${view}"]`).click();
          await page.waitForFunction(() => !logbookLoadInFlight); await page.waitForLoadState('networkidle'); await page.waitForTimeout(150);
          assert.equal(await page.locator('#logbook-monthly-flow').isVisible(), true, `${name}/${view}: chart area visible`);
          assert.equal(await page.locator('#logbook-monthly-flow .logbook-pie').count(), 2);
          const expected = entries.filter(e => view === 'all' || e.record_type === (view === 'history' ? 'defect' : 'maintenance')).length;
          assert.deepEqual(await page.locator('.logbook-pie strong').allTextContents(), [String(expected),String(expected)]);
          const chart = await page.locator('#logbook-monthly-flow').evaluate(el => {
            const bounds = el.getBoundingClientRect();
            return { left:bounds.left, right:bounds.right,
              backgrounds:[...el.querySelectorAll('.logbook-pie')].map(p => getComputedStyle(p).backgroundImage) };
          });
          assert.ok(chart.left >= 0 && chart.right <= width, 'Charts fit the page');
          assert.ok(chart.backgrounds.every(b => b.includes('conic-gradient')), 'Both chart graphics are painted');
          if (!expected) assert.ok(chart.backgrounds.every(b => b.includes('219, 232, 245')), 'Empty charts use the neutral zero-data ring');
          if (view === 'all') {
            await page.locator('#logbook-monthly-flow').scrollIntoViewIfNeeded();
            await page.screenshot({ path:path.join(output, `${name}-${width}x${height}.png`) });
          }
        }
        console.log(`PASS ${name} ${width}x${height}: all records, maintenance and defects visible with correct chart counts`);
      }
    }
    records = defects;
    await page.setViewportSize({ width:1366,height:768 });
    await page.locator('[data-logbook-view="all"]').click();
    await page.waitForFunction(() => !logbookLoadInFlight); await page.waitForLoadState('networkidle'); await page.waitForTimeout(150);
    await page.locator('#logbook-next-month').click();
    await page.waitForFunction(() => !logbookLoadInFlight); await page.waitForLoadState('networkidle'); await page.waitForTimeout(150);
    assert.deepEqual(await page.locator('.logbook-pie strong').allTextContents(), ['0','2'], 'Month navigation updates status while keeping record mix');
    await page.locator('#logbook-prev-month').click();
    await page.waitForFunction(() => !logbookLoadInFlight); await page.waitForLoadState('networkidle'); await page.waitForTimeout(150);
    assert.deepEqual(await page.locator('.logbook-pie strong').allTextContents(), ['2','2']);
    assert.deepEqual(errors, []);
    console.log(`PASS month navigation. Screenshots: ${output}`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
