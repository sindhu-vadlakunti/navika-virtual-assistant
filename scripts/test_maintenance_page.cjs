/* Browser checks of the Maintenance page with fixture maintenance APIs; the
   real schedule and records are untouched. Run with PLAYWRIGHT_MODULE pointing
   to an installed Playwright package and the NAVIKA server on NAVIKA_PREVIEW_URL. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');

const iso = offset => { const d = new Date(); d.setDate(d.getDate() + offset); return d.toISOString().slice(0, 10); };
const status = days => days < 0 ? 'overdue' : days === 0 ? 'due_today' : days <= 7 ? 'due_soon' : 'upcoming';
const task = (key, subsystem, subsystem_name, task_name, frequency_label, days, extra = {}) => ({
  key, subsystem, subsystem_name, task_name, frequency_label, description:`${task_name} for ${subsystem}`,
  tools_required:['Soft lint-free cloth'], next_due:iso(days), days_until_due:days, status:status(days),
  completed_today:false, action_state:status(days), last_completed:iso(-40), last_completed_by:'admin',
  completion_history:[{ completed_date:iso(-40), completed_by:'admin' }], missed_history:[], ...extra });

function fixtureTasks() {
  return [
    task('EDR:DAILY-001', 'EDR', 'Energy Distribution Rack', 'Outer Cleaning', 'Daily', 0,
      { missed_history:[{ scheduled_due:iso(-10), reason:'missed', skipped_by:'SYSTEM' }] }),
    task('PAU:WEEKLY-001', 'PAU', 'Power Adaptation Unit', 'Internal Cleaning', 'Weekly', 1),
    task('EC:MONTHLY-001', 'EC', 'Engineering Console', 'Basic Visual Inspection', 'Monthly', 19,
      { last_completed:'', last_completed_by:'', completion_history:[] }),
    task('EDR:MONTHLY-003', 'EDR', 'Energy Distribution Rack', 'Cold Check Test', 'Monthly', 19),
    task('RFOU:QUARTERLY-001', 'RFOU', 'RF Output Unit', 'Connector Inspection', 'Quarterly', 4),
    task('EDR:WEEKLY-002', 'EDR', 'Energy Distribution Rack', 'Filter Check', 'Weekly', 7,
      { completed_today:true, action_state:'completed_today', last_completed:iso(0) }),
  ];
}
let tasks = fixtureTasks();
const schedule = () => ({ initialized:true, tasks, reminders:tasks,
  counts:{ overdue:tasks.filter(t => t.status === 'overdue').length, due_today:tasks.filter(t => t.status === 'due_today' && !t.completed_today).length, due_soon:0 } });
const calls = [];

const groups = page => page.locator('.mt-group-head').evaluateAll(heads => heads.map(h => h.textContent.trim()));
const rowTasks = page => page.locator('.mt-row .mt-task b').allTextContents();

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
    if (url.pathname === '/maintenance/schedule') body = schedule();
    if (url.pathname === '/maintenance/complete') {
      const { task_key } = route.request().postDataJSON();
      tasks = tasks.map(t => t.key === task_key ? { ...t, completed_today:true, action_state:'completed_today', last_completed:iso(0) } : t);
      body = { success:true, message:'Maintenance marked completed', ...schedule() };
    }
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(body) });
  });
  try {
    await page.goto(process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030');
    await page.evaluate(async () => {
      currentUser = { username:'maint-fixture', role:'admin', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      await openMaintenancePage();
    });

    // Sidebar follows the route; cards, tab counts and groups use the real rules.
    assert.equal(await page.locator('#app-sidebar [data-screen="maintenance"]').getAttribute('aria-current'), 'page');
    assert.deepEqual(await page.locator('#maintenance-page-stats .wp-kpi b').allTextContents(), ['3','1','1','5'], 'History counts tasks with prior activity; Engineering Console has none');
    assert.equal(await page.locator('#maintenance-page-stats .wp-kpi--static').count(), 1, 'History available is display-only');
    assert.deepEqual(await page.locator('[data-maintenance-count]').allTextContents(), ['6','3','1','1']);
    assert.deepEqual(await groups(page), ['Needs action2', 'This week1', 'Later2', 'Completed today1']);
    assert.deepEqual(await rowTasks(page), ['Outer Cleaning','Internal Cleaning','Connector Inspection','Basic Visual Inspection','Cold Check Test','Filter Check']);

    // Missed cycle: short label with the full sentence in the tooltip.
    const missed = page.locator('.mt-row').first().locator('.mt-missed');
    assert.match(await missed.getAttribute('title'), /^Previous missed cycle: .+ — complete this before the next cycle\.$/);
    assert.equal(await page.locator('.mt-missed').count(), 1);
    assert.equal(await page.locator('.mt-row').nth(3).locator('.mt-last small').textContent(), 'No completed action recorded');

    // Search, tabs, machine and cycle work together.
    await page.fill('#maintenance-page-search', 'cold');
    assert.deepEqual(await rowTasks(page), ['Cold Check Test']);
    await page.fill('#maintenance-page-search', '');
    await page.selectOption('#maintenance-page-machine', 'EDR');
    assert.deepEqual(await rowTasks(page), ['Outer Cleaning','Cold Check Test','Filter Check']);
    await page.selectOption('#maintenance-page-cycle', 'Monthly');
    assert.deepEqual(await rowTasks(page), ['Cold Check Test']);
    await page.click('[data-maintenance-tab="action"]');
    assert.equal(await page.locator('.mt-list .wp-empty b').textContent(), 'No tasks found');
    assert.equal(await page.locator('#maintenance-page-results').textContent(), '0 of 6 maintenance tasks match your filter.');
    await page.selectOption('#maintenance-page-machine', 'all');
    await page.selectOption('#maintenance-page-cycle', 'all');
    assert.deepEqual(await rowTasks(page), ['Outer Cleaning','Internal Cleaning','Connector Inspection']);
    assert.deepEqual(await page.locator('#maintenance-page-cycle option').allTextContents(), ['All cycles','Daily','Weekly','Monthly','Quarterly']);

    // Cards filter; History available does not.
    await page.click('[data-maintenance-kpi="today"]');
    assert.equal(await page.locator('[data-maintenance-tab="today"]').getAttribute('aria-selected'), 'true');
    assert.deepEqual(await rowTasks(page), ['Outer Cleaning']);
    await page.click('[data-maintenance-kpi="done"]');
    assert.deepEqual(await rowTasks(page), ['Filter Check']);
    assert.equal(await page.locator('.mt-row .maintenance-complete-btn').isDisabled(), true, 'Completed tasks cannot be completed again');
    await page.click('#maintenance-page-stats .wp-kpi--static');
    assert.deepEqual(await rowTasks(page), ['Filter Check']);
    await page.click('[data-maintenance-tab="all"]');

    // View opens the side panel with both actions; Escape closes it.
    await page.click('.mt-row >> nth=0 >> .maintenance-view-action');
    await page.waitForTimeout(400);
    assert.equal(await page.locator('#maintenance-detail-title').textContent(), 'Outer Cleaning');
    assert.equal(await page.locator('#maintenance-detail-eyebrow').textContent(), 'EDR · Energy Distribution Rack');
    assert.equal(await page.locator('#maintenance-detail-overlay .maintenance-ask-action').count(), 1);
    assert.equal(await page.locator('#maintenance-detail-overlay .maintenance-complete-btn').count(), 1);
    const panel = await page.locator('#maintenance-detail-overlay .wp-drawer').boundingBox();
    assert.ok(Math.round(panel.x + panel.width) === 1440 && panel.height === 900, 'Details open as a full-height right panel');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#maintenance-detail-overlay').isVisible(), false);

    // Start with Navika hands the task to the Assistant.
    await page.click('.mt-row >> nth=0 >> .maintenance-ask-action');
    await page.waitForFunction(() => document.getElementById('app').style.display !== 'none' && getComputedStyle(document.getElementById('app')).display !== 'none');
    assert.equal(await page.locator('#page-toast').textContent(), 'Opening Navika for this task...');
    await page.evaluate(() => openMaintenancePage());

    // Mark completed opens the existing completion record; saving moves the task to Completed today.
    await page.click('.mt-row >> nth=1 >> .maintenance-complete-btn');
    assert.equal(await page.locator('#logbook-add-card').isVisible(), true);
    assert.equal(await page.inputValue('#lb-add-defect'), 'Internal Cleaning');
    // The record opens on step 1 of 4; Save entry is on the last step.
    assert.equal(await page.locator('#lb-record-note').textContent(), 'Step 1 of 4');
    assert.equal(await page.locator('#lb-add-draft-btn').isVisible(), false, 'A completion cannot be saved as a draft');
    for (let step = 0; step < 3; step += 1) await page.click('#lb-record-next');
    await page.click('#lb-add-save-btn');
    assert.match(await page.locator('#logbook-form-message').textContent(), /actual work/i, 'Existing validation still applies');
    assert.equal(await page.locator('#lb-record-note').textContent(), 'Step 2 of 4', 'A blocked save opens the step that needs work');
    assert.deepEqual(await page.locator('.lb-record-steps button.is-invalid').evaluateAll(tabs => tabs.map(t => t.dataset.recordStep)), ['1','2','3']);
    await page.fill('#lb-add-actual-work', 'Cleaned internals with compressed air.');
    await page.click('[data-record-step="2"]');
    await page.check('#lb-no-parts-used');
    await page.click('[data-record-step="3"]');
    await page.selectOption('#lb-add-verification-result', 'Passed');
    await page.click('#lb-add-save-btn');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent.includes('Full repair record saved'));
    const completeCall = calls.find(c => c.path === '/maintenance/complete');
    assert.equal(JSON.parse(completeCall.body).task_key, 'PAU:WEEKLY-001');
    assert.deepEqual(await groups(page), ['Needs action1', 'This week1', 'Later2', 'Completed today2']);
    assert.deepEqual(await page.locator('[data-maintenance-count]').allTextContents(), ['6','2','1','2']);
    assert.equal(await page.locator('#maintenance-page-stats .wp-kpi b').nth(2).textContent(), '2');

    // Refresh status reloads the schedule and confirms.
    const before = calls.filter(c => c.path === '/maintenance/schedule').length;
    await page.click('#maintenance-refresh-btn');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Status refreshed');
    assert.equal(calls.filter(c => c.path === '/maintenance/schedule').length, before + 1);

    // Stays fast with a few hundred tasks.
    const ms = await page.evaluate(() => {
      const base = latestMaintenanceSchedule.tasks;
      const many = Array.from({ length:400 }, (_, i) => ({ ...base[i % base.length], key:`T${i}`, task_name:`Task ${i}` }));
      const t0 = performance.now();
      renderMaintenancePage({ ...latestMaintenanceSchedule, tasks:many });
      maintenancePageSearch.value = 'task 1';
      renderMaintenancePage({ ...latestMaintenanceSchedule, tasks:many });
      const elapsed = performance.now() - t0;
      maintenancePageSearch.value = '';
      return elapsed;
    });
    assert.ok(ms < 250, `Two renders of 400 tasks took ${Math.round(ms)}ms`);
    await page.evaluate(() => renderMaintenancePage());

    // Below 1180px rows become stacked cards; below 860px the sidebar is a drawer.
    await page.setViewportSize({ width:1024, height:768 });
    assert.equal(await page.locator('.mt-head').isVisible(), false);
    await page.setViewportSize({ width:390, height:844 });
    await page.waitForTimeout(350);
    assert.equal(await page.locator('#app-sidebar').getAttribute('aria-hidden'), 'true');
    await page.click('#sidebar-toggle');
    assert.equal(await page.locator('#app-sidebar').getAttribute('aria-hidden'), 'false');
    await page.locator('#sidebar-scrim').click({ position:{ x:380, y:420 } });
    const overflow = await page.evaluate(() => document.getElementById('maintenance-screen').scrollWidth - document.getElementById('maintenance-screen').clientWidth);
    assert.equal(overflow, 0, 'No sideways scrolling on a phone');

    assert.deepEqual(errors, []);
    console.log(`PASS maintenance cards, tabs, filters, groups, missed cycle, side panel, Start with Navika, completion, refresh, 400 tasks in ${Math.round(ms)}ms, responsive`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
