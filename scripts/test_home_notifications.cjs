/* Browser checks of the Home notifications (bell, panel, toast, Maintenance
   Center drawer) with a fixture maintenance schedule; no user data is written. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');

const iso = offset => { const d = new Date(); d.setDate(d.getDate() + offset); return d.toISOString().slice(0, 10); };
const task = (key, subsystem, task_name, days, status) => ({ key, subsystem, subsystem_name:subsystem, task_name, frequency_label:'Daily',
  next_due:iso(days), days_until_due:days, status, tools_required:[], completion_history:[], missed_history:[] });
let tasks = [
  task('EDR:D1', 'EDR', 'Outer Cleaning', 0, 'due_today'),
  task('PAU:W1', 'PAU', 'Internal Cleaning', 1, 'due_soon'),
  task('EC:M1', 'EC', 'Basic Visual Inspection', 19, 'upcoming'),
];
const schedule = () => ({ initialized:true, tasks, reminders:tasks, counts:{ overdue:0, due_today:1, due_soon:1 } });

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (url.pathname === '/' || url.pathname.startsWith('/static/')) return route.continue();
    const body = url.pathname === '/maintenance/schedule' ? schedule() : { success:true };
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(body) });
  });
  const badge = () => page.locator('#maintenance-notification-badge').evaluate(el => el.hidden ? 'hidden' : el.textContent);
  const panelOpen = () => page.locator('#hub-notify-panel').isVisible();
  const drawerOpen = () => page.locator('#maintenance-notification-drawer').evaluate(el => el.classList.contains('open'));
  try {
    await page.goto(process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030');
    await page.evaluate(async () => {
      localStorage.clear();
      currentUser = { username:'notify-fixture', role:'admin', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      showHub();
      await loadMaintenanceReminders();
    });

    // Bell shows unread notifications built from the real schedule rules.
    assert.equal(await badge(), '2');
    assert.equal(await page.locator('#hub-notifications-btn').getAttribute('aria-label'), 'Notifications, 2 unread');
    await page.click('#hub-notifications-btn');
    assert.equal(await panelOpen(), true);
    assert.equal(await page.locator('#hub-notifications-btn').getAttribute('aria-expanded'), 'true');
    assert.deepEqual(await page.locator('.hub-notify-item b').allTextContents(), ['Maintenance due today', 'Due in 1 day']);
    assert.equal(await page.locator('.hub-notify-item.is-unread').count(), 2);
    // Closes on an outside click and on Escape.
    await page.mouse.click(700, 600);
    assert.equal(await panelOpen(), false);
    await page.click('#hub-notifications-btn');
    await page.keyboard.press('Escape');
    assert.equal(await panelOpen(), false);
    assert.equal(await page.evaluate(() => document.activeElement.id), 'hub-notifications-btn');

    // Selecting a notification marks it read and opens the Maintenance Center drawer.
    await page.click('#hub-notifications-btn');
    await page.locator('.hub-notify-item', { hasText:'Due in 1 day' }).click();
    assert.equal(await badge(), '1');
    assert.equal(await panelOpen(), false);
    assert.equal(await drawerOpen(), true);
    assert.deepEqual(await page.locator('.hub-mc-task b').allTextContents(), ['Outer Cleaning', 'Internal Cleaning']);
    assert.deepEqual(await page.locator('.hub-mc-chip').allTextContents(), ['Due today', 'Due in 1 day']);
    await page.click('#maintenance-remind-later-btn');
    assert.equal(await drawerOpen(), false, 'Remind me later closes the drawer');

    // Mark all as read survives a reload of the schedule.
    await page.click('#hub-notifications-btn');
    await page.click('#hub-notify-read-all');
    assert.equal(await badge(), 'hidden');
    assert.equal(await page.locator('.hub-notify-item.is-unread').count(), 0);
    await page.evaluate(() => loadMaintenanceReminders());
    assert.equal(await badge(), 'hidden');
    // A new cycle (new due date) is a new, unread notification.
    tasks = tasks.map(t => t.key === 'EDR:D1' ? { ...t, next_due:iso(0) + 'x' } : t);
    await page.evaluate(() => loadMaintenanceReminders());
    assert.equal(await badge(), '1');
    tasks = tasks.map(t => t.key === 'EDR:D1' ? { ...t, next_due:iso(0) } : t);
    await page.evaluate(() => loadMaintenanceReminders());

    // Open Maintenance Center from the panel, then from the drawer to the page.
    await page.click('#hub-notify-open-center');
    assert.equal(await drawerOpen(), true);
    await page.keyboard.press('Escape');
    assert.equal(await drawerOpen(), false);
    await page.click('#hub-notifications-btn');
    await page.click('#hub-notify-open-center');
    await page.click('#maintenance-open-center-btn');
    await page.waitForFunction(() => getComputedStyle(document.getElementById('maintenance-screen')).display !== 'none');
    await page.evaluate(() => showHub());

    // Toast: shows for urgent work, dismisses, and Review task opens the drawer.
    const showToast = () => page.evaluate(() => { maintenanceToastShown = false; maybeShowMaintenanceToast(); });
    await showToast();
    await page.waitForFunction(() => document.getElementById('maintenance-notification-toast').classList.contains('show'));
    assert.equal(await page.locator('#maintenance-toast-title').textContent(), 'Maintenance due today');
    assert.match(await page.locator('#maintenance-toast-text').textContent(), /^EDR · Outer Cleaning\. Review the task and its history\.$/);
    await page.click('#maintenance-toast-dismiss');
    await page.waitForFunction(() => !document.getElementById('maintenance-notification-toast').classList.contains('show'));
    assert.equal(await drawerOpen(), false, 'Dismiss does not open the drawer');
    await showToast();
    await page.waitForFunction(() => document.getElementById('maintenance-notification-toast').classList.contains('show'));
    // Hovering pauses the auto-hide timer.
    await page.hover('#maintenance-notification-toast');
    assert.equal(await page.evaluate(() => maintenanceToastTimer), null);
    await page.click('#maintenance-toast-review');
    assert.equal(await drawerOpen(), true);
    assert.equal(await page.evaluate(() => document.getElementById('maintenance-notification-toast').classList.contains('show')), false);
    await page.click('#maintenance-notification-close');

    // Phone: the panel opens below the bell and stays on screen.
    await page.setViewportSize({ width:390, height:844 });
    await page.waitForTimeout(300);
    await page.click('#hub-notifications-btn');
    const [bell, panel] = await Promise.all(['#hub-notifications-btn', '#hub-notify-panel'].map(s => page.locator(s).boundingBox()));
    assert.ok(panel.y > bell.y + bell.height, 'Panel opens below the bell');
    assert.ok(panel.x >= 0 && panel.x + panel.width <= 390, 'Panel fits the phone screen');

    assert.deepEqual(errors, []);
    console.log('PASS home notifications: unread count, panel, mark all read, drawer, Remind me later, toast dismiss/review/hover, phone layout');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
