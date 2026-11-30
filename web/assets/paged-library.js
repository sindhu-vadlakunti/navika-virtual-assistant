/* Server paging for the existing renderers. Authoritative filtering is in SQLite. */
const indexedPages = {tools:{page:1},spares:{page:1},documents:{page:1},logs:{page:1}};
window.indexedLibrarySources = {};
const libraryPageRequests = new Map();
const catalogueImageObserver = "IntersectionObserver" in window ? new IntersectionObserver(entries=>{
  for(const entry of entries){if(!entry.isIntersecting)continue;const image=entry.target;loadAuthenticatedLibraryImage(image);catalogueImageObserver.unobserve(image);}
},{rootMargin:"160px"}) : null;
function observeCatalogueImages(root){
  root?.querySelectorAll("img[data-lazy-src]").forEach(image=>{
    if(catalogueImageObserver)catalogueImageObserver.observe(image);else loadAuthenticatedLibraryImage(image);
  });
}

async function requestLibraryPage(category, parameters) {
  const token = currentUser?.token;
  if (!token) throw new Error("Please sign in again.");
  const query = new URLSearchParams(Object.entries(parameters).filter(([,v])=>v!==undefined && v!==null));
  const key = token + ":" + category + ":" + query;
  if (libraryPageRequests.has(key)) return libraryPageRequests.get(key);
  const promise = (async()=>{
    const response = await fetch(API_BASE + "/library/" + category + "?" + query, {headers:authHeaders(),cache:"no-store"});
    if (handleUnauthorized(response)) throw new Error("Please sign in again.");
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "The library could not be loaded.");
    if (currentUser?.token !== token) throw new Error("Session changed.");
    return result;
  })();
  libraryPageRequests.set(key,promise);
  try {return await promise;} finally {libraryPageRequests.delete(key);}
}

function indexedSource(key) { return librarySourceState.get(key)?.value || "all"; }
function indexedPager(category, anchor, callback) {
  const state=indexedPages[category], data=state.data;
  let nav=document.getElementById("indexed-pager-"+category);
  if (!nav) {nav=document.createElement("nav");nav.id="indexed-pager-"+category;nav.className="library-source-control";nav.setAttribute("aria-label",category+" pages");document.getElementById(anchor)?.after(nav);}
  const pages=Math.max(1,Math.ceil(data.total/data.limit));
  nav.innerHTML=`<button type="button" class="wp-btn" data-indexed-step="-1" ${state.page<=1?'disabled':''}>Previous</button> <span>Page ${state.page} of ${pages} · ${data.total} items</span> <button type="button" class="wp-btn" data-indexed-step="1" ${state.page>=pages?'disabled':''}>Next</button>`;
  nav.onclick=event=>{const button=event.target.closest("[data-indexed-step]");if(!button)return;state.page+=Number(button.dataset.indexedStep);callback();};
}

async function indexedLoad(category, parameters, apply) {
  const state=indexedPages[category];
  const revision=JSON.stringify({...parameters,offset:undefined});
  if (state.filter!==revision) {state.page=1;state.filter=revision;parameters.offset=0;}
  const sequence=(state.sequence||0)+1;state.sequence=sequence;
  const token=currentUser?.token;
  try {
    const data=await requestLibraryPage(category,parameters);
    if (state.sequence!==sequence || currentUser?.token!==token) return;
    state.data=data;window.indexedLibrarySources[{tools:"Tools",spares:"Spares",documents:"Documents",logs:"Logs"}[category]]=data.sources;
    state.drawing=true;try {apply(data);} finally {state.drawing=false;}
  } catch(error) {
    if(currentUser?.token!==token)return;
    const target={tools:toolsBody,spares:sparesGrid,documents:document.getElementById("doc-view"),logs:logbookMessage}[category];
    target.textContent=error.message;
  }
}

const drawIndexedTools=renderTools;
renderTools=function(){
  const state=indexedPages.tools;
  return indexedLoad("tools",{q:toolsSearch.value.trim(),section:toolsCategory==="All"?"":toolsCategory,source:indexedSource("Tools"),limit:24,offset:(state.page-1)*24},data=>{
    const category=toolsCategory;toolsDataCache=data.items;toolsCatalogMeta=data.metadata;drawIndexedTools();observeCatalogueImages(toolsBody);toolsCategory=category;
    toolsChips.innerHTML=[["All",data.catalogue_total],...Object.entries(data.facets.section)].map(([name,count])=>`<button type="button" class="tools-chip${name===toolsCategory?' is-active':''}" data-tools-category="${escapeHtml(name)}" aria-pressed="${name===toolsCategory}">${escapeHtml(name)}<i>${count}</i></button>`).join("");
    toolsCount.textContent=`${data.total} tools and equipment · page ${state.page}`;
    renderToolsNotes();indexedPager("tools",toolsBody.id,renderTools);
  });
};
loadTools=async function(){toolsBody.innerHTML='<div class="wp-empty" role="status">Loading tools and equipment…</div>';await renderTools();};
ensureToolsCatalog=async function(){const data=await requestLibraryPage("tools",{limit:24,offset:0});toolsCatalogMeta=data.metadata;toolsDataCache=data.items;return data.items;};

const drawIndexedSpares=renderSpares;
// sparesSlice is a const in script.js; the renderer selects this page through
// the indexedPages branch in that helper rather than slicing the page again.
renderSpares=function(){
  if(indexedPages.spares.drawing)return drawIndexedSpares();
  const view=sparesView==="stock"?"stock":"catalogue";
  const size=Math.min(200,SPARES_PAGE_SIZE[view]||200),state=indexedPages.spares;
  state.page=sparesPages[view];
  return indexedLoad("spares",{q:sparesFilter.query,source:indexedSource("Spares"),section:sparesFilter.section,location:sparesFilter.location,priority:sparesFilter.priority,stock:sparesFilter.stock,limit:size,offset:(state.page-1)*size},data=>{
    sparesPages[view]=state.page;sparesDataCache=data.items;sparesLoaded=true;
    buildSparesFilters();drawIndexedSpares();observeCatalogueImages(sparesScreen);
  });
};
loadSpares=async function(){sparesLoaded=true;sparesGrid.innerHTML='<div class="wp-empty" role="status">Loading spare parts…</div>';await renderSpares();};

const originalSparePageCount=sparesPageCount,originalSpareRange=sparesRange;
sparesPageCount=(view,total)=>originalSparePageCount(view,indexedPages.spares.data?.total ?? total);
sparesRange=(view,total)=>originalSpareRange(view,indexedPages.spares.data?.total ?? total);
const drawSpareFacets=renderSparesFacets;
renderSparesFacets=function(){
  const data=indexedPages.spares.data;if(!data)return drawSpareFacets();
  const facets=data.facets;
  sparesSectionSeg.querySelectorAll("[data-spares-section]").forEach(button=>{button.querySelector("i").textContent=button.dataset.sparesSection==="all"?Object.values(facets.section).reduce((a,b)=>a+b,0):(facets.section[button.dataset.sparesSection]||0);});
  // Same label builder as the unpaged view: base label plus one count; "All" is the facet total.
  [[sparesLocationFilter,facets.subsystem],[sparesCriticalityFilter,facets.priority],[sparesStockFilter,facets.stock_status]].forEach(([select,counts])=>setOptionCounts(select,{...counts,all:Object.values(counts).reduce((a,b)=>a+b,0)}));
};
const drawSpareKpis=renderSparesKpis;
renderSparesKpis=function(){
  const data=indexedPages.spares.data;if(!data)return drawSpareKpis();
  ["all","in","low","out"].forEach(key=>document.getElementById("spares-kpi-"+key).textContent=key==="all"?Object.values(data.facets.stock_status).reduce((a,b)=>a+b,0):data.facets.stock_status[key]||0);
};
const originalBuildSpareFilters=buildSparesFilters;
buildSparesFilters=function(){
  const data=indexedPages.spares.data;if(!data)return originalBuildSpareFilters();
  sparesSectionSeg.innerHTML=[["all","All parts"],...data.choices.section.map(key=>[key,key])].map(([key,label])=>`<button type="button" data-spares-section="${escapeHtml(key)}" aria-pressed="${key===sparesFilter.section}" class="${key===sparesFilter.section?'active':''}">${escapeHtml(label)}<i data-spares-count>0</i></button>`).join("");
  sparesLocationFilter.innerHTML='<option value="all" data-label="All locations">All locations</option>'+data.choices.subsystem.map(key=>`<option value="${escapeHtml(key)}" data-label="${escapeHtml(key)}">${escapeHtml(key)}</option>`).join("");sparesLocationFilter.value=sparesFilter.location;
};

const drawIndexedDocuments=renderDocuments,drawIndexedDocumentList=renderDocumentList;
renderDocumentList=function(){
  const state=indexedPages.documents;
  if(state.drawing)return drawIndexedDocumentList();
  return indexedLoad("documents",{q:documentsSearch.value.trim(),source:indexedSource("Documents"),document_type:docState.category,untitled:docState.untitled,sort:docState.sort,limit:25,offset:(state.page-1)*25},data=>{
    docState.loaded=true;docState.allowed=data.allowed_extensions||[];drawIndexedDocuments(data.items);
    const f=data.facets.document_type;
    document.getElementById("doc-kpi-all").textContent=data.catalogue_total;
    document.getElementById("doc-kpi-document").textContent=f.document||0;
    document.getElementById("doc-kpi-media").textContent=(f.video||0)+(f.photo||0);
    document.getElementById("doc-kpi-untitled").textContent=data.facets.needs_title[1]||0;
    document.getElementById("doc-title-alert").hidden=!(data.facets.needs_title[1]||0)||docState.untitled;
    document.querySelectorAll("[data-doc-category]").forEach(button=>{const counter=button.querySelector("i");if(counter)counter.textContent=button.dataset.docCategory==="all"?data.catalogue_total:f[button.dataset.docCategory]||0;});
    document.getElementById("doc-count").textContent=`Showing ${data.items.length} of ${data.total} files`;
    indexedPager("documents","doc-view",renderDocumentList);
  });
};
loadDocuments=async function(){if(!docState.loaded)document.getElementById("doc-view").innerHTML='<div class="wp-empty" role="status">Loading documents…</div>';return renderDocumentList();};

const drawIndexedLogs=renderLogbookEntries;
renderLogbookEntries=function(){
  if(indexedPages.logs.drawing)return drawIndexedLogs(logbookEntriesCache);
  const state=indexedPages.logs;state.page=logbookPage;
  return indexedLoad("logs",{q:logbookSearch.value.trim(),source:indexedSource("Logs"),status:logbookStatus,record_type:logbookView==="history"?"defect":logbookView==="maintenance"?"maintenance":"",limit:LOGBOOK_PAGE_SIZE,offset:(logbookPage-1)*LOGBOOK_PAGE_SIZE,month:logbookMonth,year:logbookYear},data=>{
    logbookPage=state.page;logbookEntriesCache=data.items;
    // The summary cards count by record type from the server (the unpaged
    // loader that used to fill these no longer runs), and the breakdown
    // uses the records shown, not an empty list.
    const types=data.facets?.record_type||{};
    logbookTypeCounts.maintenance=types.maintenance||0;logbookTypeCounts.defect=types.defect||0;logbookTypeCounts.maintenanceCompleted=data.maintenance_completed||0;
    drawIndexedLogs(data.items);
    if(data.summary)renderLogbookSummary(data.summary,data.items);
    const pages=Math.max(1,Math.ceil(data.total/data.limit));
    logbookPage=Math.min(logbookPage,pages);
    logbookPageLabel.textContent=`Page ${logbookPage} of ${pages}`;
    logbookPagePrev.disabled=logbookPage<=1;
    logbookPageNext.disabled=logbookPage>=pages;
    logbookViewCounts.forEach(element=>{const key=element.dataset.logbookCount;element.textContent=key==="all"?data.catalogue_total:key==="maintenance"?(data.facets.record_type.maintenance||0):(data.facets.record_type[key]||0);});
  });
};
loadLogbook=async function(){return renderLogbookEntries();};

// A chat tool link can resolve an item outside the current catalogue page.
const showIndexedToolDetail=openToolDetail;
openToolDetail=async function(name){
  const data=await requestLibraryPage("tools",{q:name,limit:10,offset:0});
  const saved=toolsDataCache;toolsDataCache=data.items;
  // The detail renderer calls ensureToolsCatalog; keep this exact search result
  // scoped to that call without changing the visible catalogue page.
  const catalogue=ensureToolsCatalog;
  ensureToolsCatalog=async()=>data.items;
  try {await showIndexedToolDetail(name);} finally {ensureToolsCatalog=catalogue;toolsDataCache=saved;}
};

const resetIndexedShipContent=resetShipContentState;
resetShipContentState=function(){for(const state of Object.values(indexedPages)){state.sequence=(state.sequence||0)+1;state.data=null;state.filter=null;state.page=1;}libraryPageRequests.clear();window.indexedLibrarySources={};resetIndexedShipContent();};
const invalidateIndexedContent=afterShipContentChange;
afterShipContentChange=function(category){libraryPageRequests.clear();if(indexedPages[category])indexedPages[category].data=null;invalidateIndexedContent(category);};

// Replace the previously bound direct search listener with the server query.
documentsSearch.removeEventListener("input",drawIndexedDocumentList);
documentsSearch.addEventListener("input",debounceLibrary(()=>renderDocumentList()));
for(const view of ["catalogue","stock"]) {
  SPARES_PAGE_CHOICES[view]=SPARES_PAGE_CHOICES[view].filter(size=>size>0 && size<=200);
  if(!SPARES_PAGE_SIZE[view])SPARES_PAGE_SIZE[view]=200;
}
