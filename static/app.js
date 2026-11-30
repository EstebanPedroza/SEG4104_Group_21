
"use strict";
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
const kg = value => value == null ? "—" : Number(value).toLocaleString(undefined, {maximumFractionDigits:3}) + " kg";
const timeOf = ms => ms == null ? "—" : new Date(ms).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit"});
const fullTime = ms => ms == null ? "—" : new Date(ms).toLocaleString();
const titles = {inventory:["Kitchen inventory","Current stock and reorder recommendations for five ingredient stations."],
  activity:["Activity log","The latest 100 delivery, waste and correction entries."],
  waste:["Waste report","All recorded waste, grouped by ingredient and reason."]};
const labels = {normal:"In range",awaiting:"Awaiting new reading",pending:"First low reading",low:"Low stock",invalid:"Invalid reading",stale:"Stale"};
let data = null, tab = "inventory", filter = "all", offset = 0, seq = 0, noticeTimer = 0;
let nextAction = null, detail = null, staleTimer = 0, lastSnapshot = "";
const modal = $("#dialog");
async function request(path, body) {
  const response = await fetch(path, body === undefined ? {cache:"no-store"} : {
    method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)
  });
  const out = await response.json();
  if (!response.ok) throw new Error(out.error || "The request failed.");
  return out;
}
function notify(message) {
  clearTimeout(noticeTimer);
  $("#notice").textContent = message; $("#notice").hidden = false;
  noticeTimer = setTimeout(() => { $("#notice").hidden = true; }, 5000);
}
function errorMessage(err) {
  const area = modal.open ? $("#dialog-content .error") : $("#connection");
  if (area) { area.textContent = err.message; area.hidden = false; }
}
function stateOf(s) {
  return s.last_seen_at === null || Date.now() + offset - s.last_seen_at >= 120000 ? "stale" : s.state;
}
function action(label, cmd, primary=false) {
  return `<button type="button" class="btn${primary?" primary":""}" data-cmd="${cmd}">${label}</button>`;
}
function badge(s) {
  const state = stateOf(s);
  return `<span class="pill ${state}">${labels[state]}</span>`;
}
function stationName(id) { return data.stations.find(s => s.device_id === id); }
function metric(label, value) { return `<div class="metric"><p class="metric-label">${label}</p><p class="metric-value">${value}</p></div>`; }
function table(heads, rows) {
  return `<div class="scroll"><table><thead><tr>${heads.map(h=>"<th scope='col'>"+h+"</th>").join("")}</tr></thead><tbody>${rows}</tbody></table></div>`;
}
function renderView() {
  if (!data) return;
  $("#title").textContent=titles[tab][0]; $("#subtitle").textContent=titles[tab][1];
  $("#account").textContent=data.role ? (data.role==="manager"?"Manager":"Staff")+" · Sign out" : "Sign in";
  document.querySelectorAll("[data-tab]").forEach(button => {
    button.classList.toggle("active",button.dataset.tab===tab);
    if (button.dataset.tab===tab) button.setAttribute("aria-current","page"); else button.removeAttribute("aria-current");
  });
  const all=data.stations, alerts=all.filter(s=>stateOf(s)==="low").length, stale=all.filter(s=>stateOf(s)==="stale").length;
  const sum=data.waste.reduce((total,row)=>total+Math.round(row.weight_kg*1000),0)/1000;
  if(tab==="inventory") {
    $("#actions").innerHTML=action("Simulate reading","reading")+action("Log entry","entry",true);
    const stations=all.filter(s=>filter==="all" || stateOf(s)===filter);
    const rows=stations.map(s=>{
      const state=stateOf(s), held=state==="stale"||state==="invalid";
      const review=held?"Held for fresh data":s.decision?s.decision.choice:s.recommended_kg>0?"Awaiting review":"At target";
      return `<tr><td><button class="station-link" data-device="${s.device_id}">${esc(s.name)}</button><span class="sub">${s.device_id} · ${esc(s.ingredient_id)}</span></td>
        <td><strong>${kg(s.net_kg)}</strong><progress aria-label="Stock relative to target" class="progress" value="${Math.min(s.net_kg??0,s.target_kg)}" max="${s.target_kg||1}"></progress></td>
        <td>${kg(s.threshold_kg)}<span class="sub">Target ${kg(s.target_kg)}</span></td><td>${badge(s)}</td>
        <td title="${esc(fullTime(s.last_seen_at))}">${timeOf(s.last_seen_at)}<span class="sub">${esc(s.reading_status)} reading</span></td>
        <td>${held?"—":kg(s.recommended_kg)}<span class="sub">${esc(review)}</span></td></tr>`;
    }).join("");
    const opts=[["all","All stations"],["low","Low stock"],["stale","Stale"],["pending","First low reading"],["invalid","Invalid reading"]].map(([v,t])=>`<option value="${v}" ${filter===v?"selected":""}>${t}</option>`).join("");
    $("#view").innerHTML=`<div class="metric-grid">${metric("Stations",all.length)}${metric("Low-stock alerts",alerts)}${metric("Stale stations",stale)}${metric("Logged waste",kg(sum))}</div>
      <section class="panel"><div class="panelhead"><h2>Ingredient containers</h2><select class="filter" id="filter" aria-label="Filter stations">${opts}</select></div>
      ${table(["Ingredient / station","Last valid weight","Low threshold","Stock status","Latest report","Suggested reorder"],rows)}
      ${rows?"":'<p class="empty">No stations match this filter.</p>'}
      <div class="foot">Select an ingredient to inspect its readings or review a recommendation.</div></section>`;
  } else if(tab==="activity") {
    $("#actions").innerHTML=action("Log entry","entry",true);
    const rows=data.entries.map(e=>`<tr><td>${esc(fullTime(e.at))}</td><td class="celltitle">${esc(e.ingredient)}</td><td>${esc(e.kind)}</td>
      <td>${kg(e.quantity_kg)}</td><td>${esc(e.reason||"—")}<span class="sub">${esc(e.note)}</span></td><td>${esc(e.author)}</td></tr>`).join("");
    $("#view").innerHTML=`<section class="panel"><div class="panelhead"><h2>Inventory entries</h2></div>${table(["Time","Ingredient","Type","Quantity","Reason / note","Author"],rows)}
      <div class="foot">Entries explain movements. Weighing stations supply the measured stock.</div></section>`;
  } else {
    $("#actions").innerHTML='<a class="btn primary" href="/api/waste.csv" download>Export CSV</a>';
    const rows=data.waste.map(r=>`<tr><td class="celltitle">${esc(r.ingredient)}</td><td>${esc(r.reason)}</td><td>${r.entry_count}</td><td>${kg(r.weight_kg)}</td></tr>`).join("");
    $("#view").innerHTML=`<section class="panel"><div class="panelhead"><h2>Waste by ingredient and reason</h2><strong>${kg(sum)} total</strong></div>
      ${table(["Ingredient","Reason","Entries","Discarded weight"],rows)}
      ${rows?"":'<p class="empty">No waste entries have been recorded.</p>'}</section>`;
  }
  $("#view").setAttribute("aria-busy","false");
}
async function refresh() {
  const ticket=++seq;
  try {
    const snapshot=await request("/api/dashboard");
    if(ticket!==seq) return;
    data=snapshot;offset=snapshot.as_of-Date.now();
    clearTimeout(staleTimer);
    const untilStale=snapshot.stations.map(s=>s.last_seen_at+120000-snapshot.as_of).filter(n=>n>0);
    if(untilStale.length) staleTimer=setTimeout(()=>renderView(),Math.min(...untilStale)+1);
    $("#connection").hidden=true;
    const signature=JSON.stringify({...snapshot,as_of:0});
    if(signature!==lastSnapshot){lastSnapshot=signature;renderView();}
  } catch(err) { if(ticket===seq){$("#connection").textContent="Inventory could not refresh. "+err.message;$("#connection").hidden=false;} }
}
function dialog(title, body) {
  $("#dialog-title").textContent=title;
  $("#dialog-content").innerHTML='<p class="error" role="alert"></p>'+body;
  if(!modal.open) modal.showModal();
}
function field(label, control) { return `<label class="field">${label}${control}</label>`; }
function stationSelect(id) {
  return `<select name="device_id">${data.stations.map(s=>`<option value="${s.device_id}" ${s.device_id===id?"selected":""}>${esc(s.name)} · ${s.device_id}</option>`).join("")}</select>`;
}
function numberBox(name,value,min="0",max="10") {
  return `<input required type="number" step="0.001" min="${min}" max="${max}" name="${name}" value="${value??""}">`;
}
function submit(label) { return `<button class="btn primary" type="submit">${label}</button>`; }
function showLogin(after) {
  nextAction=after;
  dialog("Sign in",`<p class="hint">Use a lab account to record readings and entries. Managers can also change settings and review reorders.</p>
    <form data-form="login">${field("Role",'<select name="role"><option value="manager">Manager</option><option value="staff">Staff</option></select>')}
    ${field("Password",'<input name="password" type="password" autocomplete="current-password" required>')}
    <p class="hint">Default lab passwords are <code>manager-demo</code> and <code>staff-demo</code>.</p>${submit("Sign in")}</form>`);
}
function gated(fn) { if(!data?.role) showLogin(fn); else fn(); }
function showReading(id) {
  const s=stationName(id)||data.stations[0];
  dialog("Simulate a sensor reading",`<p class="hint">The simulator assigns the device’s ingredient ID and a UTC timestamp. A second valid low reading confirms an alert.</p>
    <form data-form="reading">${field("Station",stationSelect(s.device_id))}
    ${field("Reading status",'<select name="status"><option value="valid">Valid</option><option value="invalid">Invalid</option></select>')}
    ${field("Net weight (kg)",numberBox("net_kg",s.net_kg))}
    <div class="button-row">${submit("Send reading")}${action("Refresh all five stations","refresh-all")}</div></form>
    <p class="hint" style="margin-top:13px">Refresh all five sends one valid sample per station using its last measured weight.</p>`);
}
function showEntry(id) {
  dialog("Log an inventory entry",`<p class="hint">The entry records what happened. The next valid sensor reading establishes the current weight.</p>
    <form data-form="entry">${field("Station",stationSelect(id))}
    ${field("Entry type",'<select name="kind"><option value="waste">Waste</option><option value="delivery">Delivery</option><option value="correction">Correction</option></select>')}
    <div class="two">${field("Quantity (kg)",numberBox("quantity_kg","",0.001,1000))}<div id="reason"></div></div>
    ${field("Note (optional)",'<input name="note" maxlength="240">')}${submit("Save entry")}</form>`);
  const bytes=crypto.getRandomValues(new Uint8Array(16));
  $("#dialog-content form").dataset.key=Array.from(bytes,n=>n.toString(16).padStart(2,"0")).join("");
  entryFields($("#dialog-content form"));
}
function entryFields(f) {
  const kind=f.elements.kind.value;
  f.elements.quantity_kg.min=kind==="correction"?"-1000":"0.001";
  if(kind==="waste") $("#reason").innerHTML=field("Waste reason",`<select name="reason">${data.waste_reasons.map(x=>"<option>"+esc(x)+"</option>").join("")}</select>`);
  else if(kind==="correction") $("#reason").innerHTML=field("Correction reason",'<input required name="reason" maxlength="100">');
  else $("#reason").innerHTML=field("Delivery reference (optional)",'<input name="reason" maxlength="100">');
}
function showDetail(id) {
  const s=stationName(id);detail={device_id:id,basis_at:s.last_valid_at,target_kg:s.target_kg};
  const canReview=data.role==="manager" && s.recommended_kg>0 && !["invalid","stale"].includes(stateOf(s));
  const rows=s.readings.map(r=>`<tr><td>${esc(fullTime(r.at))}</td><td>${esc(r.status)}</td><td>${kg(r.net_kg)}</td></tr>`).join("");
  dialog(s.name,`<p class="hint">${s.device_id} · ${esc(s.ingredient_id)} · Simulated station</p>${badge(s)}
    <dl class="facts"><div><dt>Last valid weight</dt><dd>${kg(s.net_kg)}</dd></div><div><dt>Suggested reorder</dt><dd>${["stale","invalid"].includes(stateOf(s))?"Held":kg(s.recommended_kg)}</dd></div>
    <div><dt>Last valid reading</dt><dd>${esc(timeOf(s.last_valid_at))}</dd></div><div><dt>Review</dt><dd>${esc(s.decision?.choice||"No decision")}</dd></div></dl>
    ${canReview?'<div class="button-row">'+action("Acknowledge","acknowledged",true)+action("Dismiss","dismissed")+"</div>":""}
    <h3>Recent sensor readings</h3><div class="scroll"><table class="history"><thead><tr><th>Local time</th><th>Status</th><th>Net weight</th></tr></thead><tbody>${rows}</tbody></table></div>
    <h3>Stock settings</h3>${data.role==="manager"?`<form data-form="settings"><div class="two">
    ${field("Low threshold (kg)",numberBox("threshold_kg",s.threshold_kg))}${field("Target (kg)",numberBox("target_kg",s.target_kg))}</div>${submit("Save settings")}</form>`:
    `<p class="hint">Threshold ${kg(s.threshold_kg)} · Target ${kg(s.target_kg)}. Sign in as manager to edit.</p>`}
    <div class="divider"></div>${action("Simulate reading","device-reading")}`);
}
async function handle(cmd) {
  if(cmd==="reading") return gated(()=>showReading());
  if(cmd==="entry") return gated(()=>showEntry());
  if(cmd==="device-reading") return gated(()=>showReading(detail.device_id));
  if(cmd==="refresh-all"){
    for(const s of data.stations) await request("/api/readings",{device_id:s.device_id,ingredient_id:s.ingredient_id,status:"valid",net_kg:s.net_kg??0});
    modal.close();await refresh();notify("Five simulated readings recorded.");return;
  }
  if(cmd==="acknowledged"||cmd==="dismissed") {
    await request("/api/decisions",{...detail,choice:cmd});modal.close();await refresh();notify("Recommendation "+cmd+".");
  }
}
document.addEventListener("click",async event=>{
  const b=event.target.closest("button");if(!b) return;
  try {
    if(b.dataset.tab){tab=b.dataset.tab;renderView();}
    else if(b.id==="close"){modal.close();}
    else if(b.id==="account"){
      if(!data?.role) showLogin(null);
      else {await request("/api/logout",{});await refresh();notify("Signed out.");}
    } else if(b.dataset.device){showDetail(b.dataset.device);}
    else if(b.dataset.cmd){b.disabled=true;try{await handle(b.dataset.cmd);}finally{b.disabled=false;}}
  } catch(err){errorMessage(err);}
});
document.addEventListener("change",event=>{
  const el=event.target;
  if(el.id==="filter"){filter=el.value;renderView();$("#filter").focus();return;}
  const f=el.form;if(!f) return;
  if(f.dataset.form==="entry" && el.name==="kind") entryFields(f);
  if(f.dataset.form==="reading"){
    if(el.name==="device_id") f.elements.net_kg.value=stationName(el.value).net_kg??"";
    if(el.name==="status") f.elements.net_kg.disabled=el.value==="invalid";
  }
});
document.addEventListener("submit",async event=>{
  event.preventDefault();
  const f=event.target, values=Object.fromEntries(new FormData(f));
  const b=f.querySelector('[type="submit"]');b.disabled=true;
  try {
    if(f.dataset.form==="login"){
      await request("/api/session",values);await refresh();
      const fn=nextAction;nextAction=null;modal.close();if(fn)fn();else notify("Signed in as "+values.role+".");
    } else {
      let message;
      if(f.dataset.form==="reading"){
        const s=stationName(values.device_id);
        await request("/api/readings",{...values,ingredient_id:s.ingredient_id,net_kg:values.status==="valid"?values.net_kg:null});
        message="Simulated reading recorded.";
      } else if(f.dataset.form==="settings"){
        await request("/api/settings",{...values,device_id:detail.device_id});message="Stock settings saved.";
      } else {
        await request("/api/entries",{...values,request_id:f.dataset.key});message="Inventory entry saved.";
      }
      modal.close();await refresh();notify(message);
    }
  } catch(err){errorMessage(err);}finally{b.disabled=false;}
});
refresh();
setInterval(()=>{ if(!document.hidden) refresh(); },3000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
