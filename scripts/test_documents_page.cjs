/* Browser checks of the Documents page (document library). /documents and the
   upload / rename / delete endpoints are fixtures with the server's rules
   (documents.manage only, allowed types), so no real file is touched.
   Set NAVIKA_SHOTS=<dir> to save screenshots. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const SHOTS = process.env.NAVIKA_SHOTS || '';

const today = new Date();
const iso = days => { const d = new Date(today); d.setDate(d.getDate() - days); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} 10:12`; };
let nextId = 30;
let files = [
  { id:8, name:'Manual 0 (unidentified -- please rename)', url:'/static/uploaded_documents/8.pdf', type:'pdf', uploaded_at:iso(40), uploaded_by:'admin', source:'IETM 3DASR-IETM export', tags:['IETM'], size_bytes:4400000, missing:false },
  { id:10, name:'Manual 102600000542 (unidentified -- please rename)', url:'/static/uploaded_documents/10.pdf', type:'pdf', uploaded_at:iso(40), uploaded_by:'admin', source:'IETM 3DASR-IETM export', tags:['IETM'], size_bytes:11900000, missing:false },
  { id:11, name:'User Handbook', url:'/static/uploaded_documents/11.pdf', type:'pdf', uploaded_at:iso(40), uploaded_by:'admin', source:'IETM 3DASR-IETM export', tags:['IETM'], size_bytes:6400000, missing:false },
  { id:12, name:'Technical Manual Part - II, Maintenance', url:'/static/uploaded_documents/12.pdf', type:'pdf', uploaded_at:iso(1), uploaded_by:'admin', size_bytes:22500000, missing:false },
  { id:13, name:'Antenna walkthrough', url:'/static/uploaded_documents/13.mp4', type:'mp4', uploaded_at:iso(0), uploaded_by:'admin', size_bytes:52000000, missing:false },
  { id:14, name:'Briefing deck', url:'/static/uploaded_documents/14.pptx', type:'pptx', uploaded_at:iso(3), uploaded_by:'sindu', size_bytes:900000, missing:false },
  { id:15, name:'Lost drawing', url:'/static/uploaded_documents/15.png', type:'png', uploaded_at:iso(10), uploaded_by:'admin', size_bytes:null, missing:true },
  { id:16, name:'Quest recording', url:'/static/uploaded_documents/16.webm', type:'webm', uploaded_at:iso(0), source:'Quest live screen recording', size_bytes:1000, missing:false },
];
const fixed = { name:'Consolidated Faults Reference (Excel)', url:'/static/Consolidated_Faults.xlsx', type:'xlsx', fixed:true, size_bytes:28145 };
const ALLOWED = ['.doc', '.docx', '.jpg', '.mp4', '.pdf', '.png', '.ppt', '.pptx'];
const calls = [];

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  let manager = true;
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    if (p === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (p === '/' || (p.startsWith('/static/') && !p.startsWith('/static/uploaded_documents/')) || url.host !== new URL(BASE).host) return route.continue();
    const json = (data, status = 200) => route.fulfill({ status, contentType:'application/json', body:JSON.stringify(data) });
    calls.push({ path:p, method:route.request().method(), body:route.request().postData() });
    if (p.startsWith('/static/uploaded_documents/')) return route.fulfill({ contentType:'application/pdf', body:'%PDF-1.4' });
    if (p === '/documents') return json({ success:true, files:[fixed, ...files], allowed_extensions:ALLOWED });
    if (p === '/documents/rename') {
      if (!manager) return json({ detail:'Missing permission' }, 403);
      const body = JSON.parse(route.request().postData());
      const name = String(body.name || '').trim();
      if (!name) return json({ success:false, message:'Enter a title' });
      files = files.map(f => f.id === body.id ? { ...f, name } : f);
      return json({ success:true, message:`Title saved: ${name}` });
    }
    if (p === '/documents/delete') {
      if (!manager) return json({ detail:'Missing permission' }, 403);
      const body = JSON.parse(route.request().postData());
      files = files.filter(f => f.id !== body.id);
      return json({ success:true, message:'Removed' });
    }
    if (p === '/documents/upload') {
      await new Promise(r => setTimeout(r, 250));
      const raw = route.request().postDataBuffer().toString('latin1');
      const title = /name="display_name"\r\n\r\n([^\r]*)/.exec(raw)?.[1] || 'Untitled';
      const filename = /name="doc_file"; filename="([^"]+)"/.exec(raw)?.[1] || 'file.pdf';
      if (/fail/.test(filename)) return json({ success:false, message:'Unsupported file type: .pdf' });
      // Uploaded "now": later today than every fixture file.
      files.push({ id:nextId++, name:title, url:`/static/uploaded_documents/${nextId}.pdf`, type:filename.split('.').pop(), uploaded_at:`${iso(0).slice(0, 10)} 23:59`, uploaded_by:'admin', size_bytes:2048, missing:false });
      return json({ success:true, message:`Uploaded ${title}` });
    }
    return json({ success:true, message:'OK' });
  });
  const shot = async name => { if (SHOTS) { await page.waitForTimeout(300); await page.screenshot({ path:path.join(SHOTS, `documents-${name}.png`) }); } };
  const open = async (role, permissions = []) => {
    manager = role === 'admin' || permissions.includes('documents.manage');
    await page.evaluate(([r, perms]) => {
      currentUser = { username:r === 'admin' ? 'admin' : 'ajay', role:r, token:'fixture-only', permissions:perms };
      loadingScreen.style.display = 'none';
      updateHeaderForUser?.();
      showScreen('documents');
      openDocuments();
    }, [role, permissions]);
    await page.waitForSelector('#doc-view tbody tr, #doc-view .doc-card');
  };
  const toast = () => page.locator('#page-toast').textContent();
  const rows = () => page.locator('#doc-view tbody tr .doc-cell-text b').allTextContents();
  try {
    await page.goto(BASE);
    await open('admin');

    // ---- Real counts; Quest screen recordings stay out of the library.
    assert.deepEqual(await page.locator('.doc-kpis b').allTextContents(), ['8', '5', '2', '2']);
    assert.equal(await page.locator('#doc-kpi-media-note').textContent(), 'Ready to watch or view');
    assert.deepEqual(await page.locator('#doc-tabs i').allTextContents(), ['8', '5', '1', '1', '1']);
    assert.equal(await page.locator('#doc-count').textContent(), 'Showing 8 of 8 files');
    assert.equal(await page.locator('#doc-donut-total').textContent(), '8');
    assert.match(await page.locator('#doc-legend').textContent(), /PDF4/);
    assert.equal(await page.locator('#doc-upload-open').isVisible(), true, 'Managers see Upload files');
    assert.equal(await page.locator('.wp-top h1').filter({ hasText:'Find the manual you need' }).count(), 1);

    // ---- Newest first, undated last; dates, sizes, placeholders.
    const first = await rows();
    assert.equal(first[0], 'Antenna walkthrough');
    assert.equal(first[first.length - 1], 'Consolidated Faults Reference (Excel)', 'No date sorts last');
    const handbook = page.locator('#doc-view tbody tr', { hasText:'Antenna walkthrough' });
    assert.equal(await handbook.locator('.doc-date').textContent(), 'Today');
    assert.equal(await page.locator('#doc-view tbody tr', { hasText:'Technical Manual Part - II' }).locator('.doc-date').textContent(), 'Yesterday');
    assert.equal(await page.locator('#doc-view tbody tr', { hasText:'Briefing deck' }).locator('.doc-date').textContent(), '3 days ago');
    const placeholder = page.locator('#doc-view tbody tr', { hasText:'Manual 0' });
    assert.equal(await placeholder.locator('.doc-cell-text b').textContent(), 'Manual 0', 'Placeholder suffix is hidden');
    assert.equal(await placeholder.locator('.doc-chip--amber').textContent(), 'Needs a title');
    assert.equal(await placeholder.locator('.doc-mini-btn--warn').textContent(), 'Add title');
    assert.equal(await page.locator('#doc-view tbody tr', { hasText:'Consolidated Faults' }).locator('[data-doc-delete]').count(), 0, 'Built-in file cannot be deleted');
    assert.equal(await page.locator('#doc-view tbody tr', { hasText:'Lost drawing' }).locator('.doc-chip--red').textContent(), 'File missing');
    assert.equal(await page.locator('#doc-view tbody tr', { hasText:'User Handbook' }).locator('[data-doc-delete]').getAttribute('aria-label'), 'Delete User Handbook');

    // ---- Banner, stat cards, tabs, search with highlight, sort, grid.
    assert.equal(await page.locator('#doc-title-alert-text').textContent(), '2 files need a proper title. They were uploaded with a placeholder name, so nobody will find them by searching.');
    await page.click('#doc-title-alert-btn');
    assert.deepEqual(await rows(), ['Manual 0', 'Manual 102600000542']);
    assert.equal(await page.locator('#doc-title-alert').isHidden(), true);
    assert.match(await page.locator('#doc-count').textContent(), /Showing 2 of 8 files.*Need a title/);
    await page.click('[data-doc-clear-filter]');
    await page.click('[data-doc-kpi="media"]');
    assert.deepEqual((await rows()).sort(), ['Antenna walkthrough', 'Lost drawing']);
    await page.click('[data-doc-category="presentation"]');
    assert.deepEqual(await rows(), ['Briefing deck']);
    await page.click('[data-doc-category="all"]');
    await page.keyboard.press('/');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'documents-search', '/ focuses search');
    await page.keyboard.type('manual');
    assert.equal(await page.locator('#doc-view mark').first().textContent(), 'Manual');
    await page.fill('#documents-search', 'zzzz');
    assert.equal(await page.locator('.doc-empty b').textContent(), 'Nothing matches "zzzz"');
    await page.click('[data-doc-clear-search]');
    await page.selectOption('#doc-sort', 'size');
    assert.equal((await rows())[0], 'Antenna walkthrough');
    await page.selectOption('#doc-sort', 'name');
    assert.equal((await rows())[0], 'Antenna walkthrough');
    await page.selectOption('#doc-sort', 'recent');
    await page.click('[data-doc-category="photo"]');
    await page.click('[data-doc-category="presentation"]');
    files = files.filter(f => f.type !== 'pptx');
    await page.evaluate(() => loadDocuments());
    await page.locator('.doc-empty b', { hasText:'No presentations yet' }).waitFor();
    assert.equal(await page.locator('.doc-empty [data-doc-upload]').count(), 1);
    await page.click('[data-doc-category="all"]');
    await shot('1440-list-admin');
    await page.click('[data-doc-view="grid"]');
    assert.ok(await page.locator('.doc-card').count() >= 6);
    assert.equal(await page.evaluate(() => { try { return localStorage.getItem('navika-docs-view:admin'); } catch { return null; } }), 'grid', 'View remembered per user');
    await shot('1440-grid');
    await page.click('[data-doc-view="list"]');

    // ---- Details drawer: keyboard open, facts, actions, Escape returns focus.
    const handbookRow = page.locator('#doc-view tbody tr', { hasText:'User Handbook' });
    await handbookRow.focus();
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#doc-drawer').evaluate(d => d.open), true);
    assert.equal(await page.locator('#doc-drawer-title').textContent(), 'User Handbook');
    const facts = await page.locator('#doc-drawer .doc-facts').textContent();
    assert.match(facts, /File typePDF \(PDF\)/);
    assert.match(facts, /Size6\.1 MB/);
    assert.match(facts, /Added byadmin/);
    assert.match(facts, /SourceIETM 3DASR-IETM export/);
    assert.equal(await page.locator('#doc-drawer a', { hasText:'Open document' }).getAttribute('href'), '/static/uploaded_documents/11.pdf');
    assert.equal(await page.locator('#doc-drawer a', { hasText:'Download' }).getAttribute('download'), 'User Handbook.pdf');
    assert.equal(await page.locator('#doc-drawer [data-doc-delete]').count(), 1);
    await shot('1440-drawer');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#doc-drawer').evaluate(d => d.open), false);
    await page.waitForFunction(() => document.activeElement?.dataset?.docKey === 'id:11', null, { timeout:2000 });

    // ---- Rename a placeholder: empty title refused, saved title clears the flag.
    await placeholder.locator('.doc-mini-btn--warn').click();
    assert.equal(await page.locator('#doc-rename-dialog').evaluate(d => d.open), true);
    assert.match(await page.locator('#doc-rename-note').textContent(), /Currently saved as Manual 0 \(unidentified -- please rename\)\./);
    await page.click('#doc-rename-save');
    assert.equal(await page.locator('#doc-rename-error').textContent(), 'Enter the title printed on the cover.');
    await page.fill('#doc-rename-input', 'Antenna Drive Unit Service Manual');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Title saved: Antenna Drive Unit Service Manual');
    assert.equal(await page.locator('#doc-rename-dialog').evaluate(d => d.open), false);
    assert.equal(await page.locator('#doc-kpi-untitled').textContent(), '1');
    assert.equal(await page.locator('#doc-title-alert-text').textContent(), '1 file needs a proper title. It was uploaded with a placeholder name, so nobody will find it by searching.');
    assert.deepEqual(JSON.parse(calls.find(c => c.path === '/documents/rename').body), { id:8, name:'Antenna Drive Unit Service Manual' });

    // ---- Delete with confirmation; the toast only after success.
    await page.locator('#doc-view tbody tr', { hasText:'Briefing' }).count();
    await page.locator('#doc-view tbody tr', { hasText:'Lost drawing' }).locator('[data-doc-delete]').click();
    assert.equal(await page.locator('#doc-delete-title').textContent(), 'Delete "Lost drawing"?');
    await page.click('#doc-delete-dialog [data-doc-close]');
    assert.ok(!calls.some(c => c.path === '/documents/delete'), 'Keep it sends nothing');
    await page.locator('#doc-view tbody tr', { hasText:'Lost drawing' }).locator('[data-doc-delete]').click();
    await shot('1440-delete');
    await page.click('#doc-delete-confirm');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === 'Document deleted');
    assert.deepEqual(JSON.parse(calls.find(c => c.path === '/documents/delete').body), { id:15 });
    assert.equal(await page.locator('#doc-view tbody tr', { hasText:'Lost drawing' }).count(), 0);

    // ---- Upload: types checked, titles editable, real request per file.
    await page.click('#doc-upload-open');
    assert.equal(await page.locator('#doc-upload-dialog').evaluate(d => d.open), true);
    assert.match(await page.locator('#doc-accepted').textContent(), /^Accepted: Word, Photo, Video, PDF, PowerPoint/);
    await page.setInputFiles('#doc-file-input', [
      { name:'Cooling_system-guide.pdf', mimeType:'application/pdf', buffer:Buffer.from('%PDF-1.4 cooling') },
      { name:'notes.exe', mimeType:'application/octet-stream', buffer:Buffer.from('MZ') },
      { name:'empty.pdf', mimeType:'application/pdf', buffer:Buffer.alloc(0) },
    ]);
    assert.deepEqual(await page.locator('.doc-upload-status').allTextContents(), ['Ready', 'Not accepted', 'Not accepted']);
    assert.equal(await page.locator('[data-doc-upload-title="0"]').inputValue(), 'Cooling system guide');
    assert.match(await page.locator('.doc-upload-row').nth(1).textContent(), /\.exe files cannot be uploaded/);
    assert.match(await page.locator('.doc-upload-row').nth(2).textContent(), /the file is empty/);
    assert.equal(await page.locator('#doc-upload-add').textContent(), 'Add to library');
    await page.fill('[data-doc-upload-title="0"]', 'Cooling System Maintenance Guide');
    await shot('1440-upload');
    await page.click('#doc-upload-add');
    await page.waitForFunction(() => document.getElementById('page-toast').textContent === '1 file added to the library');
    assert.equal(await page.locator('#doc-upload-dialog').evaluate(d => d.open), false);
    assert.equal((await rows())[0], 'Cooling System Maintenance Guide', 'Newest first after upload');
    // A failed upload keeps the dialog open and never says "Added".
    await page.click('#doc-upload-open');
    await page.setInputFiles('#doc-file-input', [{ name:'will-fail.pdf', mimeType:'application/pdf', buffer:Buffer.from('%PDF') }]);
    await page.click('#doc-upload-add');
    await page.locator('.doc-upload-row.is-failed').waitFor();
    assert.equal(await page.locator('#doc-upload-dialog').evaluate(d => d.open), true);
    assert.match(await page.locator('#doc-upload-message').textContent(), /could not be uploaded/);
    await page.keyboard.press('Escape');

    // ---- Someone without the Documents permission: read-only.
    await open('user');
    assert.equal(await page.locator('#doc-upload-open').isHidden(), true);
    assert.equal(await page.locator('#doc-view [data-doc-delete]').count(), 0);
    assert.equal(await page.locator('#doc-view .doc-mini-btn--warn').count(), 0, 'No Add title without permission');
    assert.match(await page.locator('#doc-foot-note').textContent(), /Only administrators and people with the Documents permission/);
    await page.locator('#doc-view tbody tr', { hasText:'User Handbook' }).click();
    assert.match(await page.locator('#doc-drawer .doc-lock').textContent(), /Only administrators and people with the Documents permission can rename or delete documents/);
    assert.equal(await page.locator('#doc-drawer [data-doc-rename], #doc-drawer [data-doc-delete]').count(), 0);
    await page.keyboard.press('Escape');
    // A technician granted the Documents permission can manage files.
    await open('user', ['documents.manage']);
    assert.equal(await page.locator('#doc-upload-open').isVisible(), true);
    assert.ok(await page.locator('#doc-view [data-doc-delete]').count() > 0);

    // ---- Layout at 1920 / 1366 / 1000 / 390.
    for (const [w, h] of [[1920, 1080], [1366, 768], [1000, 800], [390, 844]]) {
      await page.setViewportSize({ width:w, height:h });
      await page.waitForTimeout(300);
      const layout = await page.evaluate(() => {
        const lib = document.querySelector('.doc-library').getBoundingClientRect();
        const rail = document.querySelector('.doc-rail').getBoundingClientRect();
        const screen = document.getElementById('documents-screen');
        const actions = [...document.querySelectorAll('#doc-view tbody tr .doc-row-actions')].map(a => a.getBoundingClientRect().right);
        return { side:rail.left >= lib.right - 1, below:rail.top >= lib.bottom - 1, overflow:screen.scrollWidth > screen.clientWidth, actionsRight:Math.max(...actions), libRight:lib.right };
      });
      assert.equal(w > 1200 ? layout.side : layout.below, true, `${w}px: side panels ${w > 1200 ? 'beside' : 'below'} the library`);
      assert.equal(layout.overflow, false, `${w}px: no sideways page overflow`);
      assert.ok(layout.actionsRight <= layout.libRight + 1, `${w}px: Actions column is not cut off`);
      await shot(`${w}-list`);
    }
    // Phone: drawer full width.
    await page.locator('#doc-view tbody tr').first().click();
    const drawer = await page.locator('#doc-drawer').boundingBox();
    assert.ok(drawer.width >= 389, 'Drawer is full width on a phone');
    await shot('390-drawer');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#sidebar-toggle').isVisible(), true, 'Menu button opens the drawer');

    assert.deepEqual(errors, []);
    console.log('PASS documents: real counts, newest-first + undated last, placeholders (banner, chip, Add title, rename), missing file, built-in file protected, tabs + stat cards + search highlight + / shortcut + sort + grid (remembered), drawer (keyboard, facts, focus return), delete confirm, upload (type/empty checks, editable titles, failure kept open), read-only without permission, documents.manage holder, 1920/1366/1000/390');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
