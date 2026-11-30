/* Ship customization: the effective layer over Platform content (see backend/ship_overrides.py).
   Only Ship Super Admin and Platform Admin reach this; the server enforces it. */
const shipContentState = { context: null, contextToken: null, category: "tools", document: "", collection: "", data: null, editing: null, busy: false, scope: "local" };
const shipContentDialog = document.getElementById("ship-content-dialog");

function canCustomizeShip() {
  return ["ship_superadmin", "superadmin"].includes(currentUser?.role);
}
function shipContentShipName() {
  return shipContentState.context?.ship?.display_name || "";
}
// Every library item identifies its default, local or imported source.
function provenanceBadge(item, { showDefault = true } = {}) {
  const provenance = item?._provenance || item?.provenance;
  if (item?.imported) return importedBadge(item);
  if (provenance?.source === "local") {
    const label = provenance.change === "hidden" ? "Hidden" : "Local";
    const shipName = provenance.ship_name || "this ship";
    return `<span class="provenance-badge provenance-badge--local" title="${escapeHtml(provenance.change === "added" ? `Added for ${shipName}` : provenance.change === "hidden" ? `Hidden on ${shipName}` : `Customized for ${shipName}`)}">${label}</span>`;
  }
  return showDefault ? '<span class="provenance-badge provenance-badge--default" title="Platform default">Default</span>' : "";
}

async function shipContentRequest(path, method = "GET", body) {
  const response = await fetch(API_BASE + "/ship-content" + path, {
    method,
    headers: { ...authHeaders(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    cache: "no-store",
  });
  if (handleUnauthorized(response)) throw new Error("Please sign in again.");
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The ship content could not be saved.");
  return data;
}

// Shows "Customize for <ship>" buttons on reference pages for permitted roles.
async function refreshShipCustomizeButtons() {
  const buttons = document.querySelectorAll("[data-ship-customize]");
  if (!canCustomizeShip()) { buttons.forEach(button => { button.hidden = true; }); return; }
  try {
    if (shipContentState.contextToken !== currentUser?.token) {
      shipContentState.context = await shipContentRequest("");
      shipContentState.contextToken = currentUser?.token;
    }
  } catch { shipContentState.context = null; }
  const name = shipContentShipName();
  if (name && !document.getElementById("library-transfer")) {
    const panel = document.createElement("div"); panel.id = "library-transfer"; panel.className = "library-source-control";
    panel.innerHTML = '<button class="wp-btn" type="button" data-library-export>Export this ship</button> <button class="wp-btn" type="button" data-library-import>Receive staged packages</button><span role="status" aria-live="polite"></span>';
    document.querySelector('[data-ship-customize="tools"]')?.parentElement.after(panel);
    panel.addEventListener("click", async event => {
      const button = event.target.closest("button"); if (!button) return;
      button.disabled = true; const status = panel.querySelector("span"); status.textContent = "Working?";
      try {
        if (button.hasAttribute("data-library-export")) {
          const result = await importRequest("export", "POST"); status.textContent = result.delivery + " " + result.directory;
        } else {
          const staged = await importRequest("staging");
          for (const item of staged.candidates.filter(item => item.status === "staged")) await importRequest("staging/" + item.candidate_id + "/receive", "POST");
          resetImportedPresentation(); toolsDataCache = null; toolsCatalogFetchPromise = null; sparesLoaded = false;
          refDataLoaded.tools = refDataLoaded.gallery = false; videoLibraryLoaded = false;
          status.textContent = "Packages received. Reopen a library screen to refresh its contents.";
        }
      } catch (error) { status.textContent = error.message; }
      finally { button.disabled = false; }
    });
  }
  buttons.forEach(button => {
    button.hidden = !name;
    button.textContent = name ? "Customize for " + name : "";
  });
}
function resetShipContentState() {
  document.getElementById("library-transfer")?.remove();
  if (typeof librarySourceState !== "undefined") { librarySourceState.clear(); document.querySelectorAll(".source-filter, .library-source-control").forEach(item => item.remove()); }
  shipContentState.context = null; shipContentState.contextToken = null; shipContentState.data = null; shipContentState.editing = null;
  if (shipContentDialog?.open) shipContentDialog.close();
  document.querySelectorAll("[data-ship-customize]").forEach(button => { button.hidden = true; });
}

function shipContentMessage(text, tone = "") {
  const element = document.getElementById("ship-content-message");
  element.textContent = text || "";
  element.className = "sa-message" + (tone ? " sa-message--" + tone : "");
}

async function openShipCustomization(category, documentKey = "") {
  if (!canCustomizeShip()) return;
  await refreshShipCustomizeButtons();
  const context = shipContentState.context;
  if (!context?.ship) { showPageToast("Register a ship before customizing ship content."); return; }
  shipContentState.category = category;
  shipContentState.collection = "";
  document.getElementById("ship-content-collection").replaceChildren();
  const select = document.getElementById("ship-content-category");
  select.innerHTML = context.categories.map(item => `<option value="${escapeHtml(item.key)}">${escapeHtml(item.label)}</option>`).join("");
  select.value = category;
  shipContentState.document = documentKey || "";
  document.getElementById("ship-content-title").textContent = "Customize for " + context.ship.display_name;
  shipContentMessage("");
  if (!shipContentDialog.open) shipContentDialog.showModal();
  await loadShipContent();
}

async function loadShipContent() {
  const context = shipContentState.context;
  document.getElementById("ship-content-title").textContent = shipContentState.scope === "default" ? "Edit shared defaults ? all ships" : "Customize for " + context.ship.display_name;
  document.getElementById("ship-content-add").textContent = shipContentState.scope === "default" ? "Add default item" : "Add ship item";
  const category = context.categories.find(item => item.key === shipContentState.category) || context.categories[0];
  shipContentState.category = category.key;
  const documentWrap = document.getElementById("ship-content-document-wrap");
  const documentSelect = document.getElementById("ship-content-document");
  documentWrap.hidden = !category.documents.length;
  if (category.documents.length) {
    documentSelect.innerHTML = category.documents.map(code => `<option value="${escapeHtml(code)}">${escapeHtml(code)}</option>`).join("");
    if (!category.documents.includes(shipContentState.document)) shipContentState.document = category.documents[0];
    documentSelect.value = shipContentState.document;
  } else shipContentState.document = "";
  const list = document.getElementById("ship-content-list");
  list.innerHTML = '<div class="wp-empty">Loading…</div>';
  closeShipContentForm();
  try {
    const query = "?scope=" + shipContentState.scope + (shipContentState.document ? "&document=" + encodeURIComponent(shipContentState.document) : "");
    shipContentState.data = await shipContentRequest("/" + encodeURIComponent(category.key) + query);
  } catch (error) { list.innerHTML = ""; shipContentMessage(error.message, "error"); return; }
  const collections = shipContentState.data.collections;
  const collectionSelect = document.getElementById("ship-content-collection");
  collectionSelect.innerHTML = collections.map(item => `<option value="${escapeHtml(item.name)}">${escapeHtml(item.label)} (${item.items.length})</option>`).join("");
  if (!collections.some(item => item.name === shipContentState.collection)) shipContentState.collection = collections[0]?.name || "";
  collectionSelect.value = shipContentState.collection;
  renderShipContent();
}

function shipContentCollection() {
  return shipContentState.data?.collections.find(item => item.name === shipContentState.collection);
}
function shipContentTitle(collection, item) {
  for (const field of collection.title_fields.concat(collection.fields.map(spec => spec.name))) {
    if (item[field]) return String(item[field]);
  }
  return item._id || "Item";
}

function renderShipContent() {
  const collection = shipContentCollection();
  const list = document.getElementById("ship-content-list");
  if (!collection) { list.innerHTML = '<div class="wp-empty">Nothing to customize here.</div>'; return; }
  list.innerHTML = collection.items.length ? `<ul class="ship-content-items">${collection.items.map(item => {
    const provenance = item._provenance || {};
    const local = provenance.source === "local";
    const actions = shipContentState.scope === "default"
      ? `<button type="button" class="wp-btn wp-btn--sm" data-ship-content-action="edit" data-item="${escapeHtml(item._id)}">Edit shared default</button>`
      : item._hidden
      ? `<button type="button" class="wp-btn wp-btn--sm" data-ship-content-action="restore" data-item="${escapeHtml(item._id)}">Show again</button>`
      : `<button type="button" class="wp-btn wp-btn--sm" data-ship-content-action="edit" data-item="${escapeHtml(item._id)}">Customize</button>` +
        (provenance.change === "added"
          ? `<button type="button" class="wp-btn wp-btn--sm sa-btn-danger" data-ship-content-action="restore" data-item="${escapeHtml(item._id)}">Delete</button>`
          : `<button type="button" class="wp-btn wp-btn--sm" data-ship-content-action="hide" data-item="${escapeHtml(item._id)}">Hide on this ship</button>` +
            (local ? `<button type="button" class="wp-btn wp-btn--sm" data-ship-content-action="restore" data-item="${escapeHtml(item._id)}">Restore default</button>` : ""));
    return `<li class="ship-content-item${item._hidden ? " is-hidden" : ""}"><div><b>${escapeHtml(shipContentTitle(collection, item))}</b>${provenanceBadge(item, { showDefault: true })}<small>${escapeHtml(item._id)}</small></div><div class="ship-content-actions">${actions}</div></li>`;
  }).join("")}</ul>` : '<div class="wp-empty">This section has no items yet. Use Add ship item.</div>';
}

function closeShipContentForm() {
  shipContentState.editing = null;
  document.getElementById("ship-content-form").hidden = true;
  document.getElementById("ship-content-add").hidden = false;
}
function openShipContentForm(item = null) {
  const collection = shipContentCollection();
  if (!collection) return;
  shipContentState.editing = item;
  document.getElementById("ship-content-form-title").textContent = item ? "Customize " + shipContentTitle(collection, item) : "Add a ship item to " + collection.label;
  document.getElementById("ship-content-fields").innerHTML = collection.fields.map(spec => {
    const value = item?.[spec.name];
    const text = Array.isArray(value) ? value.join("\n") : value ?? "";
    const id = "ship-content-field-" + spec.name;
    const control = spec.type === "list"
      ? `<textarea id="${id}" name="${escapeHtml(spec.name)}" rows="3" placeholder="One per line">${escapeHtml(text)}</textarea>`
      : `<input id="${id}" name="${escapeHtml(spec.name)}" ${spec.type === "number" ? 'type="number" step="any"' : 'type="text"'} value="${escapeHtml(String(text))}" ${spec.required ? "required" : ""} maxlength="4000">`;
    return `<label for="${id}">${escapeHtml(spec.label)}${spec.required ? " *" : ""}${control}</label>`;
  }).join("");
  document.getElementById("ship-content-form").hidden = false;
  document.getElementById("ship-content-add").hidden = true;
  document.querySelector("#ship-content-fields input, #ship-content-fields textarea")?.focus();
}

function shipContentFormFields() {
  const collection = shipContentCollection();
  const editing = shipContentState.editing;
  const fields = {};
  for (const spec of collection.fields) {
    const input = document.querySelector(`#ship-content-fields [name="${CSS.escape(spec.name)}"]`);
    let value = input.value;
    if (spec.type === "list") value = value.split("\n").map(part => part.trim()).filter(Boolean);
    else if (spec.type === "number") { if (value === "") continue; value = Number(value); }
    else value = value.trim();
    const before = editing?.[spec.name];
    if (editing && JSON.stringify(before ?? (spec.type === "list" ? [] : "")) === JSON.stringify(value)) continue;
    if (!editing && (value === "" || (Array.isArray(value) && !value.length))) continue;
    fields[spec.name] = value;
  }
  return fields;
}

function afterShipContentChange(category) {
  // Reload the page that shows this content so the effective view is current.
  if (category === "tools") { toolsDataCache = null; toolsCatalogFetchPromise = null; refDataLoaded.tools = false; if (toolsLibraryScreen.style.display === "flex") loadTools(); }
  if (category === "safety") { refDataLoaded.safety = false; if (safetyLibraryScreen.style.display === "flex") loadSafety(); }
  if (category === "spares") { sparesLoaded = false; if (typeof loadSpares === "function" && document.getElementById("spares-screen")?.style.display === "flex") loadSpares(); }
  if (category === "maintenance" && typeof refreshMaintenanceAfterShipChange === "function") refreshMaintenanceAfterShipChange();
}

async function shipContentAction(action, itemId) {
  if (shipContentState.busy) return;
  const collection = shipContentCollection();
  const item = collection?.items.find(row => row._id === itemId);
  if (action === "edit") { openShipContentForm(item); return; }
  const category = shipContentState.category;
  const body = { document: shipContentState.document || null, collection: shipContentState.collection };
  shipContentState.busy = true;
  try {
    await shipContentRequest(`/${encodeURIComponent(category)}/items/${encodeURIComponent(itemId)}/${action}`, "POST", body);
    shipContentMessage(action === "hide" ? "Hidden on this ship. The Platform default is kept." : item?._provenance?.change === "added" ? "Ship item deleted." : "Platform default restored.", "success");
    afterShipContentChange(category);
    await loadShipContent();
  } catch (error) { shipContentMessage(error.message, "error"); }
  finally { shipContentState.busy = false; }
}

if (shipContentDialog) {
  const scopeSelect = document.createElement("select");
  scopeSelect.className = "wp-select"; scopeSelect.setAttribute("aria-label", "Edit source");
  scopeSelect.innerHTML = '<option value="local">Local ship additions and overrides</option><option value="default">Shared defaults ? affects all ships</option>';
  document.getElementById("ship-content-category").parentElement.before(scopeSelect);
  scopeSelect.addEventListener("change", () => { shipContentState.scope = scopeSelect.value; loadShipContent(); });
  document.addEventListener("click", event => {
    const opener = event.target.closest("[data-ship-customize]");
    if (opener) openShipCustomization(opener.dataset.shipCustomize, opener.dataset.shipDocument || "");
  });
  shipContentDialog.querySelector("[data-ship-content-close]").addEventListener("click", () => shipContentDialog.close());
  document.getElementById("ship-content-category").addEventListener("change", event => { shipContentState.category = event.target.value; shipContentState.collection = ""; document.getElementById("ship-content-collection").replaceChildren(); loadShipContent(); });
  document.getElementById("ship-content-document").addEventListener("change", event => { shipContentState.document = event.target.value; loadShipContent(); });
  document.getElementById("ship-content-collection").addEventListener("change", event => { shipContentState.collection = event.target.value; closeShipContentForm(); renderShipContent(); });
  document.getElementById("ship-content-list").addEventListener("click", event => {
    const button = event.target.closest("[data-ship-content-action]");
    if (button) shipContentAction(button.dataset.shipContentAction, button.dataset.item);
  });
  document.getElementById("ship-content-add").addEventListener("click", () => openShipContentForm(null));
  shipContentDialog.querySelector("[data-ship-content-cancel]").addEventListener("click", closeShipContentForm);
  document.getElementById("ship-content-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (shipContentState.busy) return;
    const fields = shipContentFormFields();
    if (!Object.keys(fields).length) { shipContentMessage("Change at least one field.", "error"); return; }
    const editing = shipContentState.editing;
    const category = shipContentState.category;
    const body = { scope: shipContentState.scope, document: shipContentState.document || null, collection: shipContentState.collection, fields };
    shipContentState.busy = true;
    try {
      if (editing) await shipContentRequest(`/${encodeURIComponent(category)}/items/${encodeURIComponent(editing._id)}`, "PUT", body);
      else await shipContentRequest(`/${encodeURIComponent(category)}/items`, "POST", body);
      shipContentMessage(shipContentState.scope === "default" ? "Shared default saved for all ships." : editing ? "Saved for this ship." : "Ship item added.", "success");
      afterShipContentChange(category);
      await loadShipContent();
    } catch (error) { shipContentMessage(error.message, "error"); }
    finally { shipContentState.busy = false; }
  });
}

// One Source filter shared by the existing list renderers. Each page places it
// in its own filter row, beside that page's search and other filters; the look
// is the shared .source-filter style in work-pages.css.
const SOURCE_FILTER_PLACEMENT = {
  Images: ["append", "#gallery-category-filters"],
  Logs: ["after", "#logbook-status-filter"],
  Documents: ["after", "#doc-sort"],
  Videos: ["after", "#reference-video-tag-filter"],
  Tools: ["after", "#ref-pane-tools .tools-search"],
  Spares: ["append", "#spares-screen .spares-selects"],
};
function createSourceFilter(key) {
  const label = document.createElement("label"); label.className = "source-filter";
  const text = document.createElement("span"); text.className = "source-filter-label"; text.textContent = "Source";
  const select = document.createElement("select"); select.className = "wp-select source-filter-select";
  select.setAttribute("aria-label", key + " source");
  label.append(text, select);
  return { label, select };
}
const librarySourceState = new Map();
function filterLibrarySource(key, items, anchor, render, fallback = "default") {
  let state = librarySourceState.get(key);
  if (!state) {
    const { label, select } = createSourceFilter(key);
    const [position, selector] = SOURCE_FILTER_PLACEMENT[key] || [];
    const target = selector && document.querySelector(selector);
    if (target) target[position](label);
    else document.getElementById(anchor)?.before(label);
    state = { value: "all", select }; librarySourceState.set(key, state);
    select.addEventListener("change", () => { state.value = select.value; render(); });
  }
  const sources = new Map(window.indexedLibrarySources?.[key]?.map(item => [item.ship_id, item.name]) || items.filter(item => item.imported).map(item => [item.provenance.source_ship_id, item.provenance.source_name]));
  state.select.innerHTML = [["all", "All sources"], ["default", "Default"], ["local", "Local (this ship)"], ["imported", "Imported"], ...sources].map(([value, text]) => `<option value="${escapeHtml(value)}">${escapeHtml(text)}</option>`).join("");
  state.select.value = state.value;
  return items.filter(item => {
    const source = item.imported ? "imported" : (item._provenance || item.provenance)?.source || (item.fixed ? "default" : fallback);
    return state.value === "all" || state.value === source || item._sources?.includes(state.value) || (item.imported && state.value === item.provenance.source_ship_id);
  });
}
function libraryBadge(item, fallback = "local") {
  return provenanceBadge(item.imported || item._provenance || item.provenance?.source ? item : {...item, _provenance: {source: item.fixed ? "default" : fallback}});
}
function debounceLibrary(callback, delay = 120) {
  let timer;
  return (...args) => { clearTimeout(timer); timer = setTimeout(() => callback(...args), delay); };
}
