let config = {...window.INITIAL_CONFIG};
let visibleResults = [], listings = [], sortKey = "score", sortDir = -1;
const $ = id => document.getElementById(id);
function toast(message){const t=$("toast");t.textContent=message;t.classList.add("show");setTimeout(()=>t.classList.remove("show"),2800)}
function money(v){return v==null||v===""?"—":Number(v).toLocaleString("en-US",{style:"currency",currency:"USD",maximumFractionDigits:0})}
function number(v){return v==null||v===""?"—":Number(v).toLocaleString("en-US")}
function safe(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function refresh(){
 const r=await fetch("/api/listings"),d=await r.json();listings=d.listings;
 $("totalCount").textContent=d.total;$("selectedCount").textContent=d.selected;
 renderTable();showHistory(d.history);
}
function renderTable(){
 let q=$("quickFilter").value.toLowerCase(),view=$("viewFilter").value;
 let rows=listings.filter(r=>{
  let text=[r.title,r.model,r.location,r.description,r.flags].join(" ").toLowerCase();
  return (!q||text.includes(q))&&(view==="all"||(view==="selected"&&r.selected)||(view==="flagged"&&r.flags)||(view==="messaged"&&r.already_messaged)||(view==="unmessaged"&&!r.already_messaged));
 });
 rows.sort((a,b)=>{let x=a[sortKey],y=b[sortKey];if(x==null&&y==null)return 0;if(x==null)return 1;if(y==null)return -1;if(typeof x==="string")return x.localeCompare(y)*sortDir;return (Number(x)-Number(y))*sortDir});
 visibleResults=rows;
 $("showingText").textContent=`Showing ${rows.length} of ${listings.length} listings`;
 if(!rows.length){$("listingBody").innerHTML='<tr><td colspan="11" class="empty">No matching listings. Start a search or adjust your filters.</td></tr>';return}
 $("listingBody").innerHTML=rows.map(r=>{
  let status=r.already_messaged?'<span class="pill">Messaged</span>':'<span class="pill neutral">Not messaged</span>';
  let url=(r.url||"").startsWith("https://")?`<a class="listing-link" href="${safe(r.url)}" target="_blank" rel="noopener">Open ↗</a>`:"—";
  return `<tr><td><input type="checkbox" data-select="${r.id}" ${r.selected?"checked":""} aria-label="Select listing"></td>
  <td><div class="vehicle-name">${safe(r.title||"Unknown vehicle")}</div><div class="vehicle-model">${safe(r.model||"")}</div></td>
  <td>${safe(r.year??"—")}</td><td class="price">${money(r.price)}</td><td>${r.mileage==null?"Unknown":number(r.mileage)}</td>
  <td>${safe(r.location||"—")}</td><td>${r.distance==null?"Unknown":(r.distance_estimated?"≈ ":"")+number(r.distance)+" mi"}</td>
  <td class="score">${r.score==null?"Unknown":number(r.score)+"/100"}</td><td>${status}</td><td>${url}</td><td>${r.already_messaged?"—":`<button class="button secondary row-message" data-draft="${r.id}">Message</button> <button class="button secondary mark-sent" data-sent="${r.id}">Mark sent</button>`}</td></tr>`;
 }).join("");
 document.querySelectorAll("[data-select]").forEach(el=>el.addEventListener("change",async e=>{
  await fetch("/api/select",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:e.target.dataset.select,selected:e.target.checked})});refresh();
 }));
 document.querySelectorAll('[data-draft]').forEach(b=>{b.disabled=draftPending||lastRunning;b.onclick=()=>prepareDraft(Number(b.dataset.draft));});
 document.querySelectorAll('[data-sent]').forEach(b=>b.onclick=async()=>{if(!confirm('Confirm you personally sent this message in Facebook?'))return;try{await post('/api/contact/mark-sent',{id:Number(b.dataset.sent),message:$("messageTemplate").value,manual_confirmation:true});toast('Contact recorded');await refresh()}catch(e){toast(e.message)}});
}

async function post(path,data){const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});const d=await r.json();if(!r.ok)throw Error(d.error||"Request failed");return d}
let serverEvents=[],pollBusy=false,lastRunning=false,searchClear=0,messageClear=0;
function feedRender(id,events){const el=$(id),html=events.map(e=>`<div class="feed-event ${safe(e.kind)}"><time>${safe(e.time)}</time><span>${safe(e.message)}</span></div>`).join("")||'<div class="activity-text">Waiting for activity…</div>';if(el.innerHTML!==html){const bottom=el.scrollHeight-el.scrollTop-el.clientHeight<35;el.innerHTML=html;if(bottom)el.scrollTop=el.scrollHeight;}}
function showFeeds(){feedRender('activityFeed',serverEvents.filter(e=>e.channel!=='messages'&&(e.ts||0)>searchClear));feedRender('messageFeed',serverEvents.filter(e=>e.channel==='messages'&&(e.ts||0)>messageClear));}
let activeFeed='search';
function switchFeed(channel){activeFeed=channel;const search=channel==='search';$('feedTitle').textContent=search?'Search Activity':'Messaging Activity';$('activityFeed').hidden=!search;$('messageFeed').hidden=search;for(const [id,active] of [['searchFeedTab',search],['messageFeedTab',!search]]){$(id).classList.toggle('active',active);$(id).setAttribute('aria-selected',String(active));}showFeeds();const el=$(search?'activityFeed':'messageFeed');el.scrollTop=el.scrollHeight;}
$('searchFeedTab').onclick=()=>switchFeed('search');$('messageFeedTab').onclick=()=>switchFeed('messages');
$('clearFeed').onclick=()=>{const cutoff=Math.max(Date.now()/1000,...serverEvents.map(e=>e.ts||0));if(activeFeed==='search')searchClear=cutoff;else messageClear=cutoff;showFeeds();};
$('toggleFeed').onclick=()=>{const el=$('feedContent');el.hidden=!el.hidden;$('toggleFeed').textContent=el.hidden?'Expand':'Collapse';$('toggleFeed').setAttribute('aria-expanded',String(!el.hidden));$('clearFeed').disabled=el.hidden;};
async function pollDashboard(){if(pollBusy)return;pollBusy=true;try{const r=await fetch('/api/activity'),d=await r.json();serverEvents=d.events||[];showFeeds();$("searchStatus").textContent=d.status;$("searchButton").disabled=d.running;$("searchButton").textContent=d.running?'Searching…':'Start search ↗';const wasRunning=lastRunning;lastRunning=d.running;$('prepareMessage').disabled=d.running||draftPending;if(d.running||wasRunning)await refresh();}catch(e){$("searchStatus").textContent='Local server connection interrupted';}finally{pollBusy=false;}}
$("selectAllResults").onclick=async()=>{try{await post('/api/select-many',{ids:visibleResults.map(r=>r.id),selected:true});await refresh();}catch(e){toast(e.message)}};
$("clearResults").onclick=async()=>{try{await post('/api/select-many',{ids:listings.map(r=>r.id),selected:false});await refresh();}catch(e){toast(e.message)}};
$("deleteResults").onclick=async()=>{let ids=listings.filter(r=>r.selected).map(r=>r.id);if(!ids.length)return toast('Select listings first');if(confirm(`Delete ${ids.length} listings? Contact history stays intact.`)){try{await post('/api/listings/delete',{ids});await refresh();}catch(e){toast(e.message)}}};
$("messageTemplate").value=config.message_template||'';
$("saveMessage").onclick=async()=>{try{await post('/api/message-template',{message:$("messageTemplate").value});toast('Draft saved')}catch(e){toast(e.message)}};
let draftPending=false;
async function prepareDraft(id){const r=listings.find(x=>x.id===id);const message=$("messageTemplate").value.trim();if(!r)return toast('Listing no longer available.');if(r.already_messaged)return toast('This listing is already messaged.');if(!message)return toast('Write a message first.');if(draftPending||lastRunning)return toast('Finish the current operation first.');draftPending=true;$("prepareMessage").disabled=true;document.querySelectorAll('[data-draft]').forEach(b=>b.disabled=true);switchFeed('messages');if($('feedContent').hidden)$('toggleFeed').click();try{await post('/api/contact/prepare-draft',{id:r.id,message,manual_confirmation:true});try{await navigator.clipboard.writeText(message)}catch(e){}toast('Visible browser opening. Nothing will be sent.');}catch(e){toast(e.message)}finally{draftPending=false;$("prepareMessage").disabled=false;renderTable();}}
$("prepareMessage").onclick=()=>{const rows=listings.filter(r=>r.selected);if(rows.length!==1)return toast('Select exactly one listing to prepare a draft.');prepareDraft(rows[0].id);};
$("deleteHistory").onclick=async()=>{if(confirm('Clear all contact history?')){try{await post('/api/contacts/delete',{all:true});await refresh()}catch(e){toast(e.message)}}};
function showHistory(history){$("historyList").innerHTML=(history||[]).map(r=>`<div class="history-row"><span>${safe(r.vehicle)} · ${safe(r.contacted_at)}</span><button class="button secondary" data-history="${safe(r.seller_key)}">Delete record</button></div>`).join('')||'<p class="help">No contact history yet.</p>';document.querySelectorAll('[data-history]').forEach(b=>b.onclick=async()=>{if(confirm('Delete this contact record?')){try{await post('/api/contacts/delete',{keys:[b.dataset.history]});await refresh()}catch(e){toast(e.message)}}});}
function fillSettings(){
 $("minYear").value=config.min_year;$("maxYear").value=config.max_year;
 $("minYear").max=$("maxYear").max=new Date().getFullYear()+1;
 $("minPrice").value=config.min_price;$("maxPrice").value=config.max_price;$("maxMileage").value=config.max_mileage;
 $("radius").value=config.radius;$("locationText").value=config.location_text||"";
 $("resolvedLocation").textContent=config.resolved_location?"Search center: "+config.resolved_location:"Enter a location and save settings.";
 $("excludeParts").checked=!!config.exclude_general_parts;$("excludeWords").value=(config.exclude_words||[]).join(", ");
 $("authorized").checked=!!config.marketplace_authorized;
 renderModels();
}
function renderModels(){
 $("modelGrid").innerHTML=(config.models||[]).map((m,i)=>`<label class="model-option"><input type="checkbox" data-model="${i}" checked> ${safe(m)} <button type="button" data-remove="${i}" title="Remove" style="border:0;background:none;color:#9a625a;cursor:pointer">×</button></label>`).join("");
 document.querySelectorAll("[data-remove]").forEach(b=>b.onclick=()=>{config.models.splice(Number(b.dataset.remove),1);renderModels();});
}
function switchTab(tab){
 document.querySelectorAll(".nav").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
 $("resultsPage").hidden=tab!=="results";$("settingsPage").hidden=tab!=="settings";
}
document.querySelectorAll(".nav").forEach(b=>b.onclick=()=>switchTab(b.dataset.tab));
$("quickFilter").addEventListener("input",renderTable);$("viewFilter").addEventListener("change",renderTable);
document.querySelectorAll("thead th[data-sort]").forEach(th=>th.onclick=()=>{let k=th.dataset.sort;if(sortKey===k)sortDir*=-1;else{sortKey=k;sortDir=(k==="price"||k==="mileage"||k==="year")?1:-1}renderTable()});
$("addModel").onclick=()=>{let v=$("customModel").value.trim();if(v&&!config.models.includes(v)){config.models.push(v);$("customModel").value="";renderModels()}};
$("saveSettings").onclick=async()=>{
 config.min_year=Number($("minYear").value);config.max_year=Number($("maxYear").value);
 config.models=[...document.querySelectorAll("[data-model]:checked")].map(el=>config.models[Number(el.dataset.model)]);
 config.min_price=Number($("minPrice").value);config.max_price=Number($("maxPrice").value);config.max_mileage=Number($("maxMileage").value);
 config.radius=Number($("radius").value);config.location_text=$("locationText").value;

 config.exclude_general_parts=$("excludeParts").checked;config.exclude_words=$("excludeWords").value.split(",").map(x=>x.trim()).filter(Boolean);
 config.marketplace_authorized=$("authorized").checked;
 const button=$("saveSettings");button.disabled=true;button.textContent="Saving…";
 try{const d=await post('/api/config',config);config=d.config;fillSettings();await refresh();toast("Settings saved");}catch(e){toast(e.message);$("resolvedLocation").textContent=e.message;}finally{button.disabled=false;button.textContent="Save settings";}
};
$("loginHelp").onclick=()=>toast("Close the dashboard, then double-click setup_facebook.bat to open the separate browser profile.");
$("searchButton").onclick=async()=>{const b=$("searchButton");b.disabled=true;try{await post('/api/search',{});toast('Search started');lastRunning=true;await pollDashboard();}catch(e){toast(e.message);b.disabled=false;}};
fillSettings();refresh();pollDashboard();setInterval(pollDashboard,1000);

