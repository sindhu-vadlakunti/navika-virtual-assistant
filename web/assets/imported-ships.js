/* Presentation only: imported references never enter local mutation/reconciliation APIs. */
const importedPresentationState={epoch:0,token:null,catalog:null,datasets:new Map()};
function resetImportedPresentation(){importedPresentationState.epoch++;importedPresentationState.token=null;importedPresentationState.catalog=null;importedPresentationState.datasets.clear();}
function importedText(value,fallback=""){return ["string","number","boolean"].includes(typeof value)?String(value):fallback;}
function importedBadge(item){return item?.imported?'<span class="imported-badge">Imported · '+escapeHtml(item.provenance.source_name)+'</span>':"";}
function importedFacts(item){
 const p=item.provenance;
 const record=item.record;
 const facts=[['Source ship',p.source_ship_id],['Package',p.package_id],['Asset',p.asset_id],['Origin record',record?.origin_id||p.origin_id],['Revision',record?.revision],['Operational date',record?.operational_date],['Source created',record?.created_at],['Source updated',record?.updated_at],['Source timezone',record?.source_timezone],['Exported',item.package?.exported_at],['Received',item.package?.received_at]];
 return '<div class="imported-provenance">'+importedBadge(item)+'<span>Read-only reference</span><dl>'+facts.filter(([label,value])=>value!==undefined).map(([label,value])=>'<dt>'+escapeHtml(label)+'</dt><dd>'+escapeHtml(value===null?'Unknown':String(value))+'</dd>').join('')+'</dl></div>';
}
function importedRecordBody(data){return '<pre class="imported-record-data">'+escapeHtml(JSON.stringify(data,null,2))+'</pre>';}
async function importRequest(path,method="GET"){
 const response=await fetch(API_BASE+"/imports/"+path,{method,headers:authHeaders(),cache:"no-store"});
 if(handleUnauthorized(response))throw new Error("Please sign in again.");
 const data=await response.json();
 if(!response.ok)throw new Error(typeof data.detail==="string"?data.detail:"Imported references are unavailable.");
 return data;
}
function importedAssetUrl(pkg,file){return API_BASE+"/imports/sources/"+encodeURIComponent(pkg.source_ship_id)+"/packages/"+encodeURIComponent(pkg.package_id)+"/assets/"+encodeURIComponent(file.asset_id);}
async function importedAssetReady(item){
 if(!item?.imported||!item.url?.startsWith(API_BASE+"/imports/sources/"))throw new Error("Imported reference is unavailable.");
 const response=await fetch(item.url,{method:"HEAD",headers:authHeaders(),cache:"no-store"});
 if(handleUnauthorized(response)||!response.ok)throw new Error("Imported reference is unavailable or failed integrity validation.");
}
async function getImportedPresentation(categories){
 const empty={documents:[],videos:[],pictureCategories:[],logs:[],tools:[],spares:[],error:""};
 if(!currentUser?.token)return empty;
 if(importedPresentationState.token!==currentUser.token){resetImportedPresentation();importedPresentationState.token=currentUser.token;}
 const epoch=importedPresentationState.epoch;
 const valid=()=>epoch===importedPresentationState.epoch&&currentUser?.token===importedPresentationState.token&&!logoutUnconfirmed;
 try{
  if(!importedPresentationState.catalog){
   const promise=(async()=>{const context=await importRequest("context");return {ship:context.local_ship,packages:context.local_ship?(await importRequest("packages")).packages:[]};})();
   importedPresentationState.catalog=promise;
   promise.then(()=>setTimeout(()=>{if(importedPresentationState.catalog===promise)importedPresentationState.catalog=null;},10000),()=>{if(importedPresentationState.catalog===promise)importedPresentationState.catalog=null;});
  }
  const catalog=await importedPresentationState.catalog;
  if(!valid()||!catalog.ship)return empty;
  const packages=catalog.packages.filter(pkg=>pkg.status==="published"&&pkg.available&&categories.some(category=>pkg.categories.includes(category)));
  const datasets=[];
  for(let start=0;start<packages.length;start+=4){
   const batch=await Promise.all(packages.slice(start,start+4).map(async pkg=>{
    const key=catalog.ship.ship_id+"/"+pkg.package_id+"/"+pkg.digest;
    if(!importedPresentationState.datasets.has(key))importedPresentationState.datasets.set(key,importRequest("sources/"+pkg.source_ship_id+"/packages/"+pkg.package_id));
    try{return await importedPresentationState.datasets.get(key);}catch(error){importedPresentationState.datasets.delete(key);empty.error="Some imported references could not be loaded.";return null;}
   }));
   if(!valid())return {...empty,error:""};
   datasets.push(...batch.filter(Boolean));
  }
  const pictures=new Map();
  for(const dataset of datasets){
   const pkg=dataset.package;
   const provenance={source_ship_id:pkg.source_ship_id,source_name:pkg.source_name,package_id:pkg.package_id};
   const key=(kind,id)=>"import:"+catalog.ship.ship_id+"/"+pkg.source_ship_id+"/"+pkg.package_id+"/"+kind+"/"+encodeURIComponent(id);
   const sourceFolder="import-source:"+catalog.ship.ship_id+"/"+pkg.source_ship_id;
   const asset=file=>({imported:true,readonly:true,id:key("asset",file.asset_id),name:file.path.split("/").pop(),url:importedAssetUrl(pkg,file),type:file.path.split(".").pop().toLowerCase(),size_bytes:file.size,provenance:{...provenance,asset_id:file.asset_id},package:pkg,file});
   for(const file of dataset.files){
    if(!categories.includes(file.category))continue;
    const item=asset(file),related=dataset.records.find(record=>file.record_ids.includes(record.record_id));
    item.name=importedText(related?.data?.title||related?.data?.name||related?.data?.display_name,item.name);
    item.record_data=related?.data;
    item.record=related;
    if(["documents","reports"].includes(file.category))empty.documents.push(item);
    if(file.category==="videos")empty.videos.push({...item,description:"Read-only reference from "+pkg.source_name,folder_id:sourceFolder,folder:"Imported · "+pkg.source_name,tags:[]});
    if(file.category==="images"){
     if(!pictures.has(sourceFolder))pictures.set(sourceFolder,{imported:true,provenance,category:sourceFolder,label:pkg.source_name,count:0,thumbnail:item.url,images:[]});
     item.thumbnail_url = item.url + "/thumbnail";
     const folder=pictures.get(sourceFolder);folder.thumbnail = folder.thumbnail === item.url ? item.thumbnail_url : folder.thumbnail; folder.images.push(item);folder.count++;
    }
   }
   for(const record of dataset.records){
    if(!categories.includes(record.category))continue;
    const item={imported:true,readonly:true,id:key("record",record.record_id),provenance:{...provenance,origin_id:record.origin_id,record_id:record.record_id},record,package:pkg,assets:dataset.files.filter(file=>file.record_ids.includes(record.record_id)).map(asset)};
    if(record.category==="tools"||record.category==="spares")empty[record.category].push({...record.data,...item});
    if(record.category==="logs"){
     const data=record.data;
     empty.logs.push({...item,ser:record.origin_id,date_occurred:record.operational_date||"",defect:importedText(data.defect||data.title||data.name,"Imported operational record"),cause:importedText(data.cause),actual_work:importedText(data.actual_work),action_taken:importedText(data.action_taken),undertaken_by:importedText(data.undertaken_by),completed_on:importedText(data.completed_on),spares_used:importedText(data.spares_used),remarks:importedText(data.remarks),record_type:["maintenance","defect"].includes(data.record_type)?data.record_type:"reference"});
    }
    if(record.category==="reports"&&!dataset.files.some(file=>file.record_ids.includes(record.record_id)))empty.documents.push({...item,name:importedText(record.data.title||record.data.name,"Report "+record.origin_id),type:"json",record_only:true,record_data:record.data});
   }
  }
  empty.pictureCategories=[...pictures.values()];
  return valid()?empty:{documents:[],videos:[],pictureCategories:[],logs:[],tools:[],spares:[],error:""};
 }catch(error){return {...empty,error:valid()?"Imported references could not be loaded. Refresh to try again.":""};}
}
function showImportedLogRecord(id){
 const entry=logbookEntriesCache.find(item=>item.imported&&item.id===id);if(!entry)return;
 logbookDetailTitle.textContent="Record "+entry.ser+" · Imported reference";
 logbookDetailContent.innerHTML=importedFacts(entry)+'<p>Operational date: '+escapeHtml(entry.record.operational_date||"Unknown")+'</p>'+importedRecordBody(entry.record.data)+entry.assets.map(item=>'<p><a class="wp-btn" target="_blank" rel="noopener" href="'+escapeHtml(item.url)+'">Open '+escapeHtml(item.name)+'</a></p>').join("");
 logbookDetailOverlay.hidden=false;document.body.classList.add("logbook-detail-open");logbookDetailOverlay.querySelector(".logbook-detail-close").focus();
}
async function loadImportStaging(){
 if(currentUser?.role!=="superadmin")return;
 const generation=assistantConversationGeneration;
 try{
  const context=await importRequest("context");
  if(!context.local_ship){document.getElementById("imports-staging-location").textContent="Register and verify a local ship before receiving packages.";return;}
  const [data,history,packages]=await Promise.all([importRequest("staging"),importRequest("receipts"),importRequest("packages")]);
  if(generation!==assistantConversationGeneration||currentUser?.role!=="superadmin")return;
  document.getElementById("imports-staging-location").textContent="Delivery inbox: "+data.staging_directory;
  document.getElementById("imports-candidates").innerHTML=data.candidates.map(item=>'<p>'+escapeHtml(item.candidate_id)+' · '+escapeHtml(item.status)+(item.status==="staged"?' <button type="button" class="wp-btn" data-import-receive="'+item.candidate_id+'">Validate and receive</button>':"")+'</p>').join("")||'<p>No completed deliveries.</p>';
  document.getElementById("imports-receipts").innerHTML=history.receipts.map(item=>'<p>'+escapeHtml(item.candidate_id)+' · '+escapeHtml(item.status)+(item.error?' · '+escapeHtml(item.error):"")+'</p>').join("")||'<p>No receipt history.</p>';
  document.getElementById("imports-package-history").innerHTML=packages.packages.map(pkg=>'<article><b>Imported · '+escapeHtml(pkg.source_name)+'</b><p>Source '+escapeHtml(pkg.source_ship_id)+'<br>Package '+escapeHtml(pkg.package_id)+'</p><p>Exported '+escapeHtml(pkg.exported_at)+'<br>Received '+escapeHtml(pkg.received_at)+'</p><p>'+escapeHtml(pkg.selection.start)+' to '+escapeHtml(pkg.selection.end)+' (end excluded)<br>'+escapeHtml(pkg.selection.basis)+' · '+escapeHtml(pkg.selection.timezone)+'<br>'+escapeHtml(pkg.categories.join(', '))+' · '+escapeHtml(pkg.status)+' / '+escapeHtml(pkg.validation_result.status)+'</p></article>').join("")||'<p>No received packages.</p>';
 }catch(error){document.getElementById("imports-staging-location").textContent=error.message;}
}
document.addEventListener("click",async event=>{
 const receive=event.target.closest("[data-import-receive]");if(!receive||currentUser?.role!=="superadmin")return;
 receive.disabled=true;
 try{await importRequest("staging/"+receive.dataset.importReceive+"/receive","POST");resetImportedPresentation();await loadImportStaging();}
 catch(error){document.getElementById("imports-staging-location").textContent=error.message;await loadImportStaging();}
 finally{receive.disabled=false;}
});

