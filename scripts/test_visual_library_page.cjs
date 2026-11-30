/* Browser checks of the Pictures & videos page. Pictures, videos, folders and
   tags are read from the running server; anything that would change data
   (picture upload, video upload/edit/replace, tag changes) is answered by
   fixtures, so the real library is not touched. Set NAVIKA_SHOTS=<dir> to
   save screenshots. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');
const BASE = process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030';
const SHOTS = process.env.NAVIKA_SHOTS || '';
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');
const writes = [];
const edited = {};

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage({ viewport:{ width:1440, height:900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  let real;
  await page.route('**/*', async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (request.method() !== 'GET' && url.pathname.startsWith('/reference/gallery/')) {
      const body = request.postData() || '';
      writes.push({ method:request.method(), path:url.pathname, search:url.search, body });
      await new Promise(r => setTimeout(r, 150));
      let reply = { success:true, message:'OK', tag:{ id:'t-new', name:'x' } };
      const edit = url.pathname.match(/^\/reference\/gallery\/videos\/([^/]+)(\/file)?$/);
      if (edit && edit[1] !== 'upload') {
        // The file reply carries what the PATCH just saved, as the server's would.
        const video = edited[edit[1]] || real.videos.find(v => v.id === edit[1]);
        const sent = edit[2] ? {} : JSON.parse(body);
        const folder = sent.folder ?? video.folder;
        reply = { success:true, video:{ ...video, ...sent, tags:video.tags, folder, folder_id:folder === video.folder ? video.folder_id : 'moved-folder' } };
        if (!edit[2]) edited[edit[1]] = reply.video; else delete edited[edit[1]];
      }
      if (url.pathname === '/reference/gallery/images/upload') {
        const c = real.categories[1];
        reply = { success:true, message:`2 pictures added to ${c.label}`, category:c.category, label:c.label, count:2 };
      }
      return route.fulfill({ contentType:'application/json', body:JSON.stringify(reply) });
    }
    return route.continue();
  });
  const shot = async name => { if (SHOTS) { await page.waitForTimeout(400); await page.screenshot({ path:path.join(SHOTS, `visual-${name}.png`) }); } };
  const toastIs = text => page.waitForFunction(t => document.getElementById('page-toast').textContent === t, text);
  const open = async role => {
    await page.evaluate(r => {
      // No token: the video list checks any token it is given, and a fixture token would sign out.
      currentUser = { username:r === 'admin' ? 'admin' : 'ajay', role:r, token:null, permissions:[] };
      loadingScreen.style.display = 'none';
      updateHeaderForUser?.();
      openLibrarySection('visual-library');
    }, role);
  };
  const noOverflow = () => page.evaluate(() => { const s = document.getElementById('visual-library-screen'); return s.scrollWidth <= s.clientWidth; });
  try {
    await page.goto(BASE);
    real = await page.evaluate(async () => ({
      categories:(await (await fetch('/reference/gallery/categories')).json()).categories,
      videos:(await (await fetch('/reference/gallery/videos')).json()).videos,
      folders:(await (await fetch('/reference/gallery/video-folders')).json()).folders,
      tags:(await (await fetch('/reference/gallery/video-tags')).json()).tags,
    }));
    assert.ok(real.folders.length >= 2, 'Run scripts/seed_video_folders.py first: the test needs real folders');
    const totalPictures = real.categories.reduce((sum, c) => sum + c.count, 0);
    await open('admin');
    await page.waitForSelector('#gallery-categories .vl-tile');
    await page.waitForFunction(n => document.getElementById('vl-count-videos').textContent === String(n), real.videos.length);
    await page.evaluate(() => document.fonts.ready);

    // ---- Header, tabs with real counts, manuals, admin "Upload pictures".
    assert.equal(await page.locator('#visual-library-screen .wp-top h1').textContent(), 'Find a picture or watch a procedure');
    assert.equal(await page.locator('[data-library-screen="visual-library"]').getAttribute('aria-current'), 'page');
    assert.equal(await page.locator('#vl-count-pictures').textContent(), String(totalPictures));
    assert.equal(await page.locator('#gallery-categories .vl-tile').count(), real.categories.length);
    assert.equal(await page.locator('#vl-pictures-upload-open').isVisible(), true);
    assert.equal(await page.locator('#reference-video-upload-open-btn').isHidden(), true, 'Upload video belongs to the Videos tab');
    await shot('1440-manuals');
    await page.fill('#gallery-manual-search', 'zzzz');
    assert.match(await page.locator('#gallery-categories .vl-empty').textContent(), /No manual matches/);
    await page.fill('#gallery-manual-search', '');
    await page.keyboard.press('Escape');
    await page.locator('body').click({ position:{ x:900, y:5 } });
    await page.keyboard.press('/');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'gallery-manual-search', '"/" jumps to search');

    // ---- A manual: count, batches, "Add pictures here" instead of the header button.
    const manual = real.categories.reduce((a, b) => (b.count > a.count ? b : a));
    await page.locator(`#gallery-categories [data-category="${manual.category}"]`).click();
    await page.waitForSelector('#gallery-grid .vl-tile');
    assert.equal(await page.locator('#gallery-current-label').textContent(), manual.label);
    assert.equal(await page.locator('#gallery-count').textContent(), `${manual.count} pictures`);
    assert.equal(await page.locator('#gallery-grid .vl-tile').count(), Math.min(60, manual.count));
    assert.equal(await page.locator('#gallery-add-here').isVisible(), true);
    assert.equal(await page.locator('#vl-pictures-upload-open').isHidden(), true);
    if (manual.count > 60) {
      await page.click('#gallery-show-more');
      assert.equal(await page.locator('#gallery-grid .vl-tile').count(), Math.min(120, manual.count));
    }
    await shot('1440-pictures');

    // ---- Viewer: name, position, previous/next, Escape, focus return.
    const tile = page.locator('#gallery-grid .vl-tile').first();
    const firstName = await tile.locator('b').textContent();
    await tile.click();
    assert.equal(await page.locator('#lightbox-eyebrow').textContent(), manual.label);
    assert.equal(await page.locator('#lightbox-caption').textContent(), firstName);
    assert.equal(await page.locator('#lightbox-prev').isDisabled(), true);
    await page.keyboard.press('ArrowRight');
    assert.match(await page.locator('#lightbox-count').textContent(), /^2 of /);
    await shot('1440-viewer');
    await page.keyboard.press('Escape');
    assert.equal(await page.evaluate(() => document.activeElement?.dataset?.index), '0', 'Focus back on the picture');

    // ---- Upload pictures from inside the manual: preselected, names, remove, new topic.
    await page.click('#gallery-add-here');
    assert.equal(await page.locator('#vl-pictures-dialog').evaluate(d => d.open), true);
    assert.equal(await page.inputValue('#vl-pictures-category'), manual.category, 'Manual preselected');
    assert.equal(await page.locator('#vl-pictures-category option').last().textContent(), 'New manual or topic…');
    assert.equal(await page.locator('#vl-pictures-submit').isDisabled(), true);
    await page.setInputFiles('#vl-pictures-file', [
      { name:'Front_panel-view.png', mimeType:'image/png', buffer:PNG },
      { name:'Rear panel.png', mimeType:'image/png', buffer:PNG },
      { name:'Spare.png', mimeType:'image/png', buffer:PNG },
      { name:'notes.txt', mimeType:'text/plain', buffer:Buffer.from('x') },
    ]);
    assert.equal(await page.locator('#vl-pictures-list .vl-upload-row').count(), 3);
    assert.equal(await page.inputValue('#vl-pictures-list [data-picture-index="0"]'), 'Front panel view', 'Name from the file');
    assert.match(await page.locator('#vl-pictures-message').textContent(), /Only JPG, PNG or WebP/);
    await page.locator('#vl-pictures-list [data-picture-remove="2"]').click();
    assert.equal(await page.locator('#vl-pictures-submit').textContent(), 'Add 2 pictures');
    await page.fill('#vl-pictures-list [data-picture-index="1"]', 'Rear panel, cover off');
    await page.selectOption('#vl-pictures-category', '__new');
    assert.equal(await page.locator('#vl-pictures-new').isVisible(), true);
    await page.click('#vl-pictures-submit');
    assert.equal(await page.locator('#vl-pictures-message').textContent(), 'Enter a name for the new manual or topic.');
    await shot('1440-upload-pictures');
    await page.selectOption('#vl-pictures-category', manual.category);
    await page.click('#vl-pictures-submit');
    await toastIs(`2 pictures added to ${real.categories[1].label}`);
    const pictureUpload = writes.at(-1);
    assert.equal(pictureUpload.path, '/reference/gallery/images/upload');
    assert.match(pictureUpload.body, new RegExp(`name="category"\\r\\n\\r\\n${manual.category}`));
    assert.match(pictureUpload.body, /\["Front panel view","Rear panel, cover off"\]/);
    await page.waitForFunction(label => document.getElementById('gallery-current-label').textContent === label, real.categories[1].label);
    assert.equal(await page.locator('#vl-pictures-dialog').evaluate(d => d.open), false);
    await page.click('#gallery-back-to-categories');

    // ---- Videos: real folder tiles, then one folder, then search across folders.
    await page.click('[data-media="videos"]');
    await page.waitForSelector('#vl-folder-grid .vl-folder');
    assert.equal(await page.locator('#vl-folder-grid .vl-folder').count(), real.folders.length + (real.videos.some(v => !v.folder_id) ? 1 : 0));
    assert.equal(await page.locator('#vl-video-crumb').isHidden(), true);
    assert.equal(await page.locator('#reference-video-count').textContent(), `${real.videos.length} videos`);
    for (const id of ['#reference-video-upload-open-btn', '#reference-video-tags-manage']) assert.equal(await page.locator(id).isVisible(), true);
    assert.equal(await page.locator('#vl-pictures-upload-open').isHidden(), true);
    const folder = real.folders.reduce((a, b) => (b.video_count > a.video_count ? b : a));
    assert.equal(await page.locator(`[data-video-folder="${folder.id}"] small`).textContent(), `${folder.video_count} ${folder.video_count === 1 ? 'video' : 'videos'}`);
    await page.waitForFunction(() => [...document.querySelectorAll('#vl-folder-grid img')].every(img => img.complete));
    await shot('1440-folders');

    await page.click(`[data-video-folder="${folder.id}"]`);
    assert.equal(await page.locator('#vl-video-title').textContent(), folder.name);
    assert.equal(await page.locator('#vl-video-hint').textContent(), `${folder.video_count} ${folder.video_count === 1 ? 'video' : 'videos'} in this folder`);
    assert.equal(await page.locator('#reference-video-grid .vl-video').count(), folder.video_count);
    assert.equal(await page.locator('#reference-video-grid .vl-video-folder').count(), 0, 'No "In folder" inside a folder');
    assert.equal(await page.locator('#vl-video-add-here').isVisible(), true);
    assert.equal(await page.locator('#reference-video-upload-open-btn').isHidden(), true);
    assert.equal(await page.getAttribute('#reference-video-search', 'placeholder'), 'Search videos in this folder');
    await page.waitForFunction(() => [...document.querySelectorAll('#reference-video-grid img')].every(img => img.complete));
    await shot('1440-folder');
    const inFolder = real.videos.find(v => v.folder_id === folder.id);
    await page.locator(`[data-video-id="${inFolder.id}"] .vl-thumb`).click();
    await page.waitForFunction(name => document.getElementById('reference-video-player-title').textContent === name, inFolder.name);
    await shot('1440-player');
    await page.keyboard.press('Escape');
    await page.click('#vl-video-back');
    assert.equal(await page.locator('#vl-folder-grid').isVisible(), true);
    assert.equal(await page.evaluate(() => document.activeElement.dataset.videoFolder), folder.id, 'Focus back on the folder');

    const word = real.videos[0].tags[0]?.name || real.videos[0].name.split(' ')[0];
    await page.fill('#reference-video-search', word);
    const expected = real.videos.filter(v => [v.name, v.description, v.folder, v.subsystem, ...v.tags.map(t => t.name)].join(' ').toLowerCase().includes(word.toLowerCase()));
    assert.equal(await page.locator('#vl-video-title').textContent(), 'Search results');
    assert.equal(await page.locator('#vl-video-hint').textContent(), 'Across all folders');
    assert.equal(await page.locator('#reference-video-grid .vl-video').count(), expected.length);
    assert.equal(await page.locator('#reference-video-grid .vl-video-folder').first().textContent(), `In ${expected[0].folder || 'Not in a folder'}`);
    await shot('1440-search');
    await page.fill('#reference-video-search', 'zzzz');
    assert.match(await page.locator('#reference-video-grid .vl-empty').textContent(), /No video matches your search/);
    await page.fill('#reference-video-search', '');
    const tag = real.tags.find(t => t.video_count);
    await page.selectOption('#reference-video-tag-filter', tag.id);
    assert.equal(await page.locator('#reference-video-grid .vl-video').count(), tag.video_count);
    await page.click('#vl-video-back');
    assert.equal(await page.inputValue('#reference-video-tag-filter'), '', 'All folders clears the tag filter');

    // ---- Edit: folder select, "+ tag" suggestions, replace file, move toast.
    await page.click(`[data-video-folder="${folder.id}"]`);
    await page.locator(`[data-video-id="${inFolder.id}"] [data-video-edit]`).click();
    assert.equal(await page.locator('#reference-video-upload-title').textContent(), 'Edit video');
    assert.equal(await page.inputValue('#reference-video-upload-name'), inFolder.name);
    assert.equal(await page.inputValue('#reference-video-folder'), folder.id, 'Its own folder selected');
    assert.equal(await page.locator('#reference-video-folder option').last().textContent(), 'New folder…');
    assert.equal(await page.locator('#reference-video-upload-file-name').textContent(), 'Replace the video file (optional)');
    assert.equal(await page.locator('#reference-video-tag-chips .vl-chip').count(), inFolder.tags.length);
    const suggestion = page.locator('#reference-video-tag-suggestions .vl-chip--add').first();
    const suggested = (await suggestion.textContent()).replace(/^\+ /, '');
    assert.ok(!inFolder.tags.some(t => t.name === suggested), 'Suggestions leave out chosen tags');
    await suggestion.click();
    assert.equal(await page.locator('#reference-video-tag-chips .vl-chip').count(), inFolder.tags.length + 1);
    await page.fill('#reference-video-tag-input', 'Torque check');
    await page.keyboard.press(',');
    assert.equal(await page.locator('#reference-video-tag-chips .vl-chip').last().textContent(), 'Torque check×');
    await page.keyboard.press('Backspace');
    assert.equal(await page.locator('#reference-video-tag-chips .vl-chip').count(), inFolder.tags.length + 1, 'Backspace removes the last tag');
    await shot('1440-edit');
    await page.click('#reference-video-upload-btn');
    await toastIs('Video updated');
    assert.equal(JSON.parse(writes.at(-1).body).folder, folder.name);

    const other = real.folders.find(f => f.id !== folder.id);
    await page.locator(`[data-video-id="${inFolder.id}"] [data-video-edit]`).click();
    await page.selectOption('#reference-video-folder', other.id);
    await page.setInputFiles('#reference-video-upload-file', { name:'new take.mp4', mimeType:'video/mp4', buffer:Buffer.from('fixture') });
    assert.equal(await page.locator('#reference-video-upload-file-name').textContent(), 'new take.mp4');
    assert.equal(await page.inputValue('#reference-video-upload-name'), inFolder.name, 'Editing keeps the name');
    await page.click('#reference-video-upload-btn');
    await toastIs(`Video moved to ${other.name}`);
    assert.deepEqual(writes.slice(-2).map(w => w.method + ' ' + w.path), [`PATCH /reference/gallery/videos/${inFolder.id}`, `POST /reference/gallery/videos/${inFolder.id}/file`]);

    // ---- Upload into this folder, and into a new folder.
    await page.click('#vl-video-add-here');
    assert.equal(await page.locator('#reference-video-upload-title').textContent(), 'Upload a video');
    assert.equal(await page.inputValue('#reference-video-folder'), folder.id, 'The open folder is preselected');
    await page.click('#reference-video-upload-btn');
    assert.equal(await page.locator('#reference-video-upload-message').textContent(), 'Enter a video name.');
    await page.setInputFiles('#reference-video-upload-file', { name:'UPS_start-up procedure.mp4', mimeType:'video/mp4', buffer:Buffer.from('fixture') });
    assert.equal(await page.inputValue('#reference-video-upload-name'), 'UPS start up procedure', 'Name taken from the file');
    await page.selectOption('#reference-video-folder', '__new');
    await page.click('#reference-video-upload-btn');
    assert.equal(await page.locator('#reference-video-upload-message').textContent(), 'Enter a name for the new folder.');
    await page.fill('#reference-video-folder-new', 'Power supply');
    await page.click('#reference-video-upload-btn');
    await toastIs('Video added to Power supply');
    assert.match(writes.at(-1).body, /name="folder"\r\n\r\nPower supply/);

    // ---- Manage tags: add, inline rename (Save/Cancel), two-step remove with force.
    await page.click('#vl-video-back');
    await page.click('#reference-video-tags-manage');
    await page.waitForSelector('#video-tags-list .vl-tag-row');
    assert.equal(await page.locator('#video-tags-list .vl-tag-row').count(), real.tags.length);
    await page.fill('#video-tag-create-name', real.tags[0].name.toUpperCase());
    await page.click('#video-tag-create-form button');
    assert.equal(await page.locator('#video-tags-status').textContent(), 'That tag already exists.');
    await page.fill('#video-tag-create-name', 'Hydraulics');
    await page.click('#video-tag-create-form button');
    await page.waitForFunction(() => document.getElementById('video-tags-status').textContent === 'Tag added: Hydraulics');
    const row = page.locator('#video-tags-list .vl-tag-row').first();
    await row.locator('[data-tag-rename]').click();
    assert.equal(await page.evaluate(() => document.activeElement.id), 'video-tag-rename');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#video-tags-dialog').evaluate(d => d.open), true, 'Escape cancels the rename only');
    assert.equal(await page.locator('#video-tag-rename').count(), 0);
    await row.locator('[data-tag-rename]').click();
    await page.fill('#video-tag-rename', 'Renamed topic');
    await page.locator('#video-tags-list [data-tag-save]').click();
    await page.waitForFunction(() => document.getElementById('video-tags-status').textContent === 'Tag renamed to Renamed topic');
    assert.equal(writes.at(-1).method, 'PATCH');
    const used = real.tags.find(t => t.video_count);
    const usedRow = page.locator(`#video-tags-list [data-tag-id="${used.id}"]`);
    await usedRow.locator('[data-tag-remove]').click();
    assert.equal(await usedRow.locator('[data-tag-remove]').textContent(), 'Confirm remove');
    assert.match(await page.locator('#video-tags-status').textContent(), new RegExp(`taken off ${used.video_count} video`));
    await shot('1440-tags');
    await usedRow.locator('[data-tag-remove]').click();
    await page.waitForFunction(() => document.getElementById('video-tags-status').textContent === 'Tag removed');
    assert.equal(writes.at(-1).method + writes.at(-1).search, 'DELETE?force=true');
    await page.click('#video-tags-done');
    assert.equal(await page.locator('#video-tags-dialog').evaluate(d => d.open), false);

    // ---- Technician: read-only.
    await open('user');
    await page.click('[data-media="videos"]').catch(() => {});
    await page.waitForSelector('#vl-folder-grid .vl-folder');
    for (const id of ['#reference-video-upload-open-btn', '#reference-video-tags-manage', '#vl-pictures-upload-open']) assert.equal(await page.locator(id).isHidden(), true, id);
    await page.click(`[data-video-folder="${folder.id}"]`);
    assert.equal(await page.locator('#vl-video-add-here').isHidden(), true);
    assert.equal(await page.locator('#reference-video-grid [data-video-edit]').count(), 0);
    await page.click('[data-media="images"]');
    await page.locator('#gallery-categories .vl-tile').first().click();
    assert.equal(await page.locator('#gallery-add-here').isHidden(), true);

    // ---- The Radar System Map uses the same viewer with its own label.
    await page.evaluate(images => { galleryCurrentImages = images; openLightbox(0, 'Antenna Array Group'); }, [{ name:'Map picture', url:real.categories[0].thumbnail }]);
    assert.equal(await page.locator('#lightbox-eyebrow').textContent(), 'Antenna Array Group');
    await page.keyboard.press('Escape');

    // ---- Layout: no sideways overflow at any width, dialogs fit a phone.
    await open('admin');
    await page.click('#gallery-back-to-categories').catch(() => {});
    for (const [w, h] of [[1920, 1080], [1366, 768], [1000, 800], [390, 844]]) {
      await page.setViewportSize({ width:w, height:h });
      await page.waitForTimeout(300);
      assert.equal(await noOverflow(), true, `${w}px: no sideways overflow`);
      await shot(`${w}`);
    }
    await page.click('[data-media="videos"]');
    await page.waitForSelector('#vl-folder-grid .vl-folder');
    assert.equal(await noOverflow(), true, '390px folders');
    await shot('390-folders');
    await page.locator('#vl-folder-grid .vl-folder').first().click();
    assert.equal(await noOverflow(), true, '390px folder');
    await shot('390-folder');
    await page.locator('#reference-video-grid [data-video-edit]').first().click();
    const box = await page.locator('#reference-video-upload-card').boundingBox();
    assert.ok(box.x >= 0 && box.x + box.width <= 390, 'Edit window fits a phone');
    await shot('390-edit');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#sidebar-toggle').isVisible(), true);

    assert.deepEqual(errors, []);
    console.log(`PASS pictures & videos: ${real.categories.length} manuals / ${totalPictures} pictures, viewer, picture upload (names, remove, type check, new topic), ${real.folders.length} folders + folder view + search across folders + tag filter, edit (+ tag suggestions, move, replace file), upload into new folder, tag manager (add, rename, two-step remove), technician read-only, 1920/1366/1000/390`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
