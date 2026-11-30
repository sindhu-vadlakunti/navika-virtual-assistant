/* Browser checks of the Safety checks page against the real safety data
   (/reference/safety, read-only). Set NAVIKA_SHOTS=<dir> to save screenshots. */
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
  const shot = async name => { if (SHOTS) { await page.waitForTimeout(300); await page.screenshot({ path:path.join(SHOTS, `safety-${name}.png`), fullPage:name.startsWith('full') }); } };
  try {
    await page.goto(BASE);
    const data = await page.evaluate(async () => (await (await fetch('/reference/safety')).json()).data);
    const warnings = data.critical_warnings;
    const count = level => warnings.filter(w => w.severity === level).length;
    assert.ok(warnings.length >= 5, 'Real safety warnings loaded');
    await page.evaluate(() => {
      currentUser = { username:'ajay', role:'user', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      updateHeaderForUser?.();
      openLibrarySection('safety-library');
    });
    await page.waitForSelector('.sc-card');
    await page.evaluate(() => document.fonts.ready);

    // ---- Header, sidebar, risk cards with real counts.
    assert.equal(await page.locator('#safety-library-screen .wp-top h1').textContent(), 'Check these warnings first');
    assert.equal(await page.locator('#safety-library-screen .wp-eyebrow').first().textContent(), 'Safety before work');
    assert.equal(await page.locator('[data-library-screen="safety-library"]').getAttribute('aria-current'), 'page');
    assert.deepEqual(await page.locator('#sc-kpis b').allTextContents(), [String(warnings.length), String(count('CRITICAL')), String(count('HIGH')), String(count('MEDIUM'))]);

    // ---- Every warning, grouped by risk (Critical first), with its content.
    assert.equal(await page.locator('#safety-list .sc-card').count(), warnings.length);
    assert.deepEqual(await page.locator('#safety-list .sc-section-head h2').allTextContents(), ['Do not begin until checked', 'High-risk checks', 'Medium-risk checks']);
    assert.deepEqual(await page.locator('#safety-list .sc-count').allTextContents(), [`${count('CRITICAL')} warnings`, `${count('HIGH')} warnings`, `${count('MEDIUM')} warnings`]);
    const first = warnings.find(w => w.severity === 'CRITICAL');
    const card = page.locator('#safety-list .sc-card').first();
    assert.equal(await card.locator('h3').textContent(), first.warning);
    assert.equal(await card.locator('.sc-chip').textContent(), 'Critical');
    assert.equal(await card.locator('.sc-hazard').textContent(), 'Electrical hazard');
    assert.match(await card.locator('.sc-row--do').textContent(), new RegExp(`What to do${first.requirement.slice(0, 20)}`));
    assert.equal(await card.locator('.sc-row--do b').first().textContent(), 'POWER MUST BE SWITCHED OFF', 'Manual commands are bold');
    assert.equal(await page.locator('#safety-list b', { hasText:/^RMS$|^VDC$/ }).count(), 0, 'Acronyms are not bolded');
    await shot('1440');

    // ---- The manual's safety equipment, first aid and practices; source.
    assert.equal(await page.locator('#sc-extras .sc-grid--small .sc-card').count(), data.safety_equipment_required.length);
    assert.equal(await page.locator('#sc-extras .sc-steps li').count(), data.first_aid_electric_shock.length);
    assert.equal(await page.locator('#sc-extras .sc-practices li').count(), data.general_safety_practices.length);
    assert.match(await page.locator('#sc-source').textContent(), new RegExp(data.document_number.replace(/[()]/g, '\\$&')));
    await shot('full-1440');

    // ---- Risk filter, search with highlight, "/" shortcut, empty state.
    await page.click('[data-safety-level="CRITICAL"]');
    assert.equal(await page.locator('#safety-list .sc-card').count(), count('CRITICAL'));
    assert.equal(await page.locator('[data-safety-level="CRITICAL"]').getAttribute('aria-pressed'), 'true');
    assert.equal(await page.locator('#sc-extras').isHidden(), true, 'Extras hide while filtering');
    await page.click('[data-safety-level="all"]');
    await page.locator('body').click({ position:{ x:5, y:5 } });
    await page.keyboard.press('/');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'safety-search');
    await page.keyboard.type('radiation');
    const matches = warnings.filter(w => `${w.category} ${w.warning} ${w.requirement} ${w.additional_precaution}`.toLowerCase().includes('radiation'));
    assert.equal(await page.locator('#safety-list .sc-card').count(), matches.length);
    assert.equal((await page.locator('#safety-list mark').first().textContent()).toLowerCase(), 'radiation');
    await page.fill('#safety-search', 'zzzz');
    assert.equal(await page.locator('#sc-empty').isVisible(), true);
    await page.click('#sc-clear');
    assert.equal(await page.locator('#safety-list .sc-card').count(), warnings.length);

    // ---- Layout: no sideways overflow; risk cards 4 then 2 per row.
    for (const [w, h, perRow] of [[1920, 1080, 4], [1366, 768, 4], [1000, 800, 2], [390, 844, 2]]) {
      await page.setViewportSize({ width:w, height:h });
      await page.waitForTimeout(300);
      const layout = await page.evaluate(() => {
        const s = document.getElementById('safety-library-screen');
        const tops = [...document.querySelectorAll('#sc-kpis .wp-kpi')].map(k => k.offsetTop);
        return { overflow:s.scrollWidth > s.clientWidth, firstRow:tops.filter(t => t === tops[0]).length };
      });
      assert.equal(layout.overflow, false, `${w}px: no sideways overflow`);
      assert.equal(layout.firstRow, perRow, `${w}px: ${perRow} risk cards per row`);
      await shot(String(w));
    }
    assert.equal(await page.locator('#sidebar-toggle').isVisible(), true, 'Menu button on a phone');

    assert.deepEqual(errors, []);
    console.log(`PASS safety checks: ${warnings.length} real warnings by risk with counts, bold manual commands, ${data.safety_equipment_required.length} equipment + ${data.first_aid_electric_shock.length} first-aid steps + ${data.general_safety_practices.length} practices, filter + search + / + empty state, 1920/1366/1000/390`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
