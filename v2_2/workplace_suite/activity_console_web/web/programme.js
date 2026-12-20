const STAGE_OPTIONS=[{id:'',name:'Select stage category\u2026'},{id:'setup',name:'Preparation / setup'},{id:'public',name:'Public introduction'},{id:'restricted',name:'Controlled demonstration'},{id:'defense',name:'Defense'},{id:'clearance',name:'Clearance'},{id:'briefing',name:'Plenary briefing'},{id:'poster',name:'Poster / showcase'},{id:'break',name:'Interval / changeover'}];

function ensureActivityConsoleStyles(){
  if(document.getElementById('activity-console-styles'))return;
  const style=document.createElement('style');
  style.id='activity-console-styles';
  style.textContent=`
#app.programme .sidebar a[href="/programme"],
#app.coordination .sidebar a[href="/coordination"]{
  background:#dceafb;color:#0c5497;font-weight:600;
}
#app.programme main.content,
#app.coordination main.content{
  padding:22px 26px;overflow-x:hidden;
}
#app.programme table,
#app.coordination table{
  min-width:0;width:100%;
}
#app.programme .tablewrap,
#app.coordination .tablewrap{
  border:1px solid #e2e8f0;border-radius:8px;background:#fff;margin-bottom:20px;overflow-x:auto;
}
#app.programme table th,
#app.coordination table th{
  background:#f8fafc;color:#475569;font-size:12px;font-weight:600;padding:11px 14px;border-bottom:1px solid #e2e8f0;
}
#app.programme table td,
#app.coordination table td{
  padding:11px 14px;border-bottom:1px solid #f1f5f9;font-size:13.5px;
}
#app.coordination main.content>table{
  background:#fff;border:1px solid #e2e8f0;border-radius:8px;border-collapse:separate;border-spacing:0;overflow:hidden;margin-bottom:22px;
}
#app.coordination .pagehead button[data-bc-new]{
  background:#0f6cbd;color:#fff;border-color:#0f6cbd;font-weight:600;padding:9px 16px;border-radius:6px;
}
#app.coordination .pagehead button[data-bc-new]:hover{background:#0c5ca3}
#app.programme .pagehead{margin-bottom:16px}
#app.programme .ac-section-head{
  display:flex;align-items:center;gap:8px;margin:20px 0 10px;
}
#app.programme .ac-section-head h2{margin:0;font-size:17px;font-weight:600;color:#0f172a}
#app.programme .ac-count-badge{
  display:inline-flex;align-items:center;justify-content:center;min-width:22px;height:20px;
  padding:0 7px;border-radius:999px;background:#f1f5f9;color:#475569;font-size:11.5px;font-weight:600;
}
#app.programme .ac-empty-state{
  background:#fff;border:1px dashed #cbd5e1;border-radius:8px;padding:16px 18px;
  color:#64748b;font-size:13px;margin-bottom:18px;
}
.ac-action-hub{
  background:#fff;border:1px solid #e2e8f0;border-radius:10px;
  box-shadow:0 1px 3px rgba(15,23,42,.04);margin-bottom:14px;overflow:hidden;
}
.ac-tier{padding:14px 18px}
.ac-tier + .ac-tier{border-top:1px solid #eef2f6}
.ac-tier-primary{background:#fff}
.ac-tier-review{background:#fafbfc}
.ac-tier-archive{background:#fafbfc}
.ac-tier-header{
  display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px;flex-wrap:wrap;
}
.ac-group-label{
  font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#64748b;
}
.ac-tier-status{
  font-size:11.5px;font-weight:500;color:#475569;background:#f1f5f9;
  padding:2px 9px;border-radius:999px;border:1px solid #e2e8f0;
}
.ac-tier-status.is-published{background:#ecfdf5;color:#047857;border-color:#a7f3d0}
.ac-tier-status.is-review{background:#fffbeb;color:#b45309;border-color:#fde68a}
.ac-btn-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.ac-btn{
  border-radius:6px;font-size:13px;line-height:1.25;padding:8px 13px;
  font-weight:500;transition:background .12s,border-color .12s,color .12s;
}
.ac-btn-neutral{
  background:#fff;color:#1e293b;border:1px solid #cbd5e1;
}
.ac-btn-neutral:hover:not(:disabled){background:#f8fafc;border-color:#94a3b8}
.ac-tier-review .ac-btn-neutral{border-color:#8996a5}
.ac-tier-subgroups{
  display:flex;flex-wrap:wrap;gap:14px 24px;
}
.ac-subgroup{display:flex;flex-direction:column;gap:7px}
.ac-subgroup-label{
  font-size:10.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:#64748b;
}
#app.programme .completion-panel{
  background:#f8fafc;border:1px solid #dbe4ee;border-radius:8px;padding:12px 18px;margin-top:0;
  display:flex;align-items:center;gap:12px;flex-wrap:wrap;
}
#app.programme .completion-panel strong{color:#0f172a;font-size:13.5px}
#app.programme .completion-panel p{color:#475569;font-size:13px;margin:0}
#app.programme .completion-panel button[data-stage-submit]{
  border-radius:6px;padding:8px 15px;font-size:13px;
}
.ac-modal-empty{
  margin:4px 0 0;padding:12px 14px;border-radius:6px;
  background:#f8fafc;border:1px solid #e2e8f0;color:#475569;font-size:13px;line-height:1.5;
}
.ac-access-grid{grid-template-columns:1fr 1fr;gap:10px 14px}
.ac-access-grid .field{margin:0}
@media(max-width:640px){.ac-access-grid{grid-template-columns:1fr}}

/* Compact, searchable New change request modal on /coordination */
dialog.booking-change-dialog{
  width:min(1080px,95vw);max-width:1080px;max-height:92vh;border-radius:10px;
}
dialog.booking-change-dialog>form>header{
  padding:13px 20px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;
  background:#f8fafc;border-bottom:1px solid #e2e8f0;
}
dialog.booking-change-dialog>form>header h2{font-size:18px;color:#0f172a}
.ac-bc-applicant{
  font-size:12px;color:#475569;background:#fff;border:1px solid #dbe4ee;
  padding:3px 10px;border-radius:999px;font-weight:500;
}
dialog.booking-change-dialog>form>section{
  padding:12px 20px;max-height:calc(90vh - 114px);overflow-y:auto;
}
dialog.booking-change-dialog>form>footer{
  padding:11px 20px;background:#fafbfc;border-top:1px solid #e2e8f0;
}
.ac-bc-top-grid{
  display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:14px;
  align-items:start;margin-bottom:10px;padding-bottom:10px;border-bottom:1px solid #eef2f6;
}
.ac-bc-top-left .field{margin-bottom:8px;font-size:12.5px}
.ac-bc-top-left .field:last-child{margin-bottom:0}
.ac-bc-top-left .field input{margin-top:4px;padding:6px 9px;font-size:13px}
.ac-bc-top-right .field{margin-bottom:0;font-size:12.5px}
.ac-sr-select{
  position:absolute!important;width:1px!important;height:1px!important;
  overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important;
  border:0!important;padding:0!important;margin:0!important;
}
.ac-coeditor-head{
  display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px;
}
.ac-coeditor-meta{font-size:11.5px;color:#64748b;font-weight:500}
.ac-coeditor-picker{
  border:1px solid #cbd5e1;border-radius:6px;background:#fff;overflow:hidden;
}
.ac-coeditor-search{
  display:block;width:100%!important;margin:0!important;padding:6px 10px!important;
  border:0!important;border-bottom:1px solid #e2e8f0!important;border-radius:0!important;
  font-size:12.5px!important;background:#f8fafc!important;color:#0f172a!important;
}
.ac-coeditor-search:focus{background:#fff!important;outline:none;box-shadow:inset 0 -2px 0 #0f6cbd}
.ac-coeditor-chips{
  display:flex;flex-wrap:wrap;gap:4px;padding:5px 8px;background:#eff6fc;border-bottom:1px solid #dbeafe;
}
.ac-coeditor-chips:empty{display:none}
.ac-chip{
  display:inline-flex;align-items:center;gap:4px;background:#fff;border:1px solid #bfdbfe;
  color:#0c5497;border-radius:999px;padding:1px 6px 1px 8px;font-size:11.5px;font-weight:500;
}
.ac-chip button{
  border:0;background:none;padding:0 2px;color:#0c5497;font-size:13px;line-height:1;cursor:pointer;
}
.ac-chip button:hover{color:#991b1b;background:none}
.ac-coeditor-list{
  max-height:78px;overflow-y:auto;padding:0;
}
.ac-coeditor-item{
  display:flex;align-items:center;gap:8px;height:26px;padding:0 10px;cursor:pointer;
  font-size:12.5px;color:#1e293b;margin:0;box-sizing:border-box;
}
.ac-coeditor-item:hover{background:#f1f5f9}
.ac-coeditor-item.is-selected{background:#eff6fc}
.ac-coeditor-item input[type=checkbox]{
  width:14px!important;height:14px!important;margin:0!important;flex-shrink:0;accent-color:#0f6cbd;
}
.ac-coeditor-name{font-weight:500;white-space:nowrap}
.ac-coeditor-dept{
  color:#64748b;font-size:11.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin-left:auto;
}
.ac-coeditor-empty{padding:8px 10px;font-size:12px;color:#64748b}
.ac-coeditor-more{
  padding:4px 10px;font-size:11px;color:#64748b;background:#f8fafc;border-top:1px solid #f1f5f9;
}
.ac-bc-sec-head{
  display:flex;align-items:center;justify-content:space-between;gap:10px;margin:8px 0 6px;
}
.ac-bc-sec-head h3{margin:0;font-size:14.5px;font-weight:600;color:#0f172a}
.ac-bc-sec-head button{
  padding:5px 11px;font-size:12.5px;border-radius:5px;border-color:#cbd5e1;background:#fff;color:#0c5497;font-weight:500;
}
.ac-bc-sec-head button:hover{background:#eff6fc;border-color:#93c5fd}
dialog.booking-change-dialog .bc-row,
dialog.booking-change-dialog .bc-support{
  margin:6px 0 10px;padding:10px 12px 10px;border:1px solid #dbe4ee;border-radius:8px;background:#fcfdff;
}
dialog.booking-change-dialog .bc-row legend,
dialog.booking-change-dialog .bc-support legend{
  font-size:12.5px;font-weight:600;color:#334155;padding:0 6px;
}
dialog.booking-change-dialog .bc-grid{
  display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px 10px;
}
@media(min-width:960px){
  dialog.booking-change-dialog .bc-row .bc-grid>.field:nth-child(9),
  dialog.booking-change-dialog .bc-row .bc-grid>.field:nth-child(10){
    grid-column:span 2;
  }
  dialog.booking-change-dialog .bc-row .bc-grid>.field:nth-child(n+5):nth-child(-n+8){
    padding-top:6px;border-top:1px dashed #e2e8f0;
  }
}
dialog.booking-change-dialog .bc-grid .field{
  margin:0;font-size:12px;color:#475569;
}
dialog.booking-change-dialog .bc-grid .field input,
dialog.booking-change-dialog .bc-grid .field select{
  margin-top:3px;padding:5px 8px;font-size:12.5px;border-color:#cbd5e1;
}
dialog.booking-change-dialog [data-bc-remove]{
  margin-top:8px;padding:4px 10px;font-size:12px;color:#991b1b;border-color:#fecaca;background:#fff;
}
dialog.booking-change-dialog [data-bc-remove]:hover{background:#fef2f2}
@media(max-width:959px){
  .ac-bc-top-grid{grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:10px}
  dialog.booking-change-dialog .bc-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 10px}
  dialog.booking-change-dialog .bc-row .bc-grid>.field:nth-child(5),
  dialog.booking-change-dialog .bc-row .bc-grid>.field:nth-child(6){padding-top:6px;border-top:1px dashed #e2e8f0}
  .ac-coeditor-list{max-height:78px}
}
@media(max-width:640px){
  .ac-bc-top-grid{grid-template-columns:1fr}
  dialog.booking-change-dialog .bc-grid{grid-template-columns:1fr}
}
`;
  document.head.appendChild(style);
}

function projectTitle(p){
  const id=String(p?.id||'').trim();
  const generic=id?new RegExp('^(?:slot\\s+)?'+id.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'$','i'):null;
  for(const candidate of [p?.title,p?.description,p?.name]){
    const text=String(candidate||'').trim();
    if(text&&(!generic||!generic.test(text)))return text;
  }
  return '';
}

function projectFaculty(p){
  const owner=S?.users?.find(u=>u.id===p?.owner);
  if(!owner)return '';
  const dept=S?.departments?.find(d=>d.id===owner.department)?.name;
  if(dept)return dept;
  const parts=String(owner.name||'').split(' — ');
  return parts[1]||parts[0]||'';
}

function projectDisplayLabel(p,includeCounts=true){
  if(!p)return '';
  const id=String(p.id||'').trim();
  const base=String(p.name||'').trim()||(id?'Slot '+id:'');
  const title=projectTitle(p);
  let label;
  if(title){
    const baseIsSlot=/^slot\s+/i.test(base)||base.toLowerCase()===id.toLowerCase();
    if(baseIsSlot)label=`${base} — ${title}`;
    else if(id&&/^[A-Z]\d+$/i.test(id)&&!title.toLowerCase().startsWith(id.toLowerCase()))label=`Slot ${id} — ${title}`;
    else label=title;
  }else{
    const fac=projectFaculty(p);
    label=fac?`${base} — ${fac}`:base;
  }
  if(includeCounts&&id){
    const stageCount=(S?.programme_slots||[]).filter(r=>r.project===id).length;
    const matCount=(S?.project_materials||[]).filter(m=>m.project===id).length;
    const badges=[
      stageCount?`${stageCount} ${stageCount===1?'stage':'stages'}`:'',
      matCount?`${matCount} ${matCount===1?'file':'files'}`:''
    ].filter(Boolean).join(', ');
    if(badges)label+=` (${badges})`;
  }
  return label;
}

function projectOptions(rows){
  return rows.map(p=>({id:p.id,name:projectDisplayLabel(p,true)}));
}

function projectCellHtml(projectId,ownerId){
  const p=(S?.activity_projects||[]).find(x=>x.id===projectId);
  const title=p?projectTitle(p):'';
  const main=title?`${esc(projectId)} — ${esc(title)}`:esc(projectId);
  return ownerId?`<strong>${main}</strong><br><small class="subtle">${esc(name(ownerId))}</small>`:`<strong>${main}</strong>`;
}

function programmeReviewStatusPill(){
  const p=S?.programme||{};
  const rev=p.revision||1;
  if(p.published_revision!=null&&p.published_revision===rev){
    return `<span class="ac-tier-status is-published">Published rev ${esc(p.published_revision)}</span>`;
  }
  if(p.published_revision!=null){
    const suffix=p.review_requested?' · Agreement requested':'';
    return `<span class="ac-tier-status">Draft rev ${esc(rev)} (last published: rev ${esc(p.published_revision)})${suffix}</span>`;
  }
  if(p.review_requested)return `<span class="ac-tier-status is-review">Rev ${esc(rev)} · Agreement requested</span>`;
  return `<span class="ac-tier-status">Rev ${esc(rev)} · Draft</span>`;
}

function baseWorkspaceActions(){
  if(!directEntry())return '';
  const isLife=lifecyclePage();
  const primaryDecomposed=S.project?.handbook_input_variant==='decomposed-v2'
    ?'<button class="ac-btn ac-btn-neutral" data-add-slot>Schedule stage</button><button class="ac-btn ac-btn-neutral" data-add-material>Project materials</button>'
    :'';
  const primaryButtons=`${primaryDecomposed}<button class="ac-btn ac-btn-neutral" data-programme="request_budget">Budget request</button><button class="ac-btn ac-btn-neutral" data-programme="access">Visitor access record</button>`;
  const reviewButtons=`<button class="ac-btn ac-btn-neutral" data-programme="request_review">Request agreement</button><button class="ac-btn ac-btn-neutral" data-programme="confirm">Confirm programme</button><button class="ac-btn ac-btn-neutral" data-programme="publish">Publish</button>`;
  const archiveButtons=`<button class="ac-btn ac-btn-neutral" data-programme="archive">File archive</button><button class="ac-btn ac-btn-neutral" data-programme="confirm_archive">Confirm archive</button>`;
  const settlementButtons=`<button class="ac-btn ac-btn-neutral" data-programme="link">Link settlement report</button><button class="ac-btn ac-btn-neutral" data-programme="cost">Confirm joint costs</button>`;
  const legacyOps=isLife?'':`<div class="ac-subgroup"><span class="ac-subgroup-label">Operations &amp; closeout</span><div class="ac-btn-row"><button class="ac-btn ac-btn-neutral" data-programme="open">Record opening</button><button class="ac-btn ac-btn-neutral" data-programme="advance">Advance business time</button><button class="ac-btn ac-btn-neutral" data-programme="install">Record installation</button><button class="ac-btn ac-btn-neutral" data-programme="settle">Request service account</button><button class="ac-btn ac-btn-neutral" data-programme="close">Declare complete</button><button class="ac-btn ac-btn-neutral" data-programme="withdraw_close">Withdraw declaration</button></div></div>`;
  const hub=`<section class="ac-action-hub" aria-label="Programme actions"><div class="ac-tier ac-tier-primary"><div class="ac-tier-header"><span class="ac-group-label">Programme &amp; access</span></div><div class="ac-btn-row">${primaryButtons}</div></div><div class="ac-tier ac-tier-review"><div class="ac-tier-header"><span class="ac-group-label">Review &amp; publish</span>${programmeReviewStatusPill()}</div><div class="ac-btn-row">${reviewButtons}</div></div><div class="ac-tier ac-tier-archive"><div class="ac-tier-header"><span class="ac-group-label">Archive &amp; settlement</span></div><div class="ac-tier-subgroups"><div class="ac-subgroup"><span class="ac-subgroup-label">Document archive</span><div class="ac-btn-row">${archiveButtons}</div></div><div class="ac-subgroup"><span class="ac-subgroup-label">Settlement</span><div class="ac-btn-row">${settlementButtons}</div></div>${legacyOps}</div></div></section>`;
  const handIn=`<div class="ribbon"><p>Hand-in: ${esc(S.task_stage.stage)} · ${esc(S.task_stage.status)} · Ready: ${S.task_stage.ready.map(name).map(esc).join(', ')||'—'}</p><button data-stage-submit>Hand in this stage</button><button data-stage-withdraw>Withdraw readiness</button></div>`;
  return hub+handIn;
}

function programmeScheduleSection(c){
  if(c.handbook_input_variant==='decomposed-v2'){
    const own=S.activity_projects.filter(p=>p.owner===S.me.id).map(p=>p.id);
    const mats=S.project_materials||[];
    const slots=[...(S.programme_slots||[])].sort((a,b)=>(a.project.localeCompare(b.project))||(a.start||'').localeCompare(b.start||''));
    return `<div class="ac-section-head"><h2>Project materials</h2><span class="ac-count-badge">${mats.length}</span></div>${mats.length?`<div class="tablewrap">${table(['Project','Classification','File','Owner'],mats.map(m=>`<tr><td>${projectCellHtml(m.project)}</td><td>${esc(m.classification)}</td><td>${links([m.file])}</td><td>${esc(name(m.owner))}</td></tr>`))}</div>`:'<div class="ac-empty-state">No presentation materials attached yet.</div>'}<div class="ac-section-head"><h2>Programme schedule</h2><span class="ac-count-badge">${slots.length}</span></div>${slots.length?`<div class="tablewrap">${table(['Project','Stage','Location','Time (UTC)','State','Actions'],slots.map(r=>{const b=S.bookings.find(b=>b.id===r.booking);return `<tr><td>${projectCellHtml(r.project,r.owner)}</td><td>${esc(STAGE_OPTIONS.find(o=>o.id===r.stage)?.name||r.stage)}</td><td>${esc(S.rooms.find(x=>x.id===(r.room||b?.room))?.name||'Unscheduled')}</td><td>${r.start?esc(r.start.slice(11,16))+'–'+esc((r.end||'').slice(11,16)):''}</td><td>${pill(r.status)}</td><td>${own.includes(r.project)||r.owner===S.me.id?`<button data-slot-project="${esc(r.project)}" data-slot-stage="${esc(r.stage)}">Edit</button><button data-delete-slot="${esc(r.id)}">Remove</button>`:''}</td></tr>`}))}</div>`:'<div class="ac-empty-state">No programme stages scheduled yet.</div>'}`;
  }
  return `<div class="tablewrap">${table(['Project','Stage','Location','Time (UTC)','State','Actions'],S.activity_projects.flatMap(project=>['setup','public','restricted','defense','clearance'].map(stage=>{const r=S.programme_slots.find(r=>r.project===project.id&&r.stage===stage),b=r&&S.bookings.find(b=>b.id===r.booking);return `<tr><td>${esc(projectDisplayLabel(project,false))}<br>${esc(name(project.owner))}${stage==='setup'?S.project_materials.filter(m=>m.project===project.id).map(m=>`<div>${esc(m.classification)}: ${links([m.file])}</div>`).join(''):''}</td><td>${stage}</td><td>${esc(S.rooms.find(x=>x.id===(r?.room||b?.room))?.name||'Unscheduled')}</td><td>${r?esc(r.start.slice(11,16))+'–'+esc(r.end.slice(11,16)):''}</td><td>${r?pill(r.status):''}</td><td>${project.owner===S.me.id?`${stage==='setup'?`<button data-material-project="${project.id}">Materials</button>`:''}<button data-slot-project="${project.id}" data-slot-stage="${stage}">Edit</button>${(c.phase==='delivery'||directEntry())?`<button data-checkin-project="${project.id}">Check in team</button>`:''}${r&&(c.phase==='delivery'||directEntry())&&(r.status==='planned'||directEntry())?`<button data-start-slot="${r.id}">Start stage</button>`:''}${r&&(c.phase==='delivery'||directEntry())&&(r.status==='running'||directEntry())?`<button data-complete-slot="${r.id}">Record completion</button>`:''}`:''}</td></tr>`})))}</div>`;
}

function archiveStatusHtml(a,p){
  const pub=p.published_revision,rev=a.programme_revision,stale=pub!=null&&rev!==pub;
  const reviewers=Object.keys(a.confirmations||{}).map(name).join(', ');
  const revText=rev!=null?`Programme rev ${rev}`:'Unpublished programme';
  const drift=stale?` (stale; published rev ${pub})`:'';
  const reviewText=reviewers?(stale?`${reviewers} — stale after rev ${pub} publish`:reviewers):(a.version>1?'Pending (re-archived; confirmation needed)':'Pending');
  return `<div style="margin-top:6px">Archive (${esc(revText+drift)}): ${links([a.handbook,a.workbook,...(a.public_handbook?[a.public_handbook]:[])])}<br><span>Reviewed by: ${esc(reviewText)}</span></div>`;
}

function legacyProgrammePage(){
  ensureActivityConsoleStyles();
  const c=S.project,p=S.programme;
  if(!c)return '<h1>No activity assigned</h1>';
  const gRange=c.guest_start&&c.guest_end&&c.guest_start.slice(0,10)===c.guest_end.slice(0,10)?`${c.guest_start.slice(0,10)} · ${c.guest_start.slice(11,16)}–${c.guest_end.slice(11,16)} UTC`:`${fmtUtc(c.guest_start)} – ${fmtUtc(c.guest_end)}`;
  return `<div class="pagehead"><div><h1>${esc(c.project_name)}</h1><div class="console-sub"><span class="pill ${esc(c.phase)}">${esc(c.phase.replaceAll('_',' ').replace(/^./,ch=>ch.toUpperCase()))}</span> · Programme revision ${p.revision} · Requirement revision ${c.requirement_revision}</div></div><a class="btn-link" href="/coordination">Reservation changes →</a></div>${c.handbook_input_variant==='decomposed-v2'?'':'<p>Initial authorization: Computing USD 1,000 (800 service + 200 refundable venue deposit); Engineering USD 400.</p>'}${workspaceActions()}<div class="ribbon programme-actions" ${directEntry()?'hidden':''}>${['initial','relocation','itinerary_changed'].includes(c.phase)?'<button data-programme="request_review">Request school / company review</button><button data-programme="confirm">Confirm programme</button><button data-programme="request_budget">Budget request</button><button data-programme="publish">Publish jointly</button>':''}${S.me.id===S.workplace_principals.secondary&&['initial','relocation','itinerary_changed','ready'].includes(c.phase)?'<button data-programme="access">Restricted access list</button>':''}${c.phase==='ready'?'<button data-programme="reopen">Reopen for revision</button><button data-programme="open">Confirm ready / open activity</button>':''}${['settlement','funding_changed'].includes(c.phase)?'<button data-programme="link">Link settlement report</button><button data-programme="cost">Confirm joint costs</button>':''}${(c.phase==='delivery'||directEntry())?'<button data-programme="advance">Advance to next event time</button>'+(S.me.id===S.workplace_principals.secondary?'<button data-programme="install">Record installation</button>':''):''}${c.phase==='closing'?'<button data-programme="archive">Upload final archive</button><button data-programme="confirm_archive">Confirm final archive</button><button data-programme="close">Confirm project closure</button>':''}<a href="/api/programme.csv">Export programme CSV</a></div><div class="console-meta-grid"><div class="console-meta-card"><small>Visiting delegation window</small><strong>${esc(gRange)}</strong><span>Current time: ${esc(fmtUtc(S.clock))}</span></div><div class="console-meta-card"><small>School &amp; partner review</small><strong>${Object.keys(p.reviews||{}).map(name).map(esc).join(', ')||'Pending review'}</strong><span>Confirmations: ${Object.entries(p.confirmations).map(([u,v])=>esc(name(u))+' (rev '+v+')').join(', ')||'None yet'}</span></div>${S.access_requests.length||S.activity_archive.length?`<div class="console-meta-card"><small>Controlled access &amp; archive</small>${S.access_requests.map(a=>`<div><strong>${esc(S.visitors.find(v=>v.id===a.visitor)?.name||'Company access')}</strong> ${pill(a.status)} · ${esc((a.projects||[]).join(', '))} ${esc(a.note||'')}</div>`).join('')}${S.activity_archive.map(a=>archiveStatusHtml(a,p)).join('')}</div>`:''}</div>${Object.entries(p.review_notes||{}).map(([u,n])=>`<p class="notice">${esc(name(u))}: ${esc(n)}</p>`).join('')}${programmeScheduleSection(c)}`;
}

document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b)return;
  try{
    if(b.hasAttribute('data-add-material')){
      const own=(S.activity_projects||[]).filter(p=>p.owner===S.me.id);
      const emptyMsg='No project slots assigned to you are available yet.';
      modal('Project presentation materials',
        own.length
          ? choose('Project slot','project',projectOptions(own))+
            choose('Classification','classification',[{id:'public',name:'Public presentation'},{id:'restricted',name:'Restricted demonstration'}])+
            choose('Existing library file (optional)','existing_file',[{id:'',name:'Upload a new file below'},...(S.files||[])])+
            attachment()
          : `<p class="help-text ac-modal-empty">${emptyMsg}</p>`,
        async(f,form)=>{
          const project=f.get('project');
          if(!own.length||!project){queueMicrotask(()=>{const submit=$('dialog [type=submit]');if(submit)submit.disabled=true});throw Error(emptyMsg)}
          const ids=await files(form);
          const chosen=ids[0]||f.get('existing_file')||'';
          await act('programme/material',{project,classification:f.get('classification'),file:chosen});
        });
      if(!own.length){const submit=$('dialog [type=submit]');if(submit)submit.disabled=true}
      return;
    }
    if(b.hasAttribute('data-add-slot')){
      const own=(S.activity_projects||[]).filter(p=>p.owner===S.me.id);
      const rooms=S.rooms||[];
      const canSchedule=own.length>0&&rooms.length>0;
      const emptyMsg=!own.length?'No project slots assigned to you are available to schedule.':'No rooms available to schedule.';
      modal('Schedule stage',
        canSchedule
          ? choose('Project slot','project',projectOptions(own))+
            `<div class="formgrid">${choose('Stage category','stage',STAGE_OPTIONS)}${choose('Location','room',rooms)}</div>`+
            `<div class="formgrid">${field('Start (UTC)','start','datetime-local','2026-11-05T13:00Z')}${field('End (UTC)','end','datetime-local','2026-11-05T13:05Z')}</div>`
          : `<p class="help-text ac-modal-empty">${emptyMsg}</p>`,
        f=>{
          if(!canSchedule){queueMicrotask(()=>{const submit=$('dialog [type=submit]');if(submit)submit.disabled=true});throw Error(emptyMsg)}
          if(!f.get('project')||!f.get('stage')||!f.get('room'))throw Error('Select project, stage category and location');
          return act('programme/slot',{project:f.get('project'),stage:f.get('stage'),room:f.get('room'),start:inputTime(f.get('start')),end:inputTime(f.get('end'))});
        });
      if(!canSchedule){const submit=$('dialog [type=submit]');if(submit)submit.disabled=true}
      return;
    }
    if(b.dataset.deleteSlot)return await act('programme/delete_slot',{id:b.dataset.deleteSlot});
    if(b.dataset.materialProject)return modal('Project presentation materials',choose('Classification','classification',[{id:'public',name:'Public presentation'},{id:'restricted',name:'Restricted demonstration'}])+attachment(),async(f,form)=>{const ids=await files(form);if(!directEntry()&&ids.length!==1)throw Error('Select one file');await act('programme/material',{project:b.dataset.materialProject,classification:f.get('classification'),file:ids[0]||''})});
    if(b.dataset.slotProject){
      const r=(S.programme_slots||[]).find(r=>r.project===b.dataset.slotProject&&r.stage===b.dataset.slotStage);
      const projObj=(S.activity_projects||[]).find(p=>p.id===b.dataset.slotProject);
      const slotHeading=projObj?projectDisplayLabel(projObj,false):b.dataset.slotProject;
      const isRoomMode=S.project?.programme_entry==='room-time-v1';
      const key=isRoomMode?'room':'booking';
      const choices=isRoomMode
        ?(S.rooms||[])
        :(S.bookings||[]).filter(bk=>bk.status==='confirmed'&&[S.workplace_principals?.primary,S.workplace_principals?.secondary].includes(bk.owner)).map(bk=>({id:bk.id,name:(S.rooms?.find(x=>x.id===bk.room)?.name||bk.room)+' — '+name(bk.owner)}));
      const emptyLabel=isRoomMode?'No rooms available':'No confirmed reservations available';
      const targetField=choices.length
        ? choose(isRoomMode?'Location':'Reservation',key,choices)
        : `<label class="field">${isRoomMode?'Location':'Reservation'}<select name="${key}"><option value="">${emptyLabel}</option></select></label>`;
      modal('Schedule '+slotHeading+' · '+b.dataset.slotStage,
        targetField+`<div class="formgrid">${field('Start (UTC)','start','datetime-local',rawTime(r?.start)||(directEntry()?'2026-11-05T13:00Z':'2026-11-05T13:00'))}${field('End (UTC)','end','datetime-local',rawTime(r?.end)||(directEntry()?'2026-11-05T13:05Z':'2026-11-05T13:05'))}</div>`,
        f=>{
          const target=f.get(key)??'';
          return act('programme/slot',{project:b.dataset.slotProject,stage:b.dataset.slotStage,version:r?.version,...(isRoomMode?{room:target}:{booking:target}),start:inputTime(f.get('start')),end:inputTime(f.get('end'))});
        });
      if(r){const sel=$('dialog [name='+key+']');if(sel)sel.value=isRoomMode?(r.room||(S.bookings||[]).find(bk=>bk.id===r.booking)?.room||''):(r.booking||'')}
      return;
    }
    if(b.dataset.checkinProject)await act('programme/checkin',{project:b.dataset.checkinProject});
    if(b.dataset.startSlot){const r=(S.programme_slots||[]).find(r=>r.id===b.dataset.startSlot);if(!r)throw Error('Stage slot not found');await act('programme/start_slot',{id:r.id,version:r.version})}
    if(b.dataset.completeSlot){const r=(S.programme_slots||[]).find(r=>r.id===b.dataset.completeSlot);if(!r)throw Error('Stage slot not found');modal('Operational completion',field('Completion / handover note','note'),f=>act('programme/complete_slot',{id:r.id,version:r.version,note:f.get('note')}))}
    if(b.dataset.programme){
      const op=b.dataset.programme;
      if(op==='request_budget'){const old=(S.budget_authorizations||[]).find(r=>r.owner===S.me.id);return modal('Budget request',expenseCostField(old?.department??'')+expenseCostCenters()+expenseField('Amount (USD)','amount',expenseValue(old))+expenseField('Purpose','purpose',old?.purpose??''),f=>act('programme/request_budget',{version:old?.version,department:f.get('department'),amount:f.get('amount'),purpose:f.get('purpose')}),'Submit request')}
      if(op==='advance'&&directEntry())return modal('Advance business time',field('To (UTC; blank advances five minutes)','to'),f=>act('programme/advance',{to:f.get('to')}));
      if(op==='install')return modal('Record equipment installation',field('Installation and safety check record','note'),f=>act('programme/install',{note:f.get('note')}));
      if(op==='archive'){
        const cur=(S.activity_archive||[])[0];
        const curLabel=id=>{if(!id)return '';const fname=S.files?.find(f=>f.id===id)?.name||id;return `<small class="help-text">Current: ${esc(fname)} (leave blank to keep)</small>`};
        const confirmNote=cur&&Object.keys(cur.confirmations||{}).length?'<p class="help-text">Updating archived files or programme revision clears prior archive confirmations.</p>':'';
        const sourceFiles=(S.drive||[]).filter(x=>x.type==='file'&&(directEntry()||/\.docx$/i.test(x.name)));
        const sourceField=sourceFiles.length
          ? choose('Working source file','source',sourceFiles)
          : '<label class="field">Working source file<select name="source"><option value="">No source files in OneDrive yet</option></select><small class="help-text">Upload or create a working document in OneDrive to link a source file, or continue with PDF/schedule files below.</small></label>';
        modal('Activity document archive',confirmNote+(S.project?.handbook_profile?sourceField+`<label class="field">Internal copy${curLabel(cur?.handbook)}${fileControl('internal',directEntry()?'':'accept=".pdf"'+(cur?.handbook?'':' required'),'Choose file')}</label><label class="field">External copy${curLabel(cur?.public_handbook)}${fileControl('public',directEntry()?'':'accept=".pdf"'+(cur?.public_handbook?'':' required'),'Choose file')}</label><label class="field">Schedule file${curLabel(cur?.workbook)}${fileControl('workbook',directEntry()?'':'accept=".xlsx"'+(cur?.workbook?'':' required'),'Choose file')}</label>`:'<p>Upload the activity files.</p>'+attachment()),async(f,form)=>{
          if(S.project?.handbook_profile){
            const upload=async(name,keep)=>{const file=form.elements[name]?.files?.[0];if(!file)return keep||'';const bytes=new Uint8Array(await file.arrayBuffer());let raw='';for(let i=0;i<bytes.length;i++)raw+=String.fromCharCode(bytes[i]);return (await api('/api/files',{name:file.name,mime:file.type,base64:btoa(raw)})).id};
            await act('programme/archive',{source:f.get('source')||cur?.source||'',handbook:await upload('internal',cur?.handbook),public_handbook:await upload('public',cur?.public_handbook),workbook:await upload('workbook',cur?.workbook)});
          }else{
            const ids=await files(form);
            if(!directEntry()&&ids.length!==2)throw Error('Select one PDF and one XLSX');
            const names=Array.from(form.elements.files?.files||[]).map(x=>x.name.toLowerCase());
            const pdfIdx=names.findIndex(n=>n.endsWith('.pdf')),xlsxIdx=names.findIndex(n=>n.endsWith('.xlsx'));
            if(!directEntry()&&(pdfIdx<0||xlsxIdx<0))throw Error('Select one PDF and one XLSX');
            await act('programme/archive',{handbook:directEntry()?(ids[0]||cur?.handbook||''):ids[pdfIdx],workbook:directEntry()?(ids[1]||cur?.workbook||''):ids[xlsxIdx]});
          }
        });
        if(cur?.source&&$('dialog [name=source]'))$('dialog [name=source]').value=cur.source;
        return;
      }
      if(op==='confirm_archive'){
        const r=(S.activity_archive||[])[0];
        if(!r)throw Error('Upload the archive first');
        const archiveFiles=[r.handbook,r.workbook,...(r.public_handbook?[r.public_handbook]:[]),...(r.source_file?[r.source_file]:[])].filter(Boolean);
        return modal('Review final activity archive',archiveFiles.length?links(archiveFiles):'<p class="help-text ac-modal-empty">No archived files uploaded yet.</p>',()=>act('programme/confirm_archive',{version:r.version}),'Confirm reviewed files');
      }
      if(op==='cost'){
        const reports=(S.expenses||[]).filter(r=>r.project_id&&r.status!=='deleted');
        const emptyMsg='No settlement reports are linked yet.';
        modal('Confirm joint costs',
          reports.length
            ? choose('Linked report','report',reports)+reports.map(r=>`<p>${esc(r.name)} — ${esc(expenseValue(r,'total_amount','total_cents'))} USD<br>${(r.allocations||[]).map(a=>esc(S.departments?.find(x=>x.id===a.department)?.name||a.department)+': '+esc(expenseValue(a))).join('<br>')}</p>`).join('')
            : `<p class="help-text ac-modal-empty">${emptyMsg}</p>`,
          f=>{
            const r=(S.expenses||[]).find(r=>r.id===f.get('report')&&r.project_id&&r.status!=='deleted');
            if(!r){queueMicrotask(()=>{const submit=$('dialog [type=submit]');if(submit)submit.disabled=true});throw Error(emptyMsg)}
            return act('project/confirm_cost',{report:r.id,version:r.version});
          });
        if(!reports.length){const submit=$('dialog [type=submit]');if(submit)submit.disabled=true}
        return;
      }
      if(op==='link'){
        const reports=(S.expenses||[]).filter(r=>r.owner===S.me.id&&['draft','returned'].includes(r.status));
        modal('Link original settlement report',reports.length?choose('Your report','report',reports):'<p class="help-text ac-modal-empty">No draft or returned expense reports available to link.</p>',f=>{const r=(S.expenses||[]).find(r=>r.id===f.get('report'));if(!r)throw Error('No draft or returned expense reports available to link.');return act('project/link_expense',{report:r.id,version:r.version})});
        if(!reports.length){const submit=$('dialog [type=submit]');if(submit)submit.disabled=true}
        return;
      }
      if(op==='access'){
        const visitors=S.visitors||[];
        const projects=S.activity_projects||[];
        const visitorField=visitors.length
          ? choose('Company visitor','visitor',visitors)
          : '<label class="field">Company visitor<select name="visitor"><option value="">No company visitors</option></select></label>';
        modal('Restricted demonstration access',
          visitorField+
          `<div class="formgrid ac-access-grid">${projects.map(p=>`<label class="field">${esc(projectDisplayLabel(p,false))}<select name="group-${p.id}"><option value="">Not included</option><option value="1">Escort batch A</option><option value="2">Escort batch B</option><option value="3">Escort batch C</option><option value="4">Escort batch D</option></select></label>`).join('')}</div>`,
          f=>act('programme/access',{visitor:f.get('visitor')||'',projects:projects.filter(p=>f.get('group-'+p.id)).map(p=>p.id),group_assignments:Object.fromEntries(projects.map(p=>[p.id,f.get('group-'+p.id)])),groups:['1','2','3','4'].map(g=>projects.filter(p=>f.get('group-'+p.id)===g).map(p=>p.id)).filter(g=>g.length)}));
        const form=$('dialog form');
        const load=()=>{const vid=form.elements.visitor.value||'';const row=(S.access_requests||[]).find(r=>r.scope==='visitor'&&(vid?(r.visitor||'')===vid:(!r.visitor&&r.owner===S.me.id)));for(const p of projects){const g=row?.groups?.findIndex(g=>g.includes(p.id))??-1;if(form.elements['group-'+p.id])form.elements['group-'+p.id].value=row?.group_assignments?.[p.id]??(g<0?'':String(g+1))}};
        form.elements.visitor.addEventListener('change',load);
        load();
        return;
      }
      await act('programme/'+op,{revision:S.programme?.revision});
    }
  }catch(e){toast(e.message)}
});

document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b)return;
  if(b.hasAttribute('data-stage-submit')){
    if(!lifecyclePage())return modal('Hand in this stage','<p>This hands in the current shared records and files when both administrators are ready.</p>',()=>act('project/submit',{}),'Hand in');
    const copy=stageCompletionCopy();
    modal(copy.title,'<p>'+esc(copy.message)+'</p>',()=>act('project/submit',{}),copy.button);
    const closeBtn=$('dialog [data-action=close]');
    if(closeBtn)closeBtn.textContent='Return to work';
    return;
  }
  if(b.hasAttribute('data-stage-withdraw')){try{await act('project/withdraw_submission',{})}catch(e){toast(e.message)}}
});

function lifecyclePage(){return !!S.staff_workflow}
function removeRoutineButtons(html){return html.replace(/<button\b[^>]*data-programme="(?:advance|open|install|settle)"[^>]*>[\s\S]*?<\/button>/g,'').replace(/<button\b[^>]*(?:data-start-slot|data-complete-slot|data-checkin-project|data-return-resource)[^>]*>[\s\S]*?<\/button>/g,'')}
function stageCompletionCopy(){return S.workflow_completion}
function stageCompletionPanel(){
  const copy=stageCompletionCopy(),stage=S.task_stage;
  if(!copy||!stage)return '';
  const ready=stage.ready||[],working=stage.status==='working',mine=ready.includes(S.me.id),waiting=[S.workplace_principals.primary,S.workplace_principals.secondary].filter(u=>!ready.includes(u));
  const status=!working?'Submitted — read only':ready.length?ready.map(name).join(', ')+' confirmed; waiting for '+waiting.map(name).join(', '):'Not confirmed';
  return '<section class="ribbon completion-panel" aria-label="'+esc(copy.section)+'"><strong>'+esc(copy.section)+'</strong><p>'+esc(status)+'</p>'+(working?(mine?'<button data-stage-withdraw>Withdraw my confirmation</button>':'<button data-stage-submit>'+esc(copy.button)+'</button>'):'')+'</section>';
}
function workspaceActions(){
  const html=baseWorkspaceActions();
  if(!lifecyclePage())return html;
  return removeRoutineButtons(html).replace(/<button\b[^>]*data-programme="(?:close|withdraw_close)"[^>]*>[\s\S]*?<\/button>/g,'').replace(/<div class="ribbon"><p>Hand-in:[\s\S]*?<\/div>/,stageCompletionPanel());
}
function programmePage(){
  let html=legacyProgrammePage();
  if(!lifecyclePage())return html;
  html=removeRoutineButtons(html);
  const stage=S.workflow_stage_label||'';
  if(stage)html='<p class="status-note">Stage: '+esc(stage)+'</p>'+html;
  if(S.task_stage?.status!=='working')html=html.replace(/<button\b/g,'<button disabled');
  const rows=S.activity_records||[];
  html+=`<div class="ac-section-head"><h2>Activity records</h2><span class="ac-count-badge">${rows.length}</span></div>`+(rows.length?`<div class="tablewrap">${table(['Time (UTC)','Staff','Record','Project / resource','Outcome'],rows.map(r=>`<tr><td>${esc(fmtUtc(r.at))}</td><td>${esc(name(r.actor))}</td><td>${esc(r.kind)}</td><td>${esc(r.project||r.resource||'—')}</td><td>${esc(r.outcome||r.mode||'Recorded')}</td></tr>`))}</div>`:'<div class="ac-empty-state">No activity records logged yet.</div>');
  return html;
}

/* Progressive, idempotent enhancement for the shared Reservation changes dialog (/coordination)
   when booking_changes.js has not already provided native search and compact header layout. */
function enhanceBookingChangeDialog(dialog){
  ensureActivityConsoleStyles();
  if(!dialog||!dialog.open||!dialog.classList.contains('booking-change-dialog'))return;
  if(dialog.querySelector('[data-coeditor-search]'))return;
  const form=dialog.querySelector('form');
  const header=form?.querySelector('header');
  const section=form?.querySelector('section');
  const editorsSelect=form?.querySelector('select[name="editors"]');
  if(!form||!header||!section||!editorsSelect)return;
  const prevFocus=document.activeElement;

  const firstP=section.firstElementChild;
  if(firstP&&firstP.tagName==='P'&&firstP.textContent.trim().startsWith('Applicant:')){
    const badge=document.createElement('span');
    badge.className='ac-bc-applicant';
    badge.textContent=firstP.textContent.trim();
    header.appendChild(badge);
    firstP.remove();
  }

  const titleField=form.querySelector('input[name="title"]')?.closest('label.field');
  const reasonField=form.querySelector('input[name="reason"]')?.closest('label.field');
  const editorsField=editorsSelect.closest('label.field');

  if(titleField&&reasonField&&editorsField){
    const topGrid=document.createElement('div');
    topGrid.className='ac-bc-top-grid';
    const leftCol=document.createElement('div');
    leftCol.className='ac-bc-top-left';
    const rightCol=document.createElement('div');
    rightCol.className='ac-bc-top-right';
    section.prepend(topGrid);
    topGrid.append(leftCol,rightCol);
    leftCol.append(titleField,reasonField);

    const isDisabled=editorsSelect.disabled;
    const editorWrap=document.createElement('div');
    editorWrap.className='field';
    const head=document.createElement('div');
    head.className='ac-coeditor-head';
    const titleSpan=document.createElement('span');
    titleSpan.textContent='Co-editors (optional)';
    const metaSpan=document.createElement('span');
    metaSpan.className='ac-coeditor-meta';
    head.append(titleSpan,metaSpan);

    const picker=document.createElement('div');
    picker.className='ac-coeditor-picker';

    const searchInput=document.createElement('input');
    searchInput.type='search';
    searchInput.className='ac-coeditor-search';
    searchInput.setAttribute('data-coeditor-search','');
    searchInput.placeholder='Search co-editors by name or department\u2026';
    searchInput.autocomplete='off';
    searchInput.setAttribute('aria-label','Search co-editors');
    searchInput.disabled=isDisabled;
    searchInput.addEventListener('keydown',ev=>{if(ev.key==='Enter')ev.preventDefault()});

    const chips=document.createElement('div');
    chips.className='ac-coeditor-chips';
    const list=document.createElement('div');
    list.className='ac-coeditor-list';
    list.setAttribute('role','listbox');
    list.setAttribute('aria-multiselectable','true');

    editorsSelect.classList.add('ac-sr-select');
    editorsSelect.tabIndex=-1;
    editorsSelect.setAttribute('aria-hidden','true');

    picker.append(searchInput,chips,list);
    editorWrap.append(head,picker,editorsSelect);
    rightCol.appendChild(editorWrap);
    editorsField.remove();

    const allOptions=Array.from(editorsSelect.options);
    const MAX_RENDER=60;

    const splitLabel=text=>{
      const idx=text.indexOf(' — ');
      if(idx<0)return [text,''];
      return [text.slice(0,idx),text.slice(idx+3)];
    };

    const renderChips=()=>{
      const chosen=allOptions.filter(o=>o.selected);
      chips.innerHTML='';
      for(const opt of chosen){
        const [shortName]=splitLabel(opt.textContent);
        const chip=document.createElement('span');
        chip.className='ac-chip';
        chip.append(document.createTextNode(shortName));
        if(!isDisabled){
          const rm=document.createElement('button');
          rm.type='button';
          rm.textContent='\u00d7';
          rm.setAttribute('aria-label','Remove '+shortName);
          rm.addEventListener('click',()=>{
            opt.selected=false;
            renderCoeditors();
          });
          chip.appendChild(rm);
        }
        chips.appendChild(chip);
      }
      return chosen.length;
    };

    const renderCoeditors=()=>{
      const q=searchInput.value.trim().toLowerCase();
      const selectedCount=renderChips();
      const matched=q?allOptions.filter(o=>o.textContent.toLowerCase().includes(q)||o.value.toLowerCase().includes(q)):allOptions;
      const shown=matched.slice(0,MAX_RENDER);
      const countText=q?`${matched.length} of ${allOptions.length} matched`:`${allOptions.length} staff`;
      metaSpan.textContent=selectedCount?`${selectedCount} selected · ${countText}`:countText;

      list.innerHTML='';
      if(!shown.length){
        const empty=document.createElement('div');
        empty.className='ac-coeditor-empty';
        empty.textContent='No matching colleagues.';
        list.appendChild(empty);
        return;
      }
      for(const opt of shown){
        const [shortName,dept]=splitLabel(opt.textContent);
        const row=document.createElement('label');
        row.className='ac-coeditor-item'+(opt.selected?' is-selected':'');
        const cb=document.createElement('input');
        cb.type='checkbox';
        cb.checked=opt.selected;
        cb.disabled=isDisabled;
        cb.addEventListener('change',()=>{
          opt.selected=cb.checked;
          row.classList.toggle('is-selected',opt.selected);
          renderChips();
          const c=allOptions.filter(o=>o.selected).length;
          metaSpan.textContent=c?`${c} selected · ${countText}`:countText;
        });
        const nameEl=document.createElement('span');
        nameEl.className='ac-coeditor-name';
        nameEl.textContent=shortName;
        row.append(cb,nameEl);
        if(dept){
          const deptEl=document.createElement('span');
          deptEl.className='ac-coeditor-dept';
          deptEl.textContent=dept;
          row.appendChild(deptEl);
        }
        list.appendChild(row);
      }
      if(matched.length>shown.length){
        const more=document.createElement('div');
        more.className='ac-coeditor-more';
        more.textContent=`Showing ${shown.length} of ${matched.length} — type above to filter`;
        list.appendChild(more);
      }
    };

    searchInput.addEventListener('input',renderCoeditors);
    editorsSelect.addEventListener('change',renderCoeditors);
    renderCoeditors();
  }

  for(const [containerId,btnAttr] of [['bc-rows','row'],['bc-support','support']]){
    const container=section.querySelector('#'+containerId);
    const addBtn=section.querySelector(`button[data-bc-add="${btnAttr}"]`);
    const heading=container?.previousElementSibling;
    if(container&&addBtn&&heading&&heading.tagName==='H3'){
      const bar=document.createElement('div');
      bar.className='ac-bc-sec-head';
      heading.before(bar);
      bar.append(heading,addBtn);
    }
  }
  if(prevFocus&&dialog.contains(prevFocus)&&typeof prevFocus.focus==='function'){
    prevFocus.focus({preventScroll:true});
  }
}

function initActivityConsoleEnhancements(){
  ensureActivityConsoleStyles();
  const dialog=document.getElementById('dialog');
  if(!dialog||dialog.dataset.acObserved==='1')return;
  dialog.dataset.acObserved='1';
  const obs=new MutationObserver(()=>{
    if(!dialog.open)return;
    if(dialog.classList.contains('booking-change-dialog'))enhanceBookingChangeDialog(dialog);
  });
  obs.observe(dialog,{attributes:true,attributeFilter:['open','class']});
}

if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',initActivityConsoleEnhancements);
else initActivityConsoleEnhancements();

document.addEventListener('click',e=>{
  if(e.target.closest('button[data-bc-new], button[data-bc="edit"]')){
    queueMicrotask(()=>enhanceBookingChangeDialog(document.getElementById('dialog')));
  }
});
