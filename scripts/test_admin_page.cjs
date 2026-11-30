/* Browser checks of the Admin page (team access) with fixture admin APIs;
   no real accounts are touched. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');

let users = [
  { username:'admin', full_name:'Administrator', role:'admin', permissions:['documents.manage','logbook.write','users.manage'] },
  { username:'ajay', full_name:'Ajay Kumar', role:'user', permissions:['documents.manage','logbook.write'] },
  { username:'sindu', full_name:'Sindu', role:'user', permissions:['documents.manage','logbook.write','users.manage'] },
];
const calls = [];
let failNextDelete = false;

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (url.pathname === '/' || url.pathname.startsWith('/static/')) return route.continue();
    const body = route.request().postData() ? route.request().postDataJSON() : null;
    calls.push({ path:url.pathname, body });
    let response = { success:true, message:'OK' };
    if (url.pathname === '/admin/users/list') response = { success:true, message:'OK', users };
    if (url.pathname === '/admin/users/add') {
      await new Promise(resolve => setTimeout(resolve, 300));
      users = [...users, { username:body.username, full_name:body.full_name, role:body.role, permissions:body.permissions }];
      response = { success:true, message:`Added ${body.username}` };
    }
    if (url.pathname === '/admin/users/update') {
      users = users.map(u => u.username === body.target_username ? { ...u, full_name:body.full_name, role:body.role, permissions:body.permissions } : u);
    }
    if (url.pathname === '/admin/users/delete' && failNextDelete) {
      failNextDelete = false;
      return route.fulfill({ contentType:'application/json', body:JSON.stringify({ success:false, message:'Server refused' }) });
    }
    if (url.pathname === '/admin/users/delete') users = users.filter(u => u.username !== body.target_username);
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(response) });
  });
  const dialogOpen = () => page.locator('#admin-user-dialog').evaluate(d => d.open);
  const rowNames = () => page.locator('#admin-users-body .admin-person b').allTextContents();
  try {
    await page.goto(process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030');
    await page.evaluate(() => {
      currentUser = { username:'admin', role:'admin', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      openAdminPanel();
    });
    await page.waitForSelector('.admin-person');

    // Summary cards, tabs, search; administrator rows are protected.
    assert.deepEqual(await page.locator('.admin-kpis b').allTextContents(), ['3', '1', '2']);
    assert.deepEqual(await page.locator('[data-admin-count]').allTextContents(), ['3', '1', '2']);
    assert.equal(await page.locator('#admin-users-body tr').first().locator('.admin-protected').textContent(), 'Protected account');
    assert.equal(await page.locator('#admin-users-body tr').first().locator('button').count(), 0);
    await page.click('[data-admin-filter="user"]');
    assert.deepEqual(await rowNames(), ['Ajay Kumar', 'Sindu']);
    await page.fill('#admin-user-search', 'sin');
    assert.deepEqual(await rowNames(), ['Sindu']);
    await page.fill('#admin-user-search', 'zzz');
    assert.equal(await page.locator('#admin-users-body .wp-empty b').textContent(), 'No people found');
    await page.fill('#admin-user-search', '');
    await page.click('[data-admin-tab="all"]');
    assert.equal(await page.locator('#admin-users-count').textContent(), 'Showing 3 of 3 people');

    // The Add dialog: centred modal, closes with X, Cancel, backdrop and Escape.
    for (const close of ['x', 'cancel', 'backdrop', 'escape']) {
      await page.click('#admin-add-user-open');
      assert.equal(await dialogOpen(), true);
      if (close === 'x') await page.click('#admin-user-dialog .wp-x');
      if (close === 'cancel') await page.locator('#admin-user-dialog .admin-dialog-foot [data-admin-dialog-close]').click();
      if (close === 'backdrop') await page.mouse.click(20, 450);
      if (close === 'escape') await page.keyboard.press('Escape');
      assert.equal(await dialogOpen(), false, `Dialog closes with ${close}`);
    }
    await page.click('#admin-add-user-open');
    const box = await page.locator('#admin-user-dialog').boundingBox();
    assert.ok(Math.abs(box.x + box.width / 2 - 720) < 2, 'Dialog is centred');
    assert.equal(await page.locator('label[for="add-user-password"]').textContent(), 'Password*');
    assert.equal(await page.locator('#admin-user-dialog').getByRole('button', { name:/generate/i }).count(), 0, 'No Generate button');
    assert.equal(await page.locator('#admin-password-hint').textContent(), 'At least 8 characters. The person can change it later.');
    assert.equal(await page.locator('#add-user-btn').textContent(), 'Add account');
    const [nameBox, userBox, passBox] = await Promise.all(['#admin-field-name', '#admin-field-username', '#admin-field-password'].map(s => page.locator(s).boundingBox()));
    assert.equal(Math.round(nameBox.y), Math.round(userBox.y), 'Name and username sit side by side');
    assert.ok(passBox.width > nameBox.width * 1.8, 'Password uses the full width');

    // Validation, Show/Hide, strength meter, administrator role locks permissions.
    await page.fill('#add-user-username', 'Bad Name');
    await page.fill('#add-user-password', 'abc');
    await page.click('#add-user-btn');
    assert.equal(await page.locator('.admin-field.has-error').count(), 3);
    assert.ok(!calls.some(c => c.path === '/admin/users/add'), 'Nothing is sent while fields are invalid');
    await page.click('#admin-password-toggle');
    assert.equal(await page.locator('#add-user-password').getAttribute('type'), 'text');
    assert.equal(await page.locator('#admin-password-toggle').textContent(), 'Hide');
    await page.fill('#admin-field-name input', 'Ravi Shankar');
    await page.fill('#add-user-username', 'ravi');
    await page.fill('#add-user-password', 'Strong#Pass9');
    assert.equal(await page.locator('#admin-password-strength').textContent(), 'Strong');
    await page.locator('.admin-role-card', { hasText:'Administrator' }).click();
    assert.equal(await page.locator('#admin-admin-note').isVisible(), true);
    assert.deepEqual(await page.locator('#add-user-permissions input').evaluateAll(inputs => inputs.map(i => i.checked && i.disabled)), [true, true, true]);
    await page.locator('.admin-role-card', { hasText:'Technician' }).click();
    await page.locator('.admin-permission', { hasText:'Logbook' }).click();
    await page.click('#add-user-btn');
    assert.equal(await page.locator('#add-user-btn').textContent(), 'Adding…', 'Loading label while saving');
    assert.equal(await page.locator('#add-user-btn').isDisabled(), true, 'No double submit');
    await page.keyboard.press('Escape');
    assert.equal(await dialogOpen(), true, 'Escape does not close while saving');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Account added for Ravi Shankar');
    assert.equal(await dialogOpen(), false);
    assert.deepEqual(calls.find(c => c.path === '/admin/users/add').body, { username:'ravi', password:'Strong#Pass9', full_name:'Ravi Shankar', role:'user', permissions:['logbook.write'] });
    await page.waitForFunction(() => document.querySelectorAll('#admin-users-body .admin-person').length === 4);

    // Edit uses the same dialog; password optional; blank keeps the current one.
    await page.locator('#admin-users-body tr', { hasText:'Ajay Kumar' }).locator('.admin-edit-user').click();
    assert.equal(await page.locator('#admin-user-dialog-eyebrow').textContent(), 'Edit account');
    assert.equal(await page.locator('#add-user-btn').textContent(), 'Save changes');
    assert.equal(await page.locator('#admin-password-hint').textContent(), 'Leave blank to keep the current password.');
    assert.equal(await page.locator('#admin-password-required').isHidden(), true);
    assert.equal(await page.locator('#add-user-username').evaluate(i => i.readOnly), true);
    await page.fill('#add-user-fullname', 'Ajay K');
    await page.locator('.admin-permission', { hasText:'Users' }).click();
    await page.click('#add-user-btn');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Changes saved');
    assert.deepEqual(calls.find(c => c.path === '/admin/users/update').body,
      { target_username:'ajay', full_name:'Ajay K', role:'user', permissions:['logbook.write', 'documents.manage', 'users.manage'], password:null });
    await page.waitForFunction(() => [...document.querySelectorAll('#admin-users-body .admin-person b')].some(b => b.textContent === 'Ajay K'));
    await page.waitForFunction(() => document.activeElement?.matches('.admin-edit-user[data-user="ajay"]'));
    // A short new password is refused in edit mode too.
    await page.locator('#admin-users-body tr', { hasText:'Sindu' }).locator('.admin-edit-user').click();
    await page.fill('#add-user-password', 'short');
    await page.click('#add-user-btn');
    assert.equal(await page.locator('#admin-field-password').evaluate(f => f.classList.contains('has-error')), true);
    await page.keyboard.press('Escape');

    // Remove asks first.
    await page.locator('#admin-users-body tr', { hasText:'Sindu' }).locator('.admin-remove-user').click();
    assert.equal(await page.locator('#admin-remove-title').textContent(), 'Remove access for Sindu?');
    await page.click('#admin-remove-dialog [data-admin-dialog-close]');
    assert.ok(!calls.some(c => c.path === '/admin/users/delete'), 'Keep access sends nothing');
    assert.equal(await page.evaluate(() => document.activeElement.matches('.admin-remove-user[data-user="sindu"]')), true, 'Focus returns to Remove');
    // A failed removal keeps the dialog open and shows why, with no toast.
    failNextDelete = true;
    await page.locator('#admin-users-body tr', { hasText:'Sindu' }).locator('.admin-remove-user').click();
    await page.click('#admin-remove-confirm');
    await page.waitForFunction(() => document.getElementById('admin-remove-message').textContent === 'Server refused');
    assert.equal(await page.locator('#admin-remove-dialog').evaluate(d => d.open), true);
    assert.notEqual(await page.locator('#page-toast').textContent(), 'Access removed');
    await page.keyboard.press('Escape');
    await page.locator('#admin-users-body tr', { hasText:'Sindu' }).locator('.admin-remove-user').click();
    await page.click('#admin-remove-confirm');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Access removed');
    assert.deepEqual(calls.find(c => c.path === '/admin/users/delete').body, { target_username:'sindu' });
    assert.equal(await page.locator('#admin-remove-dialog').evaluate(d => d.open), false);
    await page.waitForFunction(() => document.activeElement?.id === 'admin-add-user-open');

    // Below 640px the fields stack in one column.
    await page.setViewportSize({ width:390, height:844 });
    await page.click('#admin-add-user-open');
    const [n2, u2] = await Promise.all(['#admin-field-name', '#admin-field-username'].map(s => page.locator(s).boundingBox()));
    assert.ok(u2.y > n2.y + n2.height - 1, 'Fields stack on a phone');
    const dialog = await page.locator('#admin-user-dialog').boundingBox();
    assert.ok(dialog.x >= 0 && dialog.x + dialog.width <= 390, 'Dialog fits the phone screen');
    await page.keyboard.press('Escape');

    assert.deepEqual(errors, []);
    console.log('PASS admin page: cards, tabs, search, protected admins, add/edit dialog (layout, close paths, validation, password, roles, loading, focus return), remove confirmation (failure kept open), phone layout');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
