/* Browser checks of the Assistant answer card with fixture APIs; no user data
   is written. Procedure steps must always render as one vertical column, one
   step per row, on every answer path and at every width -- even if another
   stylesheet styles generic "steps", ol or li elements as a grid. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../web/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'web/script.js'), 'utf8').replace(/boot\(\);\s*$/, '');

const workAnswer = {
  success:true, conversation_id:'answer-fixture', language:'en', audio_pending:false,
  response:'1. Check the RPG / PCR cabinet.\n2. Remove and re-insert the DRC.\n3. Replace it with OBS.',
  work_answer:{
    version:1, answer_type:'procedure', title:'How to replace Digital Receiver Card (DRC)', summary:'Follow these steps in order.',
    steps:[
      { number:1, instruction:'Check the RPG / PCR cabinet.' },
      { number:2, instruction:'Remove and re-insert the DRC (Digital Receiver Card) after cleaning with a lint-free cloth.', expected_result:'Handle the card by its edges only.' },
      { number:3, instruction:'If the DRC is not functioning, replace it with OBS as per the replacement procedure shared in Corrective Maintenance.' },
      { number:4, instruction:'Confirm the DRC status LED is green.' },
    ],
    safety_notices:['Switch off and isolate the power before opening the cabinet.'],
    tools:['Lint-free cloth', 'Anti-static wrist strap'],
    verification_checks:['Confirm the DRC status LED is green after re-insertion.'],
    sources:[{ name:'Technical Manual Part II ASR#6' }],
    work_record:{ eligible:true }, visual_guide:{ eligible:false },
  },
  related_videos:[],
};
const fixedFault = { success:true, conversation_id:'answer-fixture', is_fixed_fault:true, audio_pending:false,
  response:'FSU Global Failure:\n1. Check the FSU power supply.\n2. Reseat the FSU card.\n3. Replace the FSU if the alarm persists.' };

// A deliberately hostile layer: if any generic rule could turn the list into a
// grid or a row, this would expose it.
const hostileCss = `.steps, ol, ol li, .msg ol { display:grid !important; grid-template-columns:repeat(3,1fr) !important; }
ol { display:flex !important; flex-direction:row !important; } li { float:left !important; width:30% !important; }`;

async function stepRows(page) {
  return page.locator('#chat-log .msg.bot').last().locator('.assistant-procedure-list').evaluate(list => {
    const cs = getComputedStyle(list);
    const rows = [...list.children].map(li => { const r = li.getBoundingClientRect(); return { tag:li.tagName, left:Math.round(r.left), top:Math.round(r.top), bottom:Math.round(r.bottom), width:Math.round(r.width) }; });
    const inner = list.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
    return { display:cs.display, columns:cs.gridTemplateColumns, className:list.className, rows, inner:Math.round(inner) };
  });
}

function assertVertical(result, expected, label) {
  assert.equal(result.className, 'assistant-procedure-list', `${label}: list uses its own class`);
  assert.equal(result.display, 'block', `${label}: list is a block, never a grid or flex row`);
  assert.equal(result.rows.length, expected, `${label}: one row per step`);
  result.rows.forEach((row, i) => {
    assert.equal(row.tag, 'LI');
    assert.equal(row.left, result.rows[0].left, `${label}: step ${i + 1} starts in the same column`);
    assert.ok(Math.abs(row.width - result.inner) <= 1, `${label}: step ${i + 1} spans the full list width (${row.width} vs ${result.inner})`);
    if (i) assert.ok(row.top >= result.rows[i - 1].bottom, `${label}: step ${i + 1} sits below step ${i}`);
  });
}

async function main() {
  const browser = await chromium.launch({ channel:process.env.NAVIKA_BROWSER || 'msedge', headless:true });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  let nextAnswer = workAnswer;
  const saved = [];
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/static/script.js') return route.fulfill({ contentType:'application/javascript', body:script });
    if (url.pathname === '/' || url.pathname.startsWith('/static/')) return route.continue();
    let body = { success:true };
    if (url.pathname === '/ask') body = nextAnswer;
    if (url.pathname === '/usb/bridge/status') body = { connected:true, device_name:'Quest 3S' };
    if (url.pathname === '/visual-guides/resolve') body = { success:true, available:false };
    if (url.pathname === '/logbook/add') { saved.push(route.request().postDataJSON()); body = { success:true, message:'Entry saved' }; }
    if (url.pathname === '/logbook/list') { const req = route.request().postDataJSON(); const b = { count:0, sl_nos:[] };
      body = { success:true, entries:[], summary:{ month:req.month, year:req.year, brought_forward:b, occurred:b, rectified:b, outstanding:b } }; }
    if (url.pathname === '/assistant/conversations') body = route.request().method() === 'POST' ? { id:'answer-fixture', title:'New conversation', messages:[] } : { conversations:[] };
    return route.fulfill({ contentType:'application/json', body:JSON.stringify(body) });
  });
  const ask = async (question, answer) => {
    nextAnswer = answer;
    const count = await page.locator('#chat-log .msg.bot:not(.assistant-thinking)').count();
    await page.fill('#question-input', question);
    await page.click('#send-btn');
    await page.waitForFunction(n => document.querySelectorAll('#chat-log .msg.bot:not(.assistant-thinking)').length > n, count);
  };
  try {
    await page.goto(process.env.NAVIKA_PREVIEW_URL || 'http://127.0.0.1:8030');
    await page.evaluate(async () => {
      currentUser = { username:'answer-fixture', role:'admin', token:'fixture-only', permissions:[] };
      loadingScreen.style.display = 'none';
      showScreen('app');
      await initializeAssistantHistory();
    });
    // Welcome: three starting points ("Show me visually" removed). Send waits for text.
    assert.deepEqual(await page.locator('.assistant-quick-prompts button b').allTextContents(), ['Diagnose a fault', 'Plan maintenance', 'Find a procedure']);
    assert.equal(await page.locator('#send-btn').isDisabled(), true, 'Send is disabled while the box is empty');
    // Shift+Enter adds a line; Enter sends.
    await page.fill('#question-input', 'First line');
    assert.equal(await page.locator('#send-btn').isDisabled(), false);
    await page.locator('#question-input').press('Shift+Enter');
    assert.equal(await page.inputValue('#question-input'), 'First line\n');
    await page.fill('#question-input', 'How to replace Digital Receiver Card (DRC)');
    nextAnswer = workAnswer;
    await page.locator('#question-input').press('Enter');
    await page.waitForFunction(() => document.querySelectorAll('#chat-log .msg.bot:not(.assistant-thinking)').length === 1);
    assert.equal(await page.inputValue('#question-input'), '');
    await ask('How do I fix FSU Global Failure?', fixedFault);

    for (const [width, height] of [[1920,1080],[1366,768],[900,768],[390,844]]) {
      await page.setViewportSize({ width, height });
      const cards = page.locator('#chat-log .msg.bot:not(.assistant-thinking)');
      for (const [index, expected, label] of [[0, 4, 'work answer'], [1, 3, 'fixed fault']]) {
        const result = await cards.nth(index).locator('.assistant-procedure-list').evaluate(list => {
          const cs = getComputedStyle(list);
          const rows = [...list.children].map(li => { const r = li.getBoundingClientRect(); return { tag:li.tagName, left:Math.round(r.left), top:Math.round(r.top), bottom:Math.round(r.bottom), width:Math.round(r.width) }; });
          const inner = list.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
          return { display:cs.display, className:list.className, rows, inner:Math.round(inner) };
        });
        assertVertical(result, expected, `${label} ${width}px`);
      }
      // No sideways scrolling at any width.
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${width}px: no horizontal overflow`);
    }

    await page.setViewportSize({ width:1440, height:900 });
    const first = page.locator('#chat-log .msg.bot:not(.assistant-thinking)').first();

    // Follow-up questions under each answer send that question.
    assert.deepEqual(await page.locator('.assistant-followups').first().locator('button').allTextContents(), ['If it does not work', 'Circuit diagram', 'Spare in stock']);
    const before = await page.locator('#chat-log .msg.user').count();
    nextAnswer = workAnswer;
    await page.locator('.assistant-followups').first().locator('button', { hasText:'Circuit diagram' }).click();
    await page.waitForFunction(n => document.querySelectorAll('#chat-log .msg.user').length > n && !assistantBusy, before);
    assert.match(await page.locator('#chat-log .msg.user').last().textContent(), /^Show me the circuit diagram/);

    // Options: hide the Visual Guide button; the choice is remembered.
    await page.click('#assistant-voice-toggle');
    assert.equal(await page.locator('#assistant-voice-settings').isVisible(), true);
    await page.locator('label.assistant-toggle', { hasText:'Send to Visual Guide' }).click();
    assert.equal(await first.locator('.visual-guide-launch').isVisible(), false);
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#assistant-voice-settings').isVisible(), false);
    assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem('navika_assistant_options')).guide), false);
    await page.click('#assistant-voice-toggle');
    await page.locator('label.assistant-toggle', { hasText:'Send to Visual Guide' }).click();
    await page.mouse.click(700, 300);
    assert.equal(await page.locator('#assistant-voice-settings').isVisible(), false, 'Options close on an outside click');
    assert.equal(await first.locator('.visual-guide-launch').isVisible(), true);

    // Visual guide ready: live headset status; closes with X, outside click, Escape and Not now.
    for (const close of ['x', 'outside', 'escape', 'not-now']) {
      await first.locator('.visual-guide-launch').click();
      await page.waitForSelector('#visual-guide-choice-overlay:not([hidden])');
      await page.waitForFunction(() => document.getElementById('visual-guide-device').dataset.state === 'ready');
      assert.equal(await page.locator('#visual-guide-device-text').textContent(), 'Quest 3S connected and ready');
      if (close === 'x') await page.click('#visual-guide-close-btn');
      if (close === 'outside') await page.mouse.click(30, 30);
      if (close === 'escape') await page.keyboard.press('Escape');
      if (close === 'not-now') await page.click('#visual-guide-cancel-btn');
      assert.equal(await page.locator('#visual-guide-choice-overlay').isHidden(), true, `Visual guide closes with ${close}`);
    }

    // Record work: four steps, prefilled from the answer; Save as draft keeps it a draft.
    await first.locator('.work-record-launch').click();
    await page.waitForFunction(() => document.getElementById('logbook-add-card').style.display === 'flex');
    assert.equal(await page.locator('#lb-record-note').textContent(), 'Step 1 of 4');
    assert.deepEqual(await page.locator('.lb-record-steps button').allTextContents(), ['1Details', '2Work done', '3Parts', '4Test & close-out']);
    assert.equal(await page.inputValue('#lb-add-defect'), 'How to replace Digital Receiver Card (DRC)');
    await page.click('#lb-record-next');
    assert.equal(await page.locator('#lb-record-note').textContent(), 'Step 2 of 4');
    assert.match(await page.inputValue('#lb-add-action'), /^1\. Check the RPG \/ PCR cabinet\.\n2\. Remove and re-insert/);
    await page.click('#lb-record-back');
    await page.selectOption('#lb-add-work-status', 'Completed');
    await page.click('#lb-add-draft-btn');
    await page.waitForFunction(() => document.getElementById('logbook-add-card').style.display === 'none');
    assert.equal(saved.length, 1);
    assert.equal(saved[0].work_status, 'Draft', 'Save as draft stores a draft');
    assert.equal(saved[0].record_type, 'maintenance', 'replacement work is recorded as maintenance, not a defect');
    await page.evaluate(() => showScreen('app'));

    // Stays vertical even under hostile generic "steps"/ol/li rules.
    await page.setViewportSize({ width:1366, height:768 });
    await page.addStyleTag({ content:hostileCss });
    assertVertical(await stepRows(page), 4, 'with hostile .steps/ol/li rules');

    // Answer card content and actions.
    const card = first;
    assert.equal(await card.locator('.assistant-block-head b').first().textContent(), 'Safety checks');
    assert.equal(await card.locator('.assistant-procedure-block .assistant-block-head b').textContent(), 'Procedure · 4 steps');
    assert.equal(await card.locator('.assistant-procedure-text p').first().textContent(), 'Handle the card by its edges only.');
    assert.deepEqual(await card.locator('.assistant-tool-card b').allTextContents(), ['Lint-free cloth', 'Anti-static wrist strap']);
    assert.equal(await card.locator('.work-record-launch').isVisible(), true);
    assert.equal(await card.locator('.assistant-message-time').count(), 1, 'Reply shows when it was answered');
    assert.equal(await page.locator('#chat-log .msg.user .assistant-message-time').count(), 3, 'Questions show when they were asked');
    await card.locator('.assistant-tool-card').first().click();
    await page.waitForFunction(() => !document.getElementById('tool-detail-overlay').hidden);
    await page.keyboard.press('Escape');

    // ---- Related resources: each answer shows only the sections it carries.
    const repeatLast = 'Finally, check whether the critical BITE failure is still present. If it persists, contact the OEM.';
    const generic = 'Complete this step before continuing.';
    const lastBot = () => page.locator('#chat-log .msg.bot:not(.assistant-thinking)').last();
    // A saved answer from before the fix: sub-lists restart at 1, a generic note
    // under every step, and the closing blocks repeat the last step.
    await ask('How do I switch off the system?', { ...workAnswer, work_answer:{ ...workAnswer.work_answer,
      steps:[{ number:1, instruction:'Power OFF PAU I.', expected_result:generic }, { number:1, instruction:'Switch off the drier.', expected_result:generic },
             { number:2, instruction:'Disconnect the dryer.', expected_result:generic }, { number:3, instruction:repeatLast, expected_result:'Record the observed result before continuing.' }],
      safety_notices:[], tools:[], verification_checks:[repeatLast], escalation_rule:repeatLast },
      related_resources:{ order:['safety', 'videos'], primary:'procedure', sections:{
        safety:{ items:[{ requirement:'POWER MUST BE SWITCHED OFF before servicing the equipment', warning:'High voltages endanger life' }], total:1, view_all:{ screen:'safety-library' } },
        videos:{ items:[{ id:'video-1', name:'Switching On Off Procedure', tags:[] }], total:1, view_all:{ screen:'visual-library', media:'videos', query:'' } } } } });
    let answerCard = lastBot();
    assert.deepEqual(await answerCard.locator('.assistant-procedure-number').allTextContents(), ['1', '2', '3', '4'], 'steps are numbered in reading order');
    assert.equal(await answerCard.getByText(generic).count(), 0, 'the generic note is never shown');
    assert.equal(await answerCard.locator('.work-answer-checks, .work-answer-escalation').count(), 0, 'closing blocks never repeat a step');
    assert.equal(await answerCard.locator('.work-answer-safety li').count(), 1, 'library safety check is shown');
    assert.ok(await answerCard.evaluate(el => {
      const safety = el.querySelector('.work-answer-safety'), steps = el.querySelector('.assistant-procedure-block');
      return Boolean(safety.compareDocumentPosition(steps) & Node.DOCUMENT_POSITION_FOLLOWING);
    }), 'safety checks come before the steps');
    assert.equal(await answerCard.locator('.assistant-related-videos:not(.assistant-related-pictures):not(.assistant-related-spares)').count(), 1, 'related videos keep their section');
    assert.equal(await answerCard.locator('.assistant-related-pictures, .assistant-related-spares').count(), 0, 'no unrequested sections');

    // A diagram request: pictures only, in the Visual Library tile, enlarging in the viewer.
    await ask('Show me the circuit diagram', { success:true, conversation_id:'answer-fixture', language:'en', audio_pending:false,
      response:'No circuit diagram of the FSU was found in the picture library. These are the nearest pictures of the FSU.',
      work_answer:{ version:1, answer_type:'reference', title:'Show me the circuit diagram', summary:'No circuit diagram of the FSU was found in the picture library. These are the nearest pictures of the FSU.',
        steps:[], safety_notices:[], tools:[], verification_checks:[], sources:[], work_record:{ eligible:false }, visual_guide:{ eligible:false } },
      related_videos:[],
      related_resources:{ order:['pictures'], primary:'diagram', sections:{ pictures:{ kind:'subject_only', total:1,
        items:[{ name:'Frequency Synthesizer Unit FSU Replacement', manual:'3D-ASR Installation Manual', category:'3D-ASR_Installation_Manual_images',
                 url:'/static/Processed_Dataset/fixture.png', thumbnail_url:'/library/images/thumbnail?url=fixture', provenance:{ source:'default' } }],
        view_all:{ screen:'visual-library', query:'fsu', category:'3D-ASR_Installation_Manual_images' } } } } });
    answerCard = lastBot();
    assert.equal(await answerCard.locator('.assistant-related-pictures .vl-tile').count(), 1);
    assert.match(await answerCard.locator('.assistant-related-pictures .related-videos-heading > span').textContent(), /^Nearest pictures/);
    assert.equal(await answerCard.locator('.assistant-related-pictures .vl-tile small').textContent(), '3D-ASR Installation Manual');
    assert.equal(await answerCard.locator('.assistant-related-videos').count(), 1, 'only the pictures section is shown');
    await answerCard.locator('.assistant-related-pictures .vl-tile').click();
    await page.waitForFunction(() => getComputedStyle(document.getElementById('lightbox-overlay')).display === 'flex');
    await page.keyboard.press('Escape');

    // A spare request: the part with stock and the required quantity, nothing else.
    await ask('Do we have a spare for the 24V power supply?', { success:true, conversation_id:'answer-fixture', language:'en', audio_pending:false,
      response:'The catalogue lists it, but none are in stock.', related_videos:[],
      related_resources:{ order:['spares'], primary:'spare', sections:{ spares:{ total:1, view_all:{ screen:'spares', query:'24v power supply' },
        items:[{ id:'104100002555', name:'24V Power Supply Assembly', subsystem:'Power Supplies', required:'6', on_hand:0, status:'out', provenance:{ source:'default' } }] } } } });
    answerCard = lastBot();
    assert.equal(await answerCard.locator('.assistant-related-spares .wp-chip').textContent(), 'Out of stock');
    assert.equal(await answerCard.locator('.assistant-related-spares .assistant-tool-card small').textContent(), '104100002555 · Power Supplies · 0 in stock, 6 required');
    assert.equal(await answerCard.locator('.assistant-related-spares .assistant-tool-card').evaluate(el => el.scrollWidth <= el.clientWidth + 1), true, 'spare card content fits');
    assert.equal(await answerCard.locator('.assistant-related-pictures, .work-answer-safety').count(), 0);

    // A general question: no extra sections at all.
    await ask('What is the TCU?', { ...workAnswer, work_answer:{ ...workAnswer.work_answer, answer_type:'reference', steps:[], safety_notices:[], tools:[], verification_checks:[] },
      related_videos:[], related_resources:{ order:[], sections:{} } });
    assert.equal(await lastBot().locator('.assistant-related-videos, .work-answer-safety, .work-answer-tools').count(), 0, 'general answer has no empty or extra sections');

    // An answer saved before related resources existed still shows its videos.
    await page.evaluate(() => addBotMessage({ response:'Inspect the cooling circuit', saved_history:true,
      related_videos:[{ id:'video-1', name:'Cooling inspection', tags:[] }] }));
    assert.equal(await lastBot().locator('.assistant-related-videos .assistant-video-card').count(), 1, 'old history renders its videos');

    for (const width of [390, 1440]) {
      await page.setViewportSize({ width, height:844 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${width}px: no horizontal overflow with resource sections`);
    }

    // Follow-ups: one row, under the newest answer only; none left after a new conversation.
    await ask('How do I clean the EDR rack?', workAnswer);
    assert.equal(await page.locator('#chat-log .assistant-followups').count(), 1, 'one follow-up row in the conversation');
    assert.ok(await page.evaluate(() => {
      const bots = document.querySelectorAll('#chat-log .msg.bot:not(.assistant-thinking)');
      return bots[bots.length - 1].nextElementSibling?.classList.contains('assistant-followups');
    }), 'the follow-up row sits under the newest answer');
    await page.click('#assistant-new-chat-btn');
    await page.waitForFunction(() => !document.querySelector('#chat-log .msg'));
    assert.equal(await page.locator('#chat-log .assistant-followups').count(), 0, 'a new conversation leaves no follow-up chips behind');

    assert.deepEqual(errors, []);
    console.log('PASS assistant answer: steps stay one vertical column on both answer paths at 1920/1366/900/390 and under hostile list rules; card content, tools and actions; follow-ups, Options, Visual Guide popup, record wizard and composer; related resources show only their sections, in order, with sequential steps and no repeated blocks');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
