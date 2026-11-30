/* DOM interaction regression checks; run with JSDOM_MODULE pointing to jsdom. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { JSDOM } = require(process.env.JSDOM_MODULE || "../web/node_modules/jsdom");
const root = path.resolve(__dirname, "..");
const html = fs.readFileSync(path.join(root, "web/index.html"), "utf8");
const script = fs.readFileSync(path.join(root, "web/script.js"), "utf8").replace(/boot\(\);\s*$/, "");
const stylesheet = fs.readFileSync(path.join(root, "web/professional.css"), "utf8");
const pause = () => new Promise(resolve => setImmediate(resolve));

async function main() {
  const dom = new JSDOM(html, { url: "http://localhost:8030", runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;
  const requests = [];
  const store = new Map();
  let number = 0;
  let heldResponse = null;
  let holdNext = false;
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  window.HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new window.Event("close")); };
  window.HTMLMediaElement.prototype.pause = function () {};
  window.HTMLMediaElement.prototype.load = function () {};
  window.fetch = async (url, options = {}) => {
    requests.push({ url, ...options });
    const respond = (status, data) => ({ status, ok: status < 400, json: async () => structuredClone(data), text: async () => JSON.stringify(data) });
    if (url === "/assistant/conversations") {
      if (options.method === "POST") {
        const now = new Date().toISOString();
        const item = { id: "chat-" + ++number, user_id: "alice", title: "New conversation", created_at: now, updated_at: now, messages: [], message_count: 0 };
        store.set(item.id, item);
        return respond(201, item);
      }
      return respond(200, { conversations: [...store.values()].map(({ messages, ...summary }) => summary).reverse() });
    }
    if (url.startsWith("/assistant/conversations/")) {
      const id = url.split("/").pop();
      if (!store.has(id)) return respond(404, { detail: "Conversation not found" });
      if (options.method === "DELETE") { store.delete(id); return respond(200, { success: true }); }
      return respond(200, store.get(id));
    }
    if (url === "/ask") {
      const body = JSON.parse(options.body);
      const item = store.get(body.conversation_id);
      if (!item.messages.length) item.title = body.question;
      const timestamp = new Date().toISOString();
      const result = { response: "Saved answer for " + body.question, language: "en", audio_base64: "", conversation_id: item.id };
      item.messages.push({ id: "query-" + item.messages.length, role: "user", content: body.question, timestamp, status: "complete" });
      item.messages.push({ role: "assistant", content: result.response, timestamp, metadata: result });
      item.message_count = item.messages.length;
      if (holdNext) { holdNext = false; return new Promise(resolve => { heldResponse = () => resolve(respond(200, result)); }); }
      return respond(200, result);
    }
    return respond(404, {});
  };
  const context = dom.getInternalVMContext();
  vm.runInContext(script, context);
  const run = source => vm.runInContext(source, context);
  const doc = window.document;
  const style = doc.createElement("style");
  style.textContent = stylesheet;
  doc.head.appendChild(style);
  const setQuestion = question => { doc.getElementById("question-input").value = question; };
  try {
    run('currentUser = { username: "alice", role: "user", token: "test-token", permissions: [] };');
    doc.body.classList.add("app-shell-active");
    assert.equal(doc.getElementById("assistant-history-drawer").open, false);
    assert.equal(doc.querySelector(".assistant-layout .assistant-history"), null);
    assert.equal(window.getComputedStyle(doc.querySelector(".assistant-layout")).display, "flex");
    assert.equal(window.getComputedStyle(doc.getElementById("send-btn")).width, "106px");
    assert.equal(window.getComputedStyle(doc.getElementById("input-row")).gridTemplateColumns, "minmax(0,1fr) 42px 48px 106px");
    assert.equal(doc.getElementById("assistant-voice-settings").hidden, true);
    doc.getElementById("assistant-voice-toggle").click();
    assert.equal(doc.getElementById("assistant-voice-settings").hidden, false);
    assert.equal(doc.getElementById("assistant-voice-toggle").getAttribute("aria-expanded"), "true");
    doc.getElementById("assistant-voice-toggle").click();
    assert.equal(doc.getElementById("assistant-voice-settings").hidden, true);
    doc.getElementById("assistant-history-toggle").click();
    await pause();
    assert.equal(doc.getElementById("assistant-history-drawer").open, true);
    assert.equal(doc.getElementById("assistant-history-toggle").getAttribute("aria-expanded"), "true");
    assert.equal(doc.activeElement.id, "assistant-history-search");
    doc.getElementById("assistant-history-close").click();
    assert.equal(doc.getElementById("assistant-history-drawer").open, false);
    assert.equal(doc.getElementById("assistant-history-toggle").getAttribute("aria-expanded"), "false");
    assert.equal(doc.activeElement.id, "assistant-history-toggle");
    await run("resetAssistantConversation()");
    setQuestion("Cooling system pressure check");
    await run("sendQuestion()");
    await pause();
    const first = run("assistantConversationId");
    assert.equal(store.get(first).messages.length, 2);
    assert.equal(doc.querySelectorAll(".assistant-history-open").length, 1);
    assert.equal(doc.querySelectorAll(".assistant-history-delete").length, 0);
    assert.equal(requests.find(req => req.url === "/ask").headers.Authorization, "Bearer test-token");
    await run("resetAssistantConversation()");
    assert.equal(store.size, 2);
    assert.notEqual(run("assistantConversationId"), first);
    doc.getElementById("assistant-history-toggle").click();
    await pause();
    assert.equal(doc.getElementById("assistant-history-drawer").open, true);
    doc.querySelector(`[data-conversation-id="${first}"]`).click();
    await pause();
    await pause();
    assert.equal(doc.getElementById("assistant-history-drawer").open, false);
    assert.equal(doc.getElementById("assistant-history-toggle").getAttribute("aria-expanded"), "false");
    assert.equal(doc.activeElement.id, "question-input");
    assert.equal(doc.querySelectorAll("#chat-log .msg").length, 2);
    assert.equal(doc.querySelectorAll("#chat-log time").length, 2);
    setQuestion("What should I inspect next?");
    await run("sendQuestion()");
    await pause();
    assert.equal(store.get(first).messages.length, 4);
    assert.equal(doc.getElementById("assistant-conversation-title").textContent, "Cooling system pressure check");
    assert.equal(doc.querySelectorAll(".assistant-history-item.active").length, 1);

    // Refresh/re-login restores the persisted active ID from session storage.
    run('clearUserScopedClientState(); assistantHistoryUser = null;');
    await run("initializeAssistantHistory()");
    assert.equal(run("assistantConversationId"), first);
    assert.equal(doc.querySelectorAll("#chat-log .msg").length, 4);
    // Existing maintenance shortcuts wait for history restoration before sending.
    run("clearUserScopedClientState();");
    await run('askAiAboutMaintenanceTask({subsystem:"EDR", full_name:"Energy Distribution Rack"}, "Daily", {task_name:"Outer Cleaning"})');
    await pause();
    await pause();
    assert.equal(store.get(first).messages.length, 6);
    doc.getElementById("assistant-history-search").value = "nonexistent";
    run("renderConversationHistory()");
    assert.match(doc.getElementById("assistant-history-list").textContent, /No matching/);
    doc.getElementById("assistant-history-search").value = "";

    run('currentUser.role = "admin"; renderConversationHistory();');
    doc.querySelector(`[data-delete-id="${first}"]`).click();
    assert.equal(doc.getElementById("assistant-delete-dialog").open, true);
    assert.match(doc.getElementById("assistant-delete-description").textContent, /permanently delete/);
    doc.getElementById("assistant-delete-cancel").click();
    assert.equal(store.has(first), true);
    doc.querySelector(`[data-delete-id="${first}"]`).click();
    doc.getElementById("assistant-delete-confirm").click();
    await pause();
    await pause();
    assert.equal(store.has(first), false);
    assert.equal(run("assistantConversationId"), null);
    assert.equal(doc.querySelectorAll("#chat-log .msg").length, 0);

    // Busy state prevents duplicate sends, and a late reply cannot cross users.
    holdNext = true;
    setQuestion("Pending question");
    const pending = run("sendQuestion()");
    await pause();
    const askCount = requests.filter(req => req.url === "/ask").length;
    await run("sendQuestion()");
    assert.equal(requests.filter(req => req.url === "/ask").length, askCount);
    run('clearUserScopedClientState(); currentUser = { username: "bob", role: "user", token: "bob-token" };');
    heldResponse();
    await pending;
    assert.equal(doc.querySelectorAll("#chat-log .msg").length, 0);
    assert.equal(doc.querySelectorAll(".assistant-history-open").length, 0);
    assert.equal(doc.getElementById("assistant-delete-dialog").open, false);

    // Operational views do not present queries or assistant answers.
    run('currentUser = { username: "alice", role: "admin", token: "test-token", permissions: [] };');
    run('logbookView = "history"; syncLogbookView();');
    assert.doesNotMatch(doc.getElementById("logbook-screen").textContent, /AI troubleshooting|AI-logged|from chat|conversation history/i);
    run('currentUser.role = "user"; currentUser.permissions = ["logbook.write"]; logbookView = "all"; syncLogbookView();');
    assert.equal(doc.getElementById("logbook-new-entry-btn").hidden, false);
    run("renderConversationHistory()");
    assert.equal(doc.querySelectorAll(".assistant-history-delete").length, 0);
    console.log("PASS: top History button, drawer open/close/selection, focus, voice settings, composer columns, create/save/reopen/continue, role controls, deletion, and stale replies.");
  } finally {
    window.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
