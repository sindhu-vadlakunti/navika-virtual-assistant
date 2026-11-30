/* Browser checks of the Super admin control center. Signs in through the real
   login form with the minute-based Super Admin password, so the routing and
   every read (settings, accounts, faults, reference documents, maintenance
   tasks, branding, audit log) use the running server's real data. Anything
   that would change data (saves, account changes, deletes, re-ingest, logo
   upload) is answered by fixtures, so the real files are not touched.
   Signing in adds one "Signed in" entry to the real audit log.
   Set NAVIKA_SHOTS=<dir> to save screenshots. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const SHOTS = process.env.NAVIKA_SHOTS || '';
const KNOWN_MISSING = /navika-human-v1\.png|navika-news-original\.mp4/;
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('response', r => { if (r.status() >= 400 && !KNOWN_MISSING.test(r.url())) errors.push(`${r.status()} ${r.url()}`); });
  const writes = [];
  await page.route('**/*', async route => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname;
    const isWrite = req.method() !== 'GET' && (/^\/superadmin\//.test(p) || /^\/admin\/users\/(add|delete)$/.test(p));
    if (!isWrite) return route.continue();
    const body = req.postData() || '';
    writes.push({ method:req.method(), path:p, body });
    await new Promise(r => setTimeout(r, 120));
    let reply = { success:true, message:'OK' };
    if (p === '/superadmin/settings/values') { const updates = JSON.parse(body).updates; reply = { success:true, message:'Updated', changed:Object.keys(updates), restart_required:[] }; }
    if (p === '/superadmin/branding/logo') reply = { success:true, message:'Logo updated', logo_path:'/static/branding/NavikaLogo.png?v=fixture' };
    if (p === '/superadmin/faults/reingest') reply = { success:true, message:'Re-ingested from Consolidated_Faults.xlsx', output:'fixture output' };
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(reply) });
  });
  const shot = async name => { if (SHOTS) { await page.waitForTimeout(350); await page.screenshot({ path:path.join(SHOTS, `superadmin-${name}.png`) }); } };
  const toastIs = text => page.waitForFunction(t => document.getElementById('page-toast').textContent === t, text);
  const last = () => writes.at(-1);
  const go = async tab => { await page.click(`#superadmin-tabs [data-tab="${tab}"]`); };
  const noOverflow = () => page.evaluate(() => { const s = document.getElementById('superadmin-panel'); return s.scrollWidth <= s.clientWidth; });

  try {
    // ---- Sign in through the real form with this minute's password.
    await page.goto(BASE);
    await page.waitForFunction(() => document.getElementById('auth-screen').style.display === 'flex', null, { timeout:120000 });
    // Same rule as auth.platform_username(): a stored name equal to the Ship
    // Super Admin's ("superadmin") means the Platform Admin is "PlatformAdmin".
    const stored = String(JSON.parse(fs.readFileSync(path.join(root, 'backend/.superadmin.json'), 'utf8')).username || '').trim();
    const username = stored && stored.toLowerCase() !== 'superadmin' ? stored : 'PlatformAdmin';
    const time = await page.evaluate(async () => (await (await fetch('/server-time')).json()).time);
    const password = 'Edgeforce@' + time.slice(0, 5).replace(':', '').split('').reverse().join('');
    await page.click('#role-admin-btn');
    await page.fill('#login-username', username);
    await page.fill('#login-password', password);
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.getElementById('superadmin-panel').style.display === 'flex', null, { timeout:30000 });
    const token = await page.evaluate(() => currentUser.token);
    const api = p => page.evaluate(async ([p, t]) => (await (await fetch(p, { headers:{ Authorization:'Bearer ' + t } })).json()), [p, token]);
    const apiPost = p => page.evaluate(async ([p, t]) => (await (await fetch(p, { method:'POST', headers:{ Authorization:'Bearer ' + t } })).json()), [p, token]);
    const real = {
      schema:(await api('/superadmin/settings/schema')).schema,
      users:(await apiPost('/admin/users/list')).users,
      faults:(await api('/superadmin/faults')).faults,
      safety:(await api('/superadmin/reference/safety')).content,
      tools:(await api('/superadmin/reference/tools')).content,
      aag:(await api('/superadmin/maintenance/AAG')).maintenance_tasks,
      audit:(await api('/superadmin/audit-log')).entries,
    };
    await page.waitForSelector('#superadmin-settings-groups .sa-group');
    await page.evaluate(() => document.fonts.ready);

    // ---- Shell: header, trust row, control room.
    assert.equal(await page.locator('#superadmin-panel .wp-top h1').textContent(), 'Super admin control center');
    assert.equal(await page.locator('#superadmin-panel .wp-top .wp-eyebrow').textContent(), 'NAVIKA / Private operations');
    assert.deepEqual(await page.locator('#superadmin-panel .sa-trust b').allTextContents(), ['Local', 'Live', 'Traceable']);
    assert.deepEqual(await page.locator('#superadmin-tabs .sa-nav-item b').allTextContents(), ['Settings', 'User access', 'Fault catalog', 'Reference content', 'Maintenance tasks', 'Branding', 'Audit log']);
    assert.equal(await page.locator('#superadmin-tabs [data-tab="settings"]').getAttribute('aria-current'), 'page');

    // ---- Settings: every schema field, save bar, discard, validation, save only changes.
    const groups = new Set(real.schema.map(f => f.group));
    assert.equal(await page.locator('#superadmin-settings-groups .sa-group').count(), groups.size);
    assert.equal(await page.locator('#superadmin-settings-groups [data-key]').count(), real.schema.length);
    assert.equal(await page.locator('#sa-settings-bar').isHidden(), true);
    await shot('1440-settings');
    const toggle = real.schema.find(f => f.type === 'toggle' && !f.requires_restart);
    await page.locator(`#sa-setting-${toggle.key}`).click({ force:true });
    assert.equal(await page.locator('#sa-settings-count').textContent(), '1 unsaved change');
    assert.equal(await page.locator('#superadmin-tabs [data-tab="settings"] .sa-dirty').isVisible(), true, 'Unsaved dot');
    const restartField = real.schema.find(f => f.requires_restart && f.type === 'select');
    const currentChoice = await page.inputValue(`#sa-setting-${restartField.key}`);
    await page.selectOption(`#sa-setting-${restartField.key}`, restartField.choices.find(c => c !== currentChoice));
    assert.equal(await page.locator('#sa-settings-restart').isVisible(), true, 'Restart note');
    await page.click('#sa-settings-discard');
    assert.equal(await page.locator('#sa-settings-bar').isHidden(), true);
    const numberField = real.schema.find(f => f.type === 'number');
    await page.fill(`#sa-setting-${numberField.key}`, '');
    await page.click('#superadmin-settings-save-btn');
    assert.match(await page.locator('#superadmin-settings-message').textContent(), new RegExp(`Check “${numberField.label.replace(/[()]/g, '\\$&')}”`));
    assert.equal(await page.locator(`#sa-setting-${numberField.key}`).evaluate(el => el.classList.contains('is-bad')), true);
    await page.fill(`#sa-setting-${numberField.key}`, String(Number(numberField.default) + 1));
    await page.locator(`#sa-setting-${toggle.key}`).click({ force:true });
    await shot('1440-settings-bar');
    await page.click('#superadmin-settings-save-btn');
    await toastIs('Settings saved');
    assert.deepEqual(Object.keys(JSON.parse(last().body).updates).sort(), [numberField.key, toggle.key].sort(), 'Only changed settings are sent');
    assert.equal(typeof JSON.parse(last().body).updates[numberField.key], 'number');
    assert.equal(await page.locator('#sa-settings-bar').isHidden(), true);

    // ---- User access: real counts, search, create/edit validation, remove with confirmation.
    await go('users');
    await page.waitForSelector('#superadmin-users-list .sa-table');
    const admins = real.users.filter(u => u.role === 'admin').length;
    assert.deepEqual(await page.locator('#superadmin-panel .sa-kpis b').allTextContents(), [real.users.length, admins, real.users.length - admins].map(String));
    assert.equal(await page.locator('#superadmin-users-list tbody tr').count(), real.users.length);
    await shot('1440-users');
    await page.fill('#superadmin-user-search', 'zzzz');
    assert.match(await page.locator('#superadmin-users-list .sa-empty').textContent(), /No account matches/);
    await page.fill('#superadmin-user-search', '');
    if (admins === 1) assert.equal(await page.locator(`[data-user-remove="${real.users.find(u => u.role === 'admin').username}"]`).isDisabled(), true, 'Last administrator cannot be removed');
    await page.click('#superadmin-user-new-btn');
    assert.equal(await page.locator('#sa-user-title').textContent(), 'New account');
    await page.click('#sa-user-save');
    assert.equal(await page.locator('#sa-user-message').textContent(), 'Enter a display name.');
    await page.fill('#sa-user-name', 'Test Technician');
    await page.fill('#sa-user-username', real.users[0].username.toUpperCase());
    await page.click('#sa-user-save');
    assert.equal(await page.locator('#sa-user-message').textContent(), 'That username is already in use.');
    await page.fill('#sa-user-username', 'test.tech');
    await page.fill('#sa-user-password', 'short');
    await page.click('#sa-user-save');
    assert.equal(await page.locator('#sa-user-message').textContent(), 'Password must be at least 8 characters.');
    await page.fill('#sa-user-password', 'long-enough-1');
    await page.check('#sa-user-perms input[value="logbook.write"]');
    await page.selectOption('#sa-user-role', 'admin');
    assert.equal(await page.locator('#sa-user-perms').isHidden(), true, 'Administrators hold every permission');
    await page.selectOption('#sa-user-role', 'user');
    await shot('1440-user-dialog');
    await page.click('#sa-user-save');
    await toastIs('Account created: test.tech can sign in now');
    assert.deepEqual(JSON.parse(last().body), { username:'test.tech', password:'long-enough-1', full_name:'Test Technician', role:'user', permissions:['logbook.write'] });
    const tech = real.users.find(u => u.role !== 'admin') || real.users[0];
    await page.click(`[data-user-edit="${tech.username}"]`);
    assert.equal(await page.locator('#sa-user-username').isDisabled(), true);
    assert.equal(await page.inputValue('#sa-user-name'), tech.full_name || '');
    await page.click('#sa-user-save');
    await toastIs('Account updated');
    assert.equal(last().path, '/superadmin/users/update');
    assert.equal(JSON.parse(last().body).password, '', 'A blank password keeps the old one');
    await page.click(`[data-user-remove="${tech.username}"]`);
    assert.equal(await page.locator('#sa-confirm-title').textContent(), 'Remove account');
    assert.equal(await page.locator('#sa-confirm-cancel').textContent(), 'Keep account');
    await shot('1440-remove');
    await page.click('#sa-confirm-ok');
    await toastIs('Account removed');
    assert.deepEqual(JSON.parse(last().body), { target_username:tech.username });

    // ---- Fault catalog: every real fault, filters, exact round trip of the answer.
    await go('faults');
    await page.waitForSelector('#superadmin-faults-list .sa-table');
    assert.equal(await page.locator('#sa-fault-count').textContent(), `${real.faults.length} of ${real.faults.length} faults`);
    const roundTrip = await page.evaluate(() => SA.faults.map(f => { const p = saParseAnswer(f.fixed_answer); return p ? saComposeAnswer(p) === f.fixed_answer : null; }));
    assert.ok(!roundTrip.includes(false), 'A parsed answer always rebuilds to the same text');
    const asSteps = roundTrip.filter(Boolean).length;
    await page.selectOption('#sa-fault-subsystem', 'AAG');
    const aagCount = real.faults.filter(f => f.subsystem === 'AAG').length;
    assert.equal(await page.locator('#superadmin-faults-list tbody tr').count(), aagCount);
    await page.fill('#sa-fault-search', 'aag_001');
    assert.equal(await page.locator('#superadmin-faults-list tbody tr').count(), 1);
    await shot('1440-faults');
    const f1 = real.faults.find(f => f.fault_id === 'aag_001');
    await page.click('[data-fault-edit="aag_001"]');
    assert.equal(await page.locator('#sf-fault-id').isDisabled(), true);
    const steps = (f1.fixed_answer.match(/^STEP \d+\. /gm) || []).length;
    assert.equal(await page.locator('#sf-steps .sa-step').count(), steps);
    assert.equal(await page.inputValue('#sf-intro'), f1.fixed_answer.split('\n')[0]);
    await shot('1440-fault-dialog');
    await page.click('#superadmin-fault-save-btn');
    await toastIs('Fault saved: aag_001');
    const saved = JSON.parse(last().body).fault;
    assert.equal(saved.fixed_answer, f1.fixed_answer, 'Unchanged answer is byte-identical');
    assert.deepEqual(saved, f1, 'Every stored field is kept, including the ones the form does not show');
    // Reorder, edit as text and back, add a step.
    await page.click('[data-fault-edit="aag_001"]');
    await page.click('[data-step-down="0"]');
    await page.click('[data-answer-mode="text"]');
    const text = await page.inputValue('#sf-fixed-answer');
    assert.match(text, /\nSTEP 1\. Next, stop the turn of the Antenna\.\nSTEP 2\. First, go to the Operator Room/);
    await page.click('[data-answer-mode="steps"]');
    await page.click('[data-step-add]');
    await page.locator('#sf-steps textarea').last().fill('Finally, record the inspection in the logbook.');
    await page.click('#superadmin-fault-save-btn');
    await toastIs('Fault saved: aag_001');
    assert.match(JSON.parse(last().body).fault.fixed_answer, new RegExp(`STEP ${steps + 1}\\. Finally, record the inspection in the logbook\\.\\nSAFETY WARNINGS:`));
    // New fault validation and delete (two presses).
    await page.click('#superadmin-fault-new-btn');
    await page.fill('#sf-fault-id', 'aag_001');
    await page.click('#superadmin-fault-save-btn');
    assert.equal(await page.locator('#superadmin-fault-message').textContent(), 'That fault ID already exists.');
    await page.keyboard.press('Escape');
    await page.click('[data-fault-edit="aag_001"]');
    await page.click('#superadmin-fault-delete-btn');
    assert.equal(await page.locator('#superadmin-fault-delete-btn').textContent(), 'Confirm delete');
    await page.click('#superadmin-fault-delete-btn');
    await toastIs('Fault deleted: aag_001');
    assert.equal(last().method + ' ' + last().path, 'DELETE /superadmin/faults/aag_001');
    await page.click('#superadmin-reingest-btn');
    await page.click('#sa-confirm-ok');
    await page.waitForFunction(() => /Re-ingested/.test(document.getElementById('superadmin-reingest-message').textContent));
    assert.equal(await page.locator('#superadmin-reingest-output').textContent(), 'fixture output');

    // ---- Reference content: forms over the real documents; untouched saves are identical.
    await go('reference');
    await page.waitForSelector('#sa-ref-body .sa-tabs');
    assert.equal(await page.locator('#sa-ref-body .sa-meta [data-ref-path]').count(), 3);
    const tabs = await page.locator('#sa-ref-body .sa-tabs button').evaluateAll(els => els.map(e => [e.firstChild.textContent, e.querySelector('i').textContent]));
    assert.deepEqual(tabs, [['Critical warnings', real.safety.critical_warnings], ['Safety equipment', real.safety.safety_equipment_required], ['First aid for electric shock', real.safety.first_aid_electric_shock], ['General safety practices', real.safety.general_safety_practices]].map(([t, l]) => [t, String(l.length)]));
    assert.equal(await page.locator('#sa-ref-items .sa-acc').count(), real.safety.critical_warnings.length);
    assert.deepEqual(await page.locator('#sa-ref-items .sa-gh').evaluateAll(els => els.map(e => e.firstChild.textContent)), ['Critical', 'High', 'Medium'].filter(g => real.safety.critical_warnings.some(w => w.severity === g.toUpperCase())));
    await page.click('#superadmin-reference-save-btn');
    await toastIs('Document saved');
    assert.deepEqual(JSON.parse(last().body).content, real.safety, 'Saving without edits sends the document unchanged');
    await page.click(`[data-acc='["critical_warnings",0]']`);
    const warn = page.locator('#sa-ref-critical_warnings-0-warning');
    await warn.fill(real.safety.critical_warnings[0].warning + ' Edited.');
    assert.equal(await page.locator('#sa-ref-dirty').isVisible(), true);
    assert.equal(await page.locator('#superadmin-tabs [data-tab="reference"] .sa-dirty').isVisible(), true);
    await shot('1440-reference');
    await page.click('#sa-ref-json');
    assert.match(await page.locator('#sa-ref-body .sa-json').textContent(), /Edited\./);
    await page.click('#sa-ref-json');
    await page.click('#superadmin-reference-save-btn');
    await toastIs('Document saved');
    const sentSafety = JSON.parse(last().body).content;
    assert.equal(sentSafety.critical_warnings[0].warning, real.safety.critical_warnings[0].warning + ' Edited.');
    sentSafety.critical_warnings[0].warning = real.safety.critical_warnings[0].warning;
    assert.deepEqual(sentSafety, real.safety, 'Only the edited field changed');
    // Discard guard when switching documents, then the tools list.
    await warn.fill('Another edit');
    await page.selectOption('#superadmin-reference-select', 'tools');
    assert.equal(await page.locator('#sa-confirm-title').textContent(), 'Discard unsaved changes?');
    await page.click('#sa-confirm-cancel');
    assert.equal(await page.inputValue('#superadmin-reference-select'), 'safety');
    await page.selectOption('#superadmin-reference-select', 'tools');
    await page.click('#sa-confirm-ok');
    await page.waitForFunction(() => SA.ref.key === 'tools' && document.querySelectorAll('#sa-ref-items .sa-acc').length > 0);
    assert.equal(await page.locator('#sa-ref-items .sa-acc').count(), real.tools.tools.length);
    await page.click('[data-list-add=\'["tools"]\']');
    const nextTool = 'TOOL-' + String(Math.max(...real.tools.tools.map(t => Number(t.id.replace(/\D/g, '')))) + 1).padStart(3, '0');
    assert.equal(await page.locator('#sa-ref-items .sa-acc.is-open .sa-chip').first().textContent(), nextTool);
    for (const key of ['specs', 'spares']) {
      await page.selectOption('#superadmin-reference-select', key);
      if (await page.locator('#sa-confirm-dialog[open]').count()) await page.click('#sa-confirm-ok');
      await page.waitForFunction(k => SA.ref.key === k && document.querySelector('#sa-ref-body .sa-tabs'), key);
      const content = (await api('/superadmin/reference/' + key)).content;
      await page.click('#superadmin-reference-save-btn');
      await toastIs('Document saved');
      assert.deepEqual(JSON.parse(last().body).content, content, `${key}: untouched save is identical`);
      await page.locator('#sa-ref-body .sa-tabs button').last().click();
      assert.ok(await page.locator('#sa-ref-section [data-ref-path], #sa-ref-section .sa-acc').count() > 0, `${key}: last section shows editable fields`);
    }
    await shot('1440-reference-spares');

    // ---- Maintenance tasks: AAG, frequency tabs, edit, add, delete, validation.
    await go('maintenance');
    await page.waitForSelector('#sa-tasks-body .sa-tabs');
    const counts = await page.locator('#sa-tasks-body .sa-tabs button i').allTextContents();
    assert.deepEqual(counts, ['daily', 'weekly', 'monthly', 'quarterly', 'half_yearly', 'annual'].map(f => String((real.aag[f] || []).length)));
    await page.click('[data-freq="quarterly"]');
    await page.click('[data-task-toggle="0"]');
    assert.equal(await page.inputValue('#sa-task-name'), real.aag.quarterly[0].task_name);
    await page.fill('#sa-task-min', '0');
    assert.equal(await page.locator('#sa-task-min').evaluate(el => el.classList.contains('is-bad')), true);
    await page.fill('#sa-task-min', '20');
    await page.locator('#sa-task-tools input').fill('Torch');
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#sa-tasks-dirty').isVisible(), true);
    await shot('1440-tasks');
    await page.click('[data-task-add]');
    const nextTask = 'QUARTERLY-' + String(Math.max(...real.aag.quarterly.map(t => Number(t.task_id.replace(/\D/g, '')))) + 1).padStart(3, '0');
    assert.equal(await page.inputValue('#sa-task-id'), nextTask);
    await page.click('#superadmin-maintenance-save-btn');
    assert.match(await page.locator('#superadmin-maintenance-message').textContent(), /needs a name/);
    await page.fill('#sa-task-name', 'Check spine lights');
    await page.click('#superadmin-maintenance-save-btn');
    await toastIs('Tasks saved for AAG');
    const sentTasks = JSON.parse(last().body).maintenance_tasks;
    assert.equal(sentTasks.quarterly[0].duration_minutes, 20);
    assert.ok(sentTasks.quarterly[0].tools_required.includes('Torch'));
    assert.equal(sentTasks.quarterly.at(-1).task_name, 'Check spine lights');
    const delIndex = sentTasks.quarterly.length - 1;
    await page.click(`[data-task-delete="${delIndex}"]`);
    await page.click(`[data-task-delete="${delIndex}"]`);
    assert.equal(await page.locator('#sa-tasks-body .sa-acc').count(), sentTasks.quarterly.length - 1);

    // ---- Branding: state, type and size checks, upload, two-step restore.
    await go('branding');
    await page.waitForFunction(() => /in use/.test(document.getElementById('sa-brand-state').textContent));
    assert.equal(await page.locator('#superadmin-logo-upload-btn').isDisabled(), true);
    await page.setInputFiles('#superadmin-logo-file', { name:'logo.gif', mimeType:'image/gif', buffer:PNG });
    assert.equal(await page.locator('#superadmin-branding-message').textContent(), 'Use a PNG, JPG, SVG or WebP file.');
    await page.setInputFiles('#superadmin-logo-file', { name:'huge.png', mimeType:'image/png', buffer:Buffer.alloc(2 * 1024 * 1024 + 10) });
    assert.equal(await page.locator('#superadmin-branding-message').textContent(), 'The file is larger than 2 MB.');
    await page.setInputFiles('#superadmin-logo-file', { name:'new-logo.png', mimeType:'image/png', buffer:PNG });
    assert.equal(await page.locator('#sa-logo-name').textContent(), 'new-logo.png');
    assert.equal(await page.locator('#superadmin-logo-upload-btn').isEnabled(), true);
    await shot('1440-branding');
    await page.click('#superadmin-logo-upload-btn');
    await toastIs('Logo updated across the app');
    assert.equal(last().path, '/superadmin/branding/logo');

    // ---- Audit log: real entries, actor filter, search.
    await go('audit');
    await page.waitForSelector('#superadmin-audit-list .sa-table');
    const audit = (await api('/superadmin/audit-log')).entries;
    assert.equal(await page.locator('#sa-audit-count').textContent(), `${audit.length} of ${audit.length} ${audit.length === 1 ? 'entry' : 'entries'}`);
    assert.equal(await page.locator('#superadmin-audit-list tbody tr').first().locator('td').nth(2).locator('b').textContent(), 'Signed in', 'This sign-in is the newest entry');
    await page.fill('#sa-audit-search', 'zzzz');
    assert.match(await page.locator('#superadmin-audit-list .sa-empty').textContent(), /No entries match/);
    await page.fill('#sa-audit-search', '');
    await shot('1440-audit');

    // ---- Home and back: unsaved work is kept.
    await go('maintenance');
    await page.click('[data-task-toggle="0"]');
    await page.fill('#sa-task-name', 'Kept while away');
    await page.click('#app-sidebar [data-screen="hub"]');
    await page.waitForFunction(() => document.getElementById('hub-screen').style.display === 'flex');
    await page.click('#side-superadmin-btn');
    await page.waitForFunction(() => document.getElementById('superadmin-panel').style.display === 'flex');
    assert.equal(await page.inputValue('#sa-task-name'), 'Kept while away');
    assert.equal(await page.locator('#superadmin-tabs [data-tab="maintenance"] .sa-dirty').isVisible(), true);

    // ---- Layout at four widths.
    for (const [w, h] of [[1920, 1080], [1366, 768], [1000, 800], [390, 844]]) {
      await page.setViewportSize({ width:w, height:h });
      await go('settings');
      await page.waitForTimeout(250);
      assert.equal(await noOverflow(), true, `${w}px: no sideways overflow`);
      await shot(`${w}`);
    }
    await go('faults');
    await shot('390-faults');
    await page.click('#superadmin-fault-new-btn');
    const box = await page.locator('#sa-fault-dialog').boundingBox();
    assert.ok(box.x >= 0 && box.x + box.width <= 390, 'Fault window fits a phone');
    await shot('390-fault-dialog');
    await page.keyboard.press('Escape');

    assert.deepEqual(errors, []);
    console.log(`PASS super admin: real sign-in; settings (${real.schema.length} fields, save bar, discard, validation, changed-only save); users (${real.users.length} accounts, create/edit/remove with checks); faults (${real.faults.length}, ${asSteps} edited as steps, byte-identical round trip, reorder/add/delete, re-ingest); reference (4 documents, untouched saves identical, edit/JSON/discard guard/add); maintenance (AAG tabs, edit/add/delete/validation); branding (type/size checks, upload); audit (${audit.length} entries); state kept via developer hub; 1920/1366/1000/390`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
