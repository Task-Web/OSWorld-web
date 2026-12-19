"use strict";
const $ = id => document.getElementById(id);
let snapshot, busy=false, detail=null, detailEpoch=0;
const views=["register","imports","activity"];
const statusOf=row=>!row?"awaiting":row.hard===0?"accepted":"blocked";
const statusText={awaiting:"Awaiting submission",accepted:"Cleared",blocked:"Needs correction"};
function elem(tag,text,cls){
  const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;
}
function cell(row,text,cls){const e=elem("td",text,cls);row.append(e);return e;}
function tag(state,text){return elem("span",text??statusText[state],"tag "+state);}
function empty(table,count,message){
  const row=elem("tr"),td=cell(row,message);td.colSpan=count;table.append(row);
}
function timecode(value){
  const t=Math.max(0,Math.floor(value));
  return Math.floor(t/60)+":"+String(t%60).padStart(2,"0");
}
function navigate(){
  const x=location.hash.slice(1),view=views.includes(x)?x:"register";
  for(const name of views)$(name).hidden=name!==view;
  for(const a of document.querySelectorAll("nav [data-view]")){
    if(a.dataset.view===view)a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  }
  if(view==="activity")renderHistory();
}
function renderRegister(){
  if(!snapshot)return;
  const cases=Object.values(snapshot.cases), rows=$("cases");
  const search=$("filter").value.trim().toLowerCase(), want=$("status-filter").value, fmt=$("format-filter").value, clubs=$("clubs-filter").value;
  const visible=cases.filter(c=>c.name.toLowerCase().includes(search)&&
      (!want||statusOf(snapshot.best[c.slug])===want)&&(!fmt||c.phased===(fmt==="halves"))&&(!clubs||c.teams===Number(clubs)));
  const out=document.createDocumentFragment();
  for(const c of visible){
    const row=elem("tr"),label=cell(row);
    const link=elem("button",c.league,"calendar-link");
    link.type="button";link.setAttribute("aria-label","Open "+c.name);link.onclick=()=>openCalendar(c);
    label.append(link,elem("span",c.division,"subline"));
    cell(row,c.teams,"numbers");cell(row,c.slots,"numbers");cell(row,c.phased?"Two halves":"Open rounds");
    const best=snapshot.best[c.slug], state=statusOf(best);
    row.className="row-"+state;
    cell(row).append(tag(state));
    cell(row,best?.soft??"—","numbers");
    const a=elem("a","XML");a.href="/instances/"+c.slug;a.setAttribute("aria-label","Download input for "+c.name);cell(row).append(a);
    out.append(row);
  }
  rows.replaceChildren(out);
  if(!visible.length)empty(rows,7,"No calendars match these filters.");
  $("shown").textContent=visible.length+" calendars displayed";
}
function renderHistory(){
  if(!snapshot)return;
  const table=$("history");table.replaceChildren();
  for(const r of snapshot.activity??[]){
    const t=elem("tr");
    cell(t,snapshot.cases[r.case]?.name??"Schedule");
    cell(t,timecode(r.elapsed),"numbers");
    cell(t,r.hard,"numbers");cell(t,r.soft,"numbers");cell(t).append(tag(statusOf(r)));table.append(t);
  }
  if(!table.rows.length)empty(table,5,"No schedules have been submitted during this window.");
}
function syncButtons(){
  const n=$("files").files.length, expire=snapshot&&snapshot.elapsed>=snapshot.limit;
  $("check").disabled=busy||!n||n>45;
  $("submit").disabled=busy||!n||n>45||!!expire;
  $("choose").disabled=busy;$("clear-files").disabled=busy||!n;
}
function update(data){
  const signature=JSON.stringify([data.best,data.activity]), changed=!snapshot||snapshot.sig!==signature;
  snapshot={...data,sig:signature};
  const total=Object.keys(data.cases).length, received=Object.keys(data.best).length;
  $("total").textContent=total;$("coverage").textContent=data.feasible_count;
  $("corrections").textContent=received-data.feasible_count;$("pending").textContent=total-received;
  if(changed){renderRegister();renderHistory();}
  syncButtons();
}
async function poll(){
  if(busy)return;
  try{const r=await fetch("/api/status");if(r.ok)update(await r.json());}catch{}
}
function newSelection(){
  const n=$("files").files.length;
  $("selection").textContent=n===0?"No files selected":n===1?"1 file selected":n+" files selected";
  $("notice").textContent=n>45?"Select up to 45 files per batch.":"";
  $("result-panel").hidden=true;
  syncButtons();
}
async function batch(action){
  if(busy)return;
  const files=Array.from($("files").files);
  if(!files.length||files.length>45)return;
  busy=true;syncButtons();
  $("notice").textContent=action==="check"?"Validating schedules…":"Recording submissions…";
  try{
    const contents=await Promise.all(files.map(async f=>({xml:await f.text()})));
    const r=await fetch("/api/batch-"+action,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({files:contents})});
    const data=await r.json();if(!r.ok)throw Error(data.error);
    update(data);
    const table=$("results");table.replaceChildren();
    for(const x of data.results){
      const row=elem("tr");
      cell(row,data.cases[x.case]?.name??"Unmatched document");
      cell(row,x.hard??"—","numbers");cell(row,x.soft??"—","numbers");
      const outcome=cell(row);
      if(x.error){outcome.append(tag("blocked",x.error));}
      else if(x.submitted){outcome.append(tag(statusOf(x),x.duplicate?"Receipt already on file":x.hard===0?"Cleared · receipt saved":"Needs correction · receipt saved"));}
      else{outcome.append(tag(x.hard===0?"preview":"blocked",x.hard===0?"Clear on preview":"Needs correction"));}
      table.append(row);
    }
    $("result-panel").hidden=false;
    $("notice").textContent=action==="check"?"Validation complete. No submissions recorded.":"Submission processed. Review the receipt outcomes below.";
  }catch(e){$("notice").textContent=e.message;}finally{busy=false;syncButtons();await poll();}
}
function renderMatches(){
  if(!detail)return;
  const round=Number($("round-filter").value);
  const rows=detail.matches.filter(x=>x.round===round),table=$("matches");table.replaceChildren();
  for(const fixture of rows){const row=elem("tr");cell(row,fixture.home);cell(row,fixture.away);table.append(row);}
  if(!rows.length)empty(table,2,"No fixtures in this round.");
}
async function openCalendar(item){
  const request=++detailEpoch;
  detail=null;
  $("calendar-title").textContent=item.name;
  $("calendar-status").textContent="Loading calendar…";
  $("calendar-download").href="/instances/"+item.slug;
  $("calendar-matches").hidden=$("round-label").hidden=true;
  $("calendar-dialog").showModal();
  try{
    const r=await fetch("/api/calendars/"+item.slug);
    if(!r.ok)throw new Error("Unable to load calendar.");
    const d=await r.json();
    if(request!==detailEpoch||!$("calendar-dialog").open)return;
    detail=d;
    const intro=d.teams+" clubs · "+d.slots+" rounds · "+(d.phased?"Two halves":"Open rounds");
    $("calendar-status").textContent=intro+(d.best?" · "+statusText[statusOf(d.best)]+".":" · No schedule has been submitted.");
    if(d.matches.length){
      $("round-filter").replaceChildren(...Array.from({length:d.slots},(_,i)=>elem("option",i+1)));
      $("round-label").hidden=$("calendar-matches").hidden=false;renderMatches();
    }
  }catch(e){if(request===detailEpoch)$("calendar-status").textContent=e.message;}
}
$("choose").onclick=()=>$("files").click();
$("files").onchange=newSelection;
$("clear-files").onclick=()=>{$("files").value="";newSelection();};
$("check").onclick=()=>batch("check");$("submit").onclick=()=>batch("submit");
$("filter").oninput=renderRegister;$("status-filter").onchange=$("format-filter").onchange=$("clubs-filter").onchange=renderRegister;
$("conflicts").onclick=()=>{$("status-filter").value="blocked";renderRegister();};
$("reset").onclick=()=>{$("filter").value=$("format-filter").value=$("status-filter").value=$("clubs-filter").value="";renderRegister();};
$("round-filter").onchange=renderMatches;
window.addEventListener("hashchange",navigate);
navigate();poll();setInterval(poll,4000);
