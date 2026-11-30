/* Interaction checks against the actual HTML/script, with a deterministic API fixture. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { JSDOM } = require(process.env.JSDOM_MODULE || "../web/node_modules/jsdom");
const root = path.resolve(__dirname, "..");
const pause = () => new Promise(resolve => setImmediate(resolve));

async function main() {
  const dom = new JSDOM(fs.readFileSync(path.join(root, "web/index.html"), "utf8"), { url: "http://localhost:8030", runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  window.HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new window.Event("close")); };
  window.HTMLMediaElement.prototype.play = function () { return Promise.resolve(); };
  // jsdom has no CSS.escape; the fixture ids need no escaping.
  window.CSS = window.CSS || {}; window.CSS.escape = window.CSS.escape || (value => String(value));
  window.HTMLMediaElement.prototype.pause = function () {};
  window.HTMLMediaElement.prototype.load = function () {};
  let tags = [{ id: "tag-1", name: "Cooling System", video_count: 1 }, { id: "tag-2", name: "Inspection", video_count: 1 }, { id: "tag-3", name: "Unused", video_count: 0 }];
  let folders = [{ id: "folder-1", name: "Engine room", video_count: 1 }, { id: "folder-2", name: "Empty folder", video_count: 0 }];
  let videos = [{ id: "video-1", name: "Main Engine Cooling Inspection", tags: tags.slice(0, 2), description: "Cooling pressure and leakage", type: "mp4", subsystem: "Engine", folder_id: "folder-1", folder: "Engine room", url: "/static/procedure-videos/cooling.mp4" },
                { id: "video-2", name: "Existing tagless video", description: "", tags: [], type: "webm", folder_id: "", folder: "", url: "/static/procedure-videos/legacy.webm" }];
  const requests = [];
  let failNextEdit = false, holdNextList = false, heldList = null;
  window.fetch = async (raw, options = {}) => {
    requests.push({ url: raw, ...options });
    const url = new URL(raw, window.location.href);
    const respond = (status, data) => ({ status, ok: status < 400, json: async () => structuredClone(data) });
    if (url.pathname === "/reference/gallery/videos") {
      const selected = (url.searchParams.get("tags") || "").split(",").filter(Boolean);
      const search = (url.searchParams.get("search") || "").toLowerCase();
      const filtered = videos.filter(video => selected.every(id => video.tags.some(tag => tag.id === id)) && [video.name, video.description, ...video.tags.map(tag => tag.name)].join(" ").toLowerCase().includes(search));
      if (holdNextList) { holdNextList = false; return new Promise(resolve => heldList = () => resolve(respond(200, { videos: filtered }))); }
      return respond(200, { success: true, videos: filtered });
    }
    if (url.pathname === "/reference/gallery/video-folders") return respond(200, { success: true, folders });
    if (url.pathname === "/reference/gallery/video-tags") {
      if (options.method === "POST") {
        const { name } = JSON.parse(options.body);
        const tag = { id: "tag-" + (tags.length + 1), name, video_count: 0 };
        tags.push(tag);
        return respond(201, { success: true, tag });
      }
      return respond(200, { success: true, tags });
    }
    if (url.pathname.startsWith("/reference/gallery/video-tags/")) {
      const id = url.pathname.split("/").pop();
      const tag = tags.find(tag => tag.id === id);
      if (options.method === "PATCH") {
        tag.name = JSON.parse(options.body).name;
        videos.forEach(video => video.tags.forEach(item => { if (item.id === id) item.name = tag.name; }));
        return respond(200, { success: true, tag });
      }
      if (url.searchParams.get("force") !== "true" && videos.some(video => video.tags.some(item => item.id === id))) return respond(422, { detail: "This tag is in use. Remove it from its videos first." });
      tags = tags.filter(tag => tag.id !== id);
      videos.forEach(video => { video.tags = video.tags.filter(item => item.id !== id); });
      return respond(200, { success: true });
    }
    if (url.pathname.startsWith("/reference/gallery/videos/")) {
      const id = url.pathname.split("/").pop();
      const video = videos.find(video => video.id === id);
      if (!video) return respond(404, { detail: "Video not found" });
      if (options.method === "PATCH") {
        if (failNextEdit) { failNextEdit = false; return respond(500, { detail: "Save failed" }); }
        const body = JSON.parse(options.body);
        video.name = body.name; video.description = body.description;
        if (body.folder !== undefined) {
          let folder = folders.find(item => item.name.toLowerCase() === body.folder.toLowerCase());
          if (body.folder && !folder) { folder = { id: "folder-" + (folders.length + 1), name: body.folder, video_count: 0 }; folders.push(folder); }
          video.folder_id = folder?.id || ""; video.folder = folder?.name || "";
        }
        video.tags = body.tags.map(name => {
          let tag = tags.find(tag => tag.name.toLowerCase() === name.toLowerCase());
          if (!tag) { tag = { id: "tag-" + (tags.length + 1), name, video_count: 1 }; tags.push(tag); }
          return { ...tag };
        });
        return respond(200, { success: true, video });
      }
      return respond(200, { success: true, video });
    }
    return respond(404, {});
  };
  const context = dom.getInternalVMContext();
  vm.runInContext(fs.readFileSync(path.join(root, "web/script.js"), "utf8").replace(/boot\(\);\s*$/, ""), context);
  const run = source => vm.runInContext(source, context);
  const doc = window.document;
  const byId = id => doc.getElementById(id);
  const settle = async () => { await pause(); await pause(); };
  const input = (el, value) => { el.value = value; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const key = (el, value) => el.dispatchEvent(new window.KeyboardEvent("keydown", { key: value, bubbles: true, cancelable: true }));
  const style = doc.createElement("style");
  style.textContent = fs.readFileSync(path.join(root, "web/professional.css"), "utf8");
  doc.head.appendChild(style);
  try {
    doc.body.classList.add("app-shell-active");
    byId("app").style.display = "flex";
    run('currentUser = { username: "reader", role: "user", token: "reader-token", permissions: [] };');
    await run('switchRefMedia("videos")'); await settle();
    const videoCards = () => doc.querySelectorAll("#reference-video-grid .vl-video").length;
    const change = (el, value) => { el.value = value; el.dispatchEvent(new window.Event("change", { bubbles: true })); };
    assert.equal(byId("reference-video-upload-open-btn").hidden, true);
    assert.equal(byId("reference-video-tags-manage").hidden, true);
    // Folder list first: two folders plus the videos that are not in one.
    assert.deepEqual([...doc.querySelectorAll("#vl-folder-grid .vl-folder b")].map(b => b.textContent), ["Engine room", "Empty folder", "Not in a folder"]);
    assert.equal(byId("reference-video-count").textContent, "2 videos");
    assert.equal(byId("vl-video-crumb").hidden, true);
    run("openReferenceVideoUpload()");
    assert.equal(byId("reference-video-upload-card").open, false, "Technicians cannot open the upload window");

    // Search and the tag filter work across folders, in the browser.
    change(byId("reference-video-tag-filter"), "tag-1");
    assert.equal(videoCards(), 1);
    assert.equal(byId("vl-video-title").textContent, "Search results");
    assert.equal(doc.querySelector(".vl-video-folder").textContent, "In Engine room");
    assert.deepEqual([...byId("reference-video-tag-filter").options].map(o => o.textContent), ["All tags", "Cooling System", "Inspection"], "Unused tags are not offered");
    change(byId("reference-video-tag-filter"), "");
    input(byId("reference-video-search"), "does not exist");
    assert.ok(byId("reference-video-grid").textContent.includes("No video matches your search"));
    input(byId("reference-video-search"), "leakage");
    assert.equal(videoCards(), 1);
    input(byId("reference-video-search"), "engine room");
    assert.equal(videoCards(), 1, "Folder names are searchable");
    byId("vl-video-back").click();
    assert.equal(byId("reference-video-search").value, "");
    assert.equal(byId("vl-folder-grid").hidden, false);
    doc.querySelector('[data-video-folder="folder-2"]').click();
    assert.ok(byId("reference-video-grid").textContent.includes("Ask an administrator to add videos."));
    assert.equal(byId("vl-video-add-here").hidden, true);
    byId("vl-video-back").click();

    // Untrusted metadata stays text, and many topics stay compact on a card.
    const originalName = videos[0].name;
    const originalTags = videos[0].tags;
    videos[0].name = '<img src=x onerror="alert(1)"> ' + "Long title ".repeat(12);
    videos[0].tags = Array.from({ length: 7 }, (_, index) => ({ id: "many-" + index, name: "Topic " + index }));
    await run("loadReferenceVideos()");
    doc.querySelector('[data-video-folder="folder-1"]').click();
    const longCard = doc.querySelector('[data-video-id="video-1"]');
    assert.ok(longCard.querySelector(".vl-video-body > b").textContent.includes("<img"));
    assert.equal(longCard.querySelector(".vl-video-body > b img"), null);
    assert.equal(longCard.querySelectorAll(".video-tag-chip").length, 4);
    assert.equal(longCard.querySelector(".video-tag-more").textContent, "+4 more");
    assert.equal(doc.querySelectorAll("[data-video-edit]").length, 0);
    videos[0].name = originalName; videos[0].tags = originalTags;
    await run("loadReferenceVideos()");
    byId("vl-video-back").click();

    run('currentUser = { username: "admin", role: "admin", token: "admin-token", permissions: [] };');
    run('switchRefMedia("videos")'); await settle();
    assert.equal(byId("reference-video-upload-open-btn").hidden, false);
    assert.equal(byId("reference-video-tags-manage").hidden, false);
    doc.querySelector(`[data-video-folder="${run("VL_NO_FOLDER")}"]`).click();
    assert.equal(byId("vl-video-add-here").hidden, true, "No upload into the not-in-a-folder group");
    assert.equal(byId("reference-video-upload-open-btn").hidden, true);
    doc.querySelector('[data-video-id="video-2"] [data-video-edit]').click();
    assert.equal(byId("reference-video-upload-card").open, true);
    assert.equal(byId("reference-video-upload-title").textContent, "Edit video");
    assert.equal(byId("reference-video-upload-file-name").textContent, "Replace the video file (optional)");
    assert.equal(byId("reference-video-upload-name").value, "Existing tagless video");
    assert.equal(byId("reference-video-folder").value, "", "Starts in no folder");
    // "+ tag" suggestions narrow as you type; picking one adds it.
    assert.equal(byId("reference-video-tag-suggestions").querySelectorAll("button").length, 3);
    input(byId("reference-video-tag-input"), "cool");
    assert.deepEqual([...byId("reference-video-tag-suggestions").querySelectorAll("button")].map(b => b.textContent), ["+ Cooling System"]);
    byId("reference-video-tag-suggestions").querySelector("button").click();
    assert.equal(byId("reference-video-tag-chips").textContent, "Cooling System×");
    input(byId("reference-video-tag-input"), "COOLING SYSTEM"); key(byId("reference-video-tag-input"), "Enter");
    assert.equal(byId("reference-video-tag-chips").children.length, 1, "Same tag in another case is not added twice");
    input(byId("reference-video-tag-input"), "New Topic"); key(byId("reference-video-tag-input"), ",");
    assert.equal(byId("reference-video-tag-chips").children.length, 2);
    key(byId("reference-video-tag-input"), "Backspace");
    assert.equal(byId("reference-video-tag-chips").children.length, 1);
    input(byId("reference-video-tag-input"), "inspection"); key(byId("reference-video-tag-input"), "Enter");
    assert.equal(byId("reference-video-tag-chips").textContent, "Cooling System×Inspection×", "Existing spelling reused");
    byId("reference-video-tag-chips").querySelector("button").click();
    input(byId("reference-video-tag-input"), "Pending Topic");
    byId("reference-video-description").value = "Edited without uploading";
    change(byId("reference-video-folder"), "__new");
    assert.equal(byId("reference-video-folder-new").hidden, false);
    byId("reference-video-upload-btn").click(); await settle();
    assert.equal(byId("reference-video-upload-message").textContent, "Enter a name for the new folder.");
    byId("reference-video-folder-new").value = "Legacy clips";
    byId("reference-video-upload-btn").click(); await settle(); await settle();
    const patch = requests.find(req => req.method === "PATCH" && req.url.endsWith("/videos/video-2"));
    assert.deepEqual(JSON.parse(patch.body), { name: "Existing tagless video", description: "Edited without uploading", tags: ["Inspection", "Pending Topic"], folder: "Legacy clips" });
    assert.equal(patch.headers.Authorization, "Bearer admin-token");
    assert.equal(byId("reference-video-upload-card").open, false);
    assert.equal(byId("page-toast").textContent, "Video moved to Legacy clips");
    assert.equal(requests.filter(req => /\/upload$|\/file$/.test(req.url)).length, 0, "No file sent when none was chosen");
    assert.equal(videos[1].url, "/static/procedure-videos/legacy.webm");

    byId("vl-video-back").click();
    doc.querySelector('[data-video-folder="folder-3"]').click();
    doc.querySelector('[data-video-id="video-2"] [data-video-edit]').click();
    failNextEdit = true;
    byId("reference-video-upload-btn").click(); await settle();
    assert.equal(byId("reference-video-upload-message").textContent, "Save failed");
    assert.equal(byId("reference-video-upload-card").open, true, "The window stays open after an error");
    assert.equal(byId("reference-video-upload-btn").disabled, false);
    byId("reference-video-upload-cancel-btn").click();
    assert.equal(byId("reference-video-upload-card").open, false);

    // Tag manager: inline rename, then Remove asks before taking a used tag off every video.
    byId("reference-video-tags-manage").click(); await settle();
    assert.equal(byId("video-tags-dialog").open, true);
    const row = id => byId("video-tags-list").querySelector(`[data-tag-id="${id}"]`);
    row("tag-1").querySelector("[data-tag-rename]").click();
    assert.equal(doc.activeElement.id, "video-tag-rename");
    row("tag-1").querySelector("[data-tag-cancel]").click();
    assert.equal(byId("video-tag-rename"), null);
    row("tag-1").querySelector("[data-tag-rename]").click();
    byId("video-tag-rename").value = "Cooling Circuit";
    key(byId("video-tag-rename"), "Enter"); await settle(); await settle();
    assert.equal(tags[0].name, "Cooling Circuit");
    assert.equal(videos[0].tags[0].name, "Cooling Circuit");
    assert.equal(byId("video-tags-status").textContent, "Tag renamed to Cooling Circuit");
    byId("video-tag-create-name").value = "Created Tag";
    byId("video-tag-create-form").dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true })); await settle(); await settle();
    assert.ok(tags.some(tag => tag.name === "Created Tag"));
    assert.equal(byId("video-tags-status").textContent, "Tag added: Created Tag");
    byId("video-tag-create-name").value = "created tag";
    byId("video-tag-create-form").dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
    assert.equal(byId("video-tags-status").textContent, "That tag already exists.");
    row("tag-1").querySelector("[data-tag-remove]").click();
    assert.equal(row("tag-1").querySelector("[data-tag-remove]").textContent, "Confirm remove");
    assert.ok(tags.some(tag => tag.id === "tag-1"), "First press only asks");
    row("tag-1").querySelector("[data-tag-remove]").click(); await settle(); await settle();
    assert.ok(!tags.some(tag => tag.id === "tag-1"));
    assert.ok(requests.some(req => req.method === "DELETE" && req.url.endsWith("/video-tags/tag-1?force=true")));
    assert.ok(!videos[0].tags.some(tag => tag.id === "tag-1"), "Taken off its video");
    input(byId("video-tags-search"), "nothing");
    assert.ok(byId("video-tags-list").textContent.includes("No tags found"));
    byId("video-tags-close").click();
    byId("vl-video-back").click();
    doc.querySelector('[data-video-folder="folder-1"]').click();

    const before = doc.querySelectorAll("#chat-log .msg").length;
    run('addBotMessage({response:"No matching videos", related_videos:[]})');
    assert.equal(doc.querySelectorAll(".assistant-related-videos").length, 0);
    run('addBotMessage({response:"Inspect the cooling circuit", related_videos: referenceVideosCache})');
    const section = doc.querySelector(".assistant-related-videos");
    assert.equal(section.querySelectorAll("article").length, 2);
    assert.equal(section.querySelectorAll("img").length, 2);
    assert.equal(window.getComputedStyle(section.querySelector("article")).gridTemplateColumns, "100px minmax(0,1fr) auto");
    const watch = section.querySelector("button");
    watch.click(); await settle();
    assert.equal(byId("reference-video-player").open, true);
    assert.ok(byId("reference-video-player-media").src.endsWith("/static/procedure-videos/cooling.mp4"));
    assert.equal(doc.querySelectorAll("#chat-log .msg").length, before + 2);
    byId("reference-video-player-close").click();
    assert.equal(byId("reference-video-player-media").hasAttribute("src"), false);
    assert.equal(run("videoPlayerReturnFocus"), watch);
    assert.equal(watch.isConnected, true);
    assert.equal(doc.activeElement, watch);
    const libraryWatch = doc.querySelector("[data-video-watch]");
    libraryWatch.click(); await settle();
    assert.equal(byId("reference-video-player").open, true);
    byId("reference-video-player-close").click();
    videos = videos.filter(video => video.id !== "video-1");
    watch.click(); await settle();
    assert.equal(byId("reference-video-player-status").textContent, "Video not found");
    assert.equal(byId("reference-video-player-media").hidden, true);
    byId("reference-video-player-close").click();

    // Account changes cannot revive old list responses or open media dialogs.
    holdNextList = true;
    const pending = run("loadReferenceVideos()"); await pause();
    run("resetVideoLibraryState()");
    heldList(); await pending;
    assert.equal(byId("reference-video-grid").children.length, 0);
    assert.equal(byId("vl-folder-grid").children.length, 0);
    assert.equal(byId("reference-video-player").open, false);
    assert.equal(byId("video-tags-dialog").open, false);
    console.log("PASS: library role controls, folders, search/tag filter across folders, metadata edit + move to a new folder, tag reuse/suggestions/keyboard, inline rename, two-step remove, errors, recommendation cards, shared playback, deleted videos, and stale account responses.");
  } finally { dom.window.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
