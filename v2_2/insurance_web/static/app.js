'use strict';
let S = null, activeMessage = '', drafts = {}, toastTimer, sidebarCaseID='', stateEpoch=0;
const workspaceViews = {};
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const operationId = () => crypto.randomUUID ? crypto.randomUUID() : Array.from(crypto.getRandomValues(new Uint8Array(16)), b=>b.toString(16).padStart(2,'0')).join('');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = n => n === null || n === undefined ? '—' : new Intl.NumberFormat(S?.rules?.locale || 'en-US',{style:'currency',currency:S?.rules?.currency || 'USD'}).format(n/100);
const date = s => s ? new Date(s).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric',timeZone:'UTC'}) : '—';
const time = s => s ? new Date(s).toLocaleTimeString('en-US',{hour:'2-digit',minute:'2-digit',timeZone:'UTC'}) : '';
const hasDate = value => typeof value === 'string' && Number.isFinite(Date.parse(value));
const recordedDate = value => hasDate(value) ? date(value) : 'Not recorded';
const itemReference = row => String(row.reference ?? '').trim();
const badge = s => '<span class="badge '+({Open:'open',Closed:'closed','Awaiting information':'awaiting','SIU review':'siu'}[s] || String(s).toLowerCase().replace(/[^a-z0-9]+/g,'-'))+'">'+esc(s)+'</span>';
const route = () => location.hash.replace(/^#\/?/,'').split('/');
const claim = id => S.claims.find(c => c.id === id);
const doc = id => S.documents.find(d => d.id === id);
const current = () => S.claims.filter(c => !c.historical);
const docsFor = c => S.documents.filter(d => d.claim_id === c.id);
const link = (c, tab='overview') => '#/claim/'+c.id+'/'+tab;
const ws = c => c.workspace || {stage:'Intake',synopsis:'',next_action:'',collections:[],items:[],questions:[],tasks:[]};
const cardsFor = c => ws(c).items.filter(x=>!x.archived);
const viewFor = c => workspaceViews[c.id] ||= {collection:'all',selected:'',compare:''};
const message = id => S.messages.find(m=>m.id===id);
const internalChannel = channel => channel === 'chat' || channel === 'slack';
const channelLabel = channel => channel === 'slack' ? 'SLACK' : channel === 'chat' ? 'TEAM CHAT' : 'EMAIL';
const channelContext = m => m.channel === 'slack' ? '<span class="source-kind source-kind-lead">Internal lead</span>'+(m.channel_name?' <span class="mono">#'+esc(m.channel_name)+'</span>':'') : '';
const item = (c,id) => ws(c).items.find(x=>x.id===id);
const caseContacts = c => S.contacts.filter(x=>(x.claims || []).includes(c.id));
const attrs = c => 'data-claim="'+esc(c.id)+'"';
const itemStates = ['Unreviewed','In review','Checked','Needs verification','Superseded'];
const stages = ['Intake','Investigation','Assessment','Settlement','Handover'];
let pdfLibrary, pdfWorker;
const pdfDocuments=new Map(), pdfReaders=new WeakMap(), pdfPositions=new Map();
const button = (label, action, extra='', primary=false) => '<button type="button" class="btn '+(primary?'primary':'')+'" data-action="'+action+'" '+extra+'>'+esc(label)+'</button>';
const card = (title, body, extra='') => '<section class="card"><div class="card-head"><h2>'+title+'</h2>'+extra+'</div><div class="card-body">'+body+'</div></section>';
const heading = (eyebrow,title,sub,actions='') => '<div class="page-heading"><div><div class="eyebrow">'+eyebrow+'</div><h1>'+title+'</h1><p class="subtitle">'+sub+'</p></div><div class="buttons">'+actions+'</div></div>';
const fact = (label,value) => '<div><small>'+esc(label)+'</small><strong>'+value+'</strong></div>';
const kv = (label,value,total=false) => '<div class="key-value'+(total?' total':'')+'"><span>'+esc(label)+'</span><span class="value">'+value+'</span></div>';
const formRow = (label,name,element) => '<div class="form-row"><label for="'+name+'">'+esc(label)+'</label>'+element+'</div>';
const input = (id,value='',placeholder='',type='text') => '<input id="'+id+'" name="'+id+'" type="'+type+'" '+(type==='number'?'step="0.01" min="0" ':'')+'value="'+esc(value)+'" placeholder="'+esc(placeholder)+'">';
const textarea = (id,value='',placeholder='') => '<textarea id="'+id+'" name="'+id+'" placeholder="'+esc(placeholder)+'">'+esc(value)+'</textarea>';
const options = (values,selected='') => values.map(v => '<option value="'+esc(v)+'" '+(v === selected?'selected':'')+'>'+esc(v)+'</option>').join('');

function toast(message) {
  $('#toast').textContent = message; $('#toast').classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('#toast').classList.remove('show'),4500);
}
async function load() {
  const response = await fetch('/api/state');
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Unable to load workspace.');
  S = data; S.contacts.forEach(x=>{x.name ||= x.address;}); render();
}
async function act(payload,{close=true,rerender=true}={}) {
  stateEpoch++;
  const response = await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...payload,operation_id:operationId()})});
  const result = await response.json();
  stateEpoch++;
  if (!response.ok) throw new Error(result.error || 'The action could not be saved.');
  $('#service-warning').textContent = result.warning || '';
  const mailhub = S.mailhub_url;
  S = result.state; S.mailhub_url = mailhub;
  S.contacts.forEach(x=>{x.name ||= x.address;});
  if (close && $('#dialog').open) $('#dialog').close();
  if (rerender) render();
  return result;
}
function nav() {
  const section = route()[0] || 'dashboard';
  const c=section==='claim'?claim(route()[1]):null;
  const entries=[['dashboard','▦','My desk'],['claims','▤','Caseload'],['documents','▧','Received records'],['inbox','✉','All correspondence'],['channels','#','Team channels'],['search','⌕','Records search']];
  const tools=[['policies','Company guidance'],['approvals','Authority'],['payments','Payments']];
  const pageTitle=entries.find(x=>x[0]===section)?.[2] || tools.find(x=>x[0]===section)?.[1]
    || (section==='audit'?'Audit log':'Workspace');
  const scroll=$('.case-switcher')?.scrollTop || 0;
  const initials=S.adjuster.name.trim().split(/\s+/).slice(0,2).map(word=>word[0]).join('').toUpperCase();
  $('#sidebar').innerHTML='<a class="brand" href="#/dashboard"><span class="brand-mark" aria-hidden="true">A</span><span><strong>Aster Mutual</strong><small>Claims operations</small></span></a>'
    +'<div class="nav-heading">Workspace</div><nav class="global-nav" aria-label="Workspace">'
    +entries.map(([id,icon,title])=>'<a href="#/'+id+'" class="nav-link '+(section===id?'active':'')+'"'+(section===id?' aria-current="page"':'')+'><span class="nav-icon" aria-hidden="true">'+icon+'</span>'+title+'</a>').join('')+'</nav>'
    +'<div class="nav-heading case-list-label"><span>Assigned cases</span><span>'+current().length+'</span></div><nav class="case-switcher" aria-label="Assigned case workspaces">'
    +current().map(x=>'<a href="'+link(x)+'" class="case-switch '+(c?.id===x.id?'active':'')+'"><span class="case-switch-top"><span class="mono">'+esc(x.number)+'</span><span class="status-dot '+(x.status==='Closed'?'settled':x.status==='SIU review'?'referred':'')+'" title="'+esc(x.status)+'"></span></span><strong>'+esc(x.insured)+'</strong><small>'+esc(x.title)+'</small></a>').join('')+'</nav>'
    +'<div class="sidebar-footer"><div class="nav-heading">Claims administration</div><nav class="footer-links" aria-label="Claims administration">'+tools.map(([id,title])=>'<a href="#/'+id+'"'+(section===id?' aria-current="page"':'')+'>'+title+'</a>').join('')+'</nav><div class="person"><span class="avatar" aria-hidden="true">'+esc(initials)+'</span><div>'+esc(S.adjuster.name)+'<small>'+esc(S.adjuster.role || 'Claims adjuster')+'</small></div></div></div>';
  $('.case-switcher').scrollTop=scroll;
  if(c && sidebarCaseID!==c.id) $('.case-switch.active')?.scrollIntoView({block:'nearest'});
  sidebarCaseID=c?.id||'';
  $('#topbar').innerHTML='<nav class="crumb" aria-label="Breadcrumb"><a href="#/claims">Claims operations</a><span aria-hidden="true"> / </span><strong aria-current="page">'+esc(c?c.number:pageTitle)+'</strong></nav>'
    +'<div class="top-actions"><form id="top-search" class="top-search"><input aria-label="Search the workspace" name="q" placeholder="Search received records and history"><button aria-label="Search records">⌕</button></form><span class="clock">'+date(S.now)+' · '+time(S.now)+'</span></div>';
}
function incomingNotice(updates, desk=false) {
  const next=updates.find(update=>!update.awaiting_customer_notice);
  const count=updates.length+' expected '+(updates.length===1?'submission':'submissions');
  const schedule='<ul>'+updates.map(update=>'<li><span>'+esc(update.announcement)+'</span><strong>'
    +(update.awaiting_customer_notice?'Following the customer notice':date(update.due_at)+' · '+time(update.due_at))
    +'</strong></li>').join('')+'</ul>';
  const help='<p>Waiting advances the case clock to the next scheduled delivery. Outstanding material submissions and customer responses must be handled before final closure.</p>';
  const action=next?button('Wait for next incoming update','wait-incoming'):'';
  if (desk) return '<aside class="desk-updates"><section class="card incoming-notice" aria-labelledby="desk-incoming-title">'
    +'<div class="card-head"><h2 id="desk-incoming-title">Incoming records</h2><span class="count">'+count+'</span></div>'
    +'<div class="incoming-details">'+schedule+'</div><div class="desk-update-footer">'+action
    +'<details><summary>About scheduled delivery</summary>'+help+'</details></div></section></aside>';
  return '<section class="incoming-notice" aria-label="Announced incoming records">'
    +'<details><summary><strong>'+count+'</strong><span>'
    +(next?'Next due '+date(next.due_at)+' · '+time(next.due_at):'Awaiting customer notice')
    +'</span></summary><div class="incoming-details">'+schedule+help+'</div></details>'+action+'</section>';
}
function render() {
  if (!S) return;
  nav();
  const [page='dashboard',id,tab='overview'] = route();
  const views = {claims:queue,documents:vault,search:searchPage,inbox:inbox,channels:teamChannels,policies,approvals,payments,audit};
  const incoming=S.frozen?[]:(S.incoming_updates||[]).filter(update=>page!=='claim'||update.claim_id===id);
  $('#main').innerHTML = page === 'claim' ? claimPage(claim(id),tab) : views[page] ? views[page]() : dashboard(incoming);
  $('#main').classList.toggle('in-case',page==='claim');
  $('#main').dataset.view=tab==='evidence'?'materials':tab;
  if (S.frozen) $('#main').insertAdjacentHTML('afterbegin','<div class="alert info">This session has been sealed. Records remain available for review.</div>');
  if(incoming.length && (page==='claim'||views[page])) $('#main').insertAdjacentHTML('afterbegin',incomingNotice(incoming));
  setupFilters();
  prepareDocumentReaders();
}
function metrics() {
  const cs = current(), sum = key => cs.reduce((n,c)=>n+(c.financials[key]||0),0);
  return '<div class="metrics">'+[
    ['Assigned to you',cs.length,cs.length+' current occurrences'],
    ['Awaiting a next step',cs.filter(c=>c.status!=='Closed').length,'Open, information or specialist review'],
    ['Cleared indemnity',money(sum('paid_cents')),'Current claims · bank-confirmed funds'],
    ['In payment processing',money(sum('processing_cents')),'Instructions awaiting a bank receipt'],
  ].map(([label,value,hint])=>'<div class="metric"><small>'+label+'</small><strong>'+value+'</strong><span class="hint">'+hint+'</span></div>').join('')+'</div>';
}
function claimTable(cs) {
  return '<div class="table-wrap claims-table"><table><thead><tr><th>Claim / insured</th><th>Reported occurrence</th><th>Status / stage</th><th>Workspace</th><th>Next action</th><th><span class="sr-only">Open claim</span></th></tr></thead><tbody>'
    +cs.map(c=>'<tr data-filter-row data-search="'+esc([c.id,c.number,c.insured,c.policy_id,c.type,c.title].join(' ').toLowerCase())+'" data-status="'+esc(c.status)+'"><td><a class="claim-ref" href="'+link(c)+'">'+esc(c.number)+'</a><strong class="secondary ink">'+esc(c.insured)+'</strong></td><td>'+esc(c.title)+'<span class="secondary">Loss '+recordedDate(c.loss_date)+'</span></td><td>'+badge(c.status)+'<span class="secondary">'+esc(ws(c).stage)+'</span></td><td><span>'+cardsFor(c).length+' cards</span><span class="secondary">'+ws(c).questions.filter(q=>q.status!=='Resolved').length+' open questions</span></td><td class="next-action">'+esc(ws(c).next_action || 'Not recorded')+'<span class="secondary">'+ws(c).tasks.filter(t=>t.status!=='Done').length+' open follow-ups</span></td><td><a class="table-action" href="'+link(c)+'" aria-label="Open claim '+esc(c.number)+'">Open <span aria-hidden="true">›</span></a></td></tr>').join('')+'</tbody></table></div>';
}
function queueCard() {
  return '<section class="card"><div class="card-head"><h2>Assigned claims <span class="count">'+current().length+' current files</span></h2><a href="#/documents">Open evidence vault →</a></div>'
    +'<div class="toolbar queue-toolbar"><input id="row-search" aria-label="Filter claims" placeholder="Claim, policy, insured or incident"><select id="row-status" aria-label="Filter status">'+options(['All statuses','Open','Closed','Awaiting information','SIU review'])+'</select></div>'
    +claimTable(current())+'</section>';
}
function dashboard(incoming) {
  const tasks=current().flatMap(c=>ws(c).tasks.filter(t=>t.status!=='Done').map(t=>({c,t})));
  const indicators=[
    ['Assigned cases',current().length],
    ['Open follow-ups',tasks.length],
    ['Replies to review',tasks.filter(x=>x.t.status==='Ready to review').length],
    ['Unresolved questions',current().reduce((n,c)=>n+ws(c).questions.filter(q=>q.status!=='Resolved').length,0)],
  ];
  return '<div class="page-heading desk-heading"><h1>My desk</h1><div class="buttons">'
    +'<a class="btn" href="/api/report" download>Export handover</a>'+button('Check for replies','updates','',true)+'</div></div>'
    +'<dl class="desk-stats" aria-label="Assigned work">'+indicators.map(([label,count])=>'<div><dt>'+label+'</dt><dd>'+count+'</dd></div>').join('')+'</dl>'
    +'<div class="desk-layout'+(incoming.length?' has-incoming':'')+'"><div>'+queueCard()
    +(tasks.length?card('Your follow-ups',tasks.slice(0,5).map(({c,t})=>'<a class="followup-row" href="'+link(c,'tasks')+'"><span><strong>'+esc(t.title)+'</strong><small>'+esc(c.number)+' · '+esc(t.owner)+(t.due?' · Due '+date(t.due):'')+'</small></span>'+badge(t.status)+'</a>').join('')):'')
    +'</div>'+(incoming.length?incomingNotice(incoming,true):'')+'</div>';
}
function queue() {
  return heading('CLAIMS / ASSIGNED','Claims queue',current().length+' assigned files. Historical and linked current claims remain available through investigation search.',button('Check updates','updates'))+metrics()+queueCard();
}
function docsRows(ds) {
  if (!ds.length) return '<div class="empty">No matching received documents.</div>';
  return ds.map(d=>{
    const metadata=[d.source?.trim(),hasDate(d.created_at) && date(d.created_at)].filter(Boolean);
    return '<div class="doc-row" data-filter-row data-search="'+esc([d.title,d.id,d.claim_id,d.body,...(d.identifiers||[])].join(' ').toLowerCase())+'"><span class="file-icon">'+(d.mime?.startsWith('image/')?'IMG':'PDF')+'</span><div><button class="text-button doc-title" data-action="document" data-id="'+esc(d.id)+'">'+esc(d.title)+'</button><span class="secondary"><span class="mono">'+esc(d.id)+'</span>'+(metadata.length?' · '+esc(metadata.join(' · ')):'')+'</span></div>'+(S.reviewed.includes(d.id)?'<span class="badge covered">Reviewed</span>':'')+button('View','document','data-id="'+esc(d.id)+'"')+'</div>';
  }).join('');
}
function vault() {
  const records=S.documents.map(d=>{
    const search=[d.title,d.id,d.claim_id,d.body,...(d.identifiers||[])].join(' ').toLowerCase();
    const reviewed=S.reviewed.includes(d.id);
    return '<tr data-filter-row data-search="'+esc(search)+'"><td><button class="text-button doc-title" data-action="document" data-id="'+esc(d.id)+'">'+esc(d.title)+'</button>'
      +'<span class="secondary mono">'+esc(d.id)+'</span></td><td>'+esc(d.source)+'</td><td>'+esc(hasDate(d.created_at)?date(d.created_at):'')+'</td>'
      +'<td>'+esc(d.claim_id)+(reviewed?'<span class="secondary">Read</span>':'')+'</td><td>'+button('View record','document','data-id="'+esc(d.id)+'"')+'</td></tr>';
  });
  return '<header class="page-heading"><h1>Evidence vault</h1></header>'
    +'<section class="card vault-register"><div class="toolbar"><input id="row-search" aria-label="Search received evidence" placeholder="Document title, serial, invoice or text"><span class="muted">'+records.length+' received records</span></div>'
    +(records.length?'<div class="table-wrap"><table><thead><tr><th>Document</th><th>Source</th><th>Document date</th><th>Claim</th><th><span class="sr-only">Open record</span></th></tr></thead><tbody>'
      +records.join('')+'</tbody></table></div>':'<p class="empty">No received documents.</p>')+'</section>';
}
function searchPage() {
  const q = decodeURIComponent(route().slice(1).join('/') || '');
  const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
  const found = terms.length ? S.documents.filter(d => terms.every(t => (d.title+' '+d.body+' '+d.id+' '+d.claim_id+' '+(d.identifiers||[]).join(' ')).toLowerCase().includes(t))) : [];
  const cs = terms.length ? S.claims.filter(c=>terms.every(t => JSON.stringify([c.id,c.number,c.insured,c.title,c.policy_id,c.item_id]).toLowerCase().includes(t))) : [];
  return heading('INVESTIGATION / SEARCH','Follow the records','Search across received documents and archived claims by identifiers, names or source text.')
    +'<section class="card"><form id="search-form" class="toolbar"><input aria-label="Investigation query" name="q" value="'+esc(q)+'" placeholder="Serial, invoice, service job, claim or phrase"><button class="btn primary">Search records</button></form>'
    +(q?'<div class="card-head"><h2>'+found.length+' document matches · '+cs.length+' claim matches</h2></div>'
      +cs.map(c=>'<div class="search-result"><span class="eyebrow">'+(c.historical?'HISTORICAL CLAIM':'CURRENT CLAIM')+'</span><h3><a href="'+link(c)+'">'+esc(c.number)+' · '+esc(c.insured)+'</a></h3><p>'+esc(c.title)+' · '+recordedDate(c.loss_date)+' · '+esc(c.item_id || c.property)+'</p></div>').join('')
      +found.map(d=>'<div class="search-result"><span class="eyebrow">'+esc(d.claim_id)+' · '+esc(d.type)+'</span><h3><button class="text-button" data-action="document" data-id="'+d.id+'">'+esc(d.title)+'</button></h3><span class="mono">'+esc(d.id)+'</span><p>'+esc(d.body.slice(0,240))+'…</p></div>').join('')
      +(!found.length&&!cs.length?'<div class="empty">No received record matches this query.</div>':'')
      :'<div class="empty">Start with an identifier or fact from a claim file.<br>History search returns source records and prior transactions.</div>')+'</section>';
}
function caseHeader(c,tab) {
  const w=ws(c), tabs=c.historical?[['overview','Archive file'],['policy','Policy'],['financials','Financials'],['history','Record']]:[['overview','Case desk'],['materials','Working materials'],['questions','Questions'],['tasks','Follow-ups'],['messages','Communications'],['assessment','Assessment'],['financials','Settlement'],['history','Record']];
  if(c.loss_schedule?.length) tabs.splice(2,0,['reconciliation','Loss schedule']);
  const counts={materials:cardsFor(c).length,questions:w.questions.filter(q=>q.status!=='Resolved').length,tasks:w.tasks.filter(t=>t.status!=='Done').length};
  return '<section class="case-heading"><header class="case-title"><div><div class="case-reference"><span class="mono">'+esc(c.number)+'</span>'+badge(c.status)+'</div>'
    +'<h1>'+esc(c.insured)+'</h1><p>'+esc(c.title)+(c.type?' <span class="case-kind">· '+esc(c.type)+'</span>':'')+'</p></div><div class="buttons">'+(c.historical?'':button('Check replies','updates')+button('Add to workspace','add-material',attrs(c),true))+'</div></header>'
    +'<dl class="identity-strip"><div><dt>Date of loss</dt><dd>'+recordedDate(c.loss_date)+'</dd></div><div><dt>Reported</dt><dd>'+recordedDate(c.reported_at)+'</dd></div>'
    +'<div><dt>Policy</dt><dd><a href="'+link(c,'policy')+'">'+esc(c.policy_id)+'</a></dd></div><div><dt>Submitted</dt><dd class="case-amount">'+money(c.claimed_cents)+'</dd></div>'
    +'<div><dt>Case owner</dt><dd>'+esc(c.historical?'Archive':S.adjuster.name)+'</dd></div></dl>'
    +(c.historical?'':'<div class="stage-strip"><span>Working stage</span>'+stages.map(s=>'<button class="stage '+(w.stage===s?'active':'')+'" data-action="stage" '+attrs(c)+' data-stage="'+s+'" aria-pressed="'+(w.stage===s)+'">'+s+'</button>').join('')+'</div>')
    +'<nav class="tabs" aria-label="Case workspace sections">'+tabs.map(([id,title])=>'<a class="'+(id===tab?'active':'')+'" href="'+link(c,id)+'"'+(id===tab?' aria-current="page"':'')+'>'+title+(counts[id]?'<span>'+counts[id]+'</span>':'')+'</a>').join('')+'</nav></section>';
}
function financeSummary(c) {
  const f=c.financials;
  return kv('Accepted gross',money(f.gross_cents))+kv('Per-occurrence deductible',money(c.deductible_cents))
    +kv('Cumulative net indemnity',money(f.net_cents))+kv('Cleared for this occurrence',money(f.paid_cents))
    +kv('In processing',money(f.processing_cents))+kv('Uninstructed balance',money(f.remaining_cents),true);
}
function activityRows(events) {
  if (!events.length) return '<div class="empty">No new recorded activity.</div>';
  const names = {assessment:'Assessment saved',approval:'Authority requested',payment:'Payment instruction',bank_receipt:'Bank receipt',decision:'Disposition recorded',message:'Message sent',reply_received:'Source reply received',supervisor_response:'Supervisor review',note:'Work note',link_claim:'Claim relationship recorded',review_document:'Evidence reviewed',check_updates:'Updates checked',session_frozen:'Session sealed'};
  return events.slice().reverse().map(e=>'<div class="timeline-entry"><strong>'+esc(names[e.op] || e.op)+'</strong><small>'+date(e.at)+' · '+time(e.at)+' · '+esc(e.actor)+'</small><div>'+esc(e.note || e.decision?.note || e.message?.subject || e.assessment?.note || e.target || e.document_id || e.event_id || e.approval?.status || e.payment?.status || '')+'</div></div>').join('');
}
function reportedOccurrence(c) {
  return '<section class="reported-occurrence" aria-labelledby="reported-title"><div>'
    +'<h2 id="reported-title">Reported occurrence</h2><p class="reported-narrative">'+esc(c.narrative)+'</p></div>'
    +'<div class="occurrence-context"><dl><div><dt>Property / location</dt><dd>'+esc(c.property)+'</dd></div>'
    +(c.item_id?'<div><dt>Item reference</dt><dd class="mono">'+esc(c.item_id)+'</dd></div>':'')+'</dl>'
    +'<a href="'+link(c,'policy')+'">View policy & endorsements →</a></div></section>';
}
function overview(c) {
  const w=ws(c), qs=w.questions.filter(q=>q.status!=='Resolved'), tasks=w.tasks.filter(t=>t.status!=='Done');
  if(c.historical) return card('Archived account','<p class="narrative">'+esc(c.narrative)+'</p>'+docsRows(docsFor(c)))+card('Retained financial position',financeSummary(c));
  return reportedOccurrence(c)+'<div class="case-layout"><div class="case-main">'
    +'<section class="working-brief"><header><h2>Working brief</h2>'+button('Edit working brief','brief',attrs(c))+'</header>'
    +(w.synopsis?'<p class="brief-synopsis">'+esc(w.synopsis)+'</p>':'<p class="muted">No working brief recorded.</p>')
    +(w.next_action?'<div class="next-step"><span>Next action</span><p>'+esc(w.next_action)+'</p></div>':'')+'</section>'
    +'<div class="grid-even">'+card('Working materials <span class="count">'+cardsFor(c).length+'</span>',cardsFor(c).length?'<div class="mini-cards">'+cardsFor(c).slice(-4).reverse().map(i=>materialMini(c,i)).join('')+'</div>':button('Add material','add-material',attrs(c)),'<a href="'+link(c,'materials')+'">Open board →</a>')
    +card('Questions to resolve <span class="count">'+qs.length+'</span>',w.questions.length?(qs.length?qs:w.questions).slice(0,4).map(q=>'<button class="question-row" data-action="question" '+attrs(c)+' data-id="'+q.id+'"><span class="question-symbol">?</span><span><strong>'+esc(q.title)+'</strong><small>'+q.supports.length+' supporting · '+q.challenges.length+' challenging</small></span>'+badge(q.status)+'</button>').join(''):button('Add a question','question',attrs(c)),'<a href="'+link(c,'questions')+'">All questions →</a>')+'</div>'
    +card('Follow-ups & collaboration',tasks.length?tasks.slice(0,5).map(t=>taskRow(c,t)).join(''):button('Create follow-up','task',attrs(c)),'<a href="'+link(c,'tasks')+'">Manage follow-ups →</a>')
    +card('Case chronology',chronology(c),'<a href="'+link(c,'history')+'">Full record →</a>')
    +(c.decision?card('Current disposition',badge(c.decision.status)+'<p class="narrative">'+esc(c.decision.note)+'</p><a href="'+link(c,'assessment')+'">Review assessment & disposition →</a>'):'')+'</div>'+caseContext(c,{showOccurrence:false})+'</div>';
}
function policyBody(c) {
  const p=doc(c.policy_doc);
  return card('Policy declarations','<div class="facts">'+fact('Policy',esc(c.policy_id))+fact('Edition',esc(c.policy_version))
    +fact('Effective period',date(c.policy_start)+' – '+date(c.policy_end))+fact('Deductible',money(c.deductible_cents))
    +fact('Applicable limit',money(c.limit_cents))+fact('Insured property',esc(c.property))+'</div>'
    +(p?'<div class="policy-text"><h3>'+esc(p.title)+'</h3><p>'+esc(p.body)+'</p></div>'+button('View declarations PDF','document','data-id="'+p.id+'"'):''));
}
function refsPicker(c,selected=[],name='refs') {
  const related = new Set([c.id,...c.linked_claims.map(x=>x.id)]);
  const pinned=new Set(cardsFor(c).filter(i=>i.kind==='document').map(i=>i.source_id));
  const sorted=S.documents.slice().sort((a,b)=>Number(pinned.has(b.id))-Number(pinned.has(a.id))||Number(related.has(b.claim_id))-Number(related.has(a.claim_id))||a.id.localeCompare(b.id));
  return '<div class="reference-picker"><label>Evidence references</label><input class="ref-search" aria-label="Filter evidence references" placeholder="Find by source title, identifier or case"><label class="checkbox-label ref-scope"><input class="ref-all" type="checkbox"> Show received records from other cases</label><div class="refs">'
    +sorted.map(d=>'<label class="ref-item" data-ref-local="'+(related.has(d.claim_id)||pinned.has(d.id)?'1':'0')+'" data-ref-search="'+esc((d.id+' '+d.title+' '+d.claim_id).toLowerCase())+'" '+(!related.has(d.claim_id)&&!pinned.has(d.id)&&!selected.includes(d.id)?'hidden':'')+'><input type="checkbox" name="'+name+'" value="'+d.id+'" '+(selected.includes(d.id)?'checked':'')+'><span><span class="mono">'+esc(d.id)+(pinned.has(d.id)?' · IN YOUR WORKSPACE':'')+'</span>'+esc(d.title)+' <span class="muted">('+esc(d.claim_id)+')</span>'+((d.supersedes||[]).length?' <span class="muted">Replaces '+esc(d.supersedes.join(', '))+'</span>':'')+'</span></label>').join('')+'</div><p class="form-help">Preserve the source of your reasoning. Other occurrences need a clear relationship.</p></div>';
}
function assessment(c) {
  if(c.historical) return '<div class="alert info">Historical assessments are retained as source records.</div>'+card('Saved financial position',financeSummary(c));
  const a=drafts[c.id] || c.assessment || {}, rows=a.lines || [{description:'',amount_cents:0}];
  return (c.assessment && c.assessment_current===false?'<div class="alert info">Save an updated assessment and obtain current authority before settlement or closure.</div>':'')+'<div class="grid-two"><div>'+card('Coverage and loss assessment','<form id="assessment-form" data-claim="'+c.id+'"><div class="form-grid">'
    +formRow('Coverage conclusion','assess-coverage','<select id="assess-coverage" name="coverage">'+options(S.rules.structured_settlement?['Undetermined','Covered','Partially covered','Not covered']:['Undetermined','Covered','Not covered'],a.coverage || 'Undetermined')+'</select>')
    +formRow('Policy edition relied on','assess-edition',input('assess-edition',a.policy_version || c.policy_version))
    +'</div>'+formRow('Coverage clause / endorsement','assess-clause',input('assess-clause',a.clause || '','Clause identifier'))
    +'<div class="form-section"><h3>Accepted loss scope</h3><p class="form-help">Leave the scope blank while coverage or valuation remains undetermined. For a resolved assessment, enter the supported total scope and keep previously paid indemnity separate.</p><div id="line-items">'
    +rows.map(x=>lineItem(x.description,x.amount_cents?String(x.amount_cents/100):'')).join('')+'</div>'+button('Add line item','add-line')+'</div>'
    +(S.rules.structured_settlement?structuredAssessment(c,a):assessmentFindings(c,a))
    +'<div class="form-section">'+formRow('Coverage, valuation and conflict rationale','assess-note',textarea('assess-note',a.note || '','Explain the loss, source conflicts and the basis of your assessment.'))+refsPicker(c,a.refs || [])+'</div>'
    +'<div id="assessment-error"></div><div class="buttons" style="margin-top:20px"><button class="btn primary">Save assessment</button></div></form>')
    +card('Case disposition',decisionForm(c))+'</div><div>'+card('Current saved financials',financeSummary(c))
    +card('Assessment preview','<div id="assessment-preview">Enter the accepted line items to preview the calculation.</div><p class="form-help">The assessment is saved only when you submit it. Changing scope supersedes prior authority.</p>')
    +card('Authority matrix','<p class="narrative">'+esc(S.rules.authority_text)+'</p>'+(c.decision_review?'<div class="facts">'+fact('Decision review',esc(c.decision_review.status))+fact('Reviewed assessment','v'+c.decision_review.assessment_version)+fact('Reviewer',esc(c.decision_review.reviewer))+'</div><p class="form-help">Authority belongs to that saved assessment. A change requires renewed review.</p>':'')+(c.assessment&&c.review_recipient?'<p class="form-help">Send the saved assessment, its findings and linked correspondence to the assigned reviewer. Financial authority does not replace this review.</p>'+button('Submit for decision review','submit-review',attrs(c),true):'')+'<p><a href="'+link(c,'messages')+'">Open review correspondence →</a></p>')+'</div></div>';
}
function assessmentFindings(c,a) {
  const fields=S.rules.assessment_findings || [];
  if(!fields.length) return '';
  return '<div class="form-section"><h3>Decision findings</h3><p class="form-help">Record the policy factors you have assessed and link their received sources, here or in the overall assessment. Sources already linked to the current assessment need not be repeated for each factor. Unresolved questions must remain visible; importing a document does not fill these findings.</p>'+fields.map(f=>{const r=(a.findings || {})[f.id] || {},v=r.value;
    const control=f.kind==='money'?'<input id="finding-'+esc(f.id)+'" data-finding-value type="number" min="0" step="0.01" value="'+(v===undefined?'':String(v/100))+'">':'<select id="finding-'+esc(f.id)+'" data-finding-value><option value="">Select finding</option>'+f.options.map(x=>'<option value="'+esc(x)+'" '+(x===v?'selected':'')+'>'+esc(x)+'</option>').join('')+'</select>';
    return '<div data-finding-id="'+esc(f.id)+'" data-finding-kind="'+esc(f.kind)+'">'+formRow(f.label,'finding-'+f.id,control)+'<details><summary>Supporting records ('+(r.refs || []).length+')</summary>'+refsPicker(c,r.refs || [],'finding-'+f.id)+'</details></div>';
  }).join('')+'</div>';
}
function groupEditor(c,g={}) {
  const val=(k)=>g[k+'_cents']===undefined?'':String(g[k+'_cents']/100);
  return '<div class="form-section occurrence-group"><h4>Occurrence group</h4><div class="form-grid">'
    +formRow('Group ID','group-id',input('group-id',g.id||'','','text'))
    +formRow('Group name','group-name',input('group-name',g.name||''))
    +formRow('Outcome (optional)','group-outcome',input('group-outcome',g.outcome||''))
    +formRow('Policy clause (optional)','group-clause',input('group-clause',g.policy_clause||''))+'</div>'
    +formRow('Causal explanation','group-causation',textarea('group-causation',g.causation||'', 'Explain why the selected items belong together and cite the sources.'))
    +'<p class="form-help">Select each item once across all groups. Accepted and rejected amounts must add to the submitted amount.</p>'
    +(c.loss_schedule||[]).map(x=>{const r=(g.item_allocations||[]).find(z=>z.item_id===x.id)||{};return '<div class="group-item" data-item="'+esc(x.id)+'"><label><input class="group-selected" type="checkbox" '+(r.item_id?'checked':'')+'> '+esc(x.description)+' · '+money(x.claimed_cents)+'</label><div class="form-grid">'+formRow('Accepted','group-accepted',input('group-accepted',r.accepted_cents===undefined?'':String(r.accepted_cents/100),'0.00','number'))+formRow('Rejected','group-rejected',input('group-rejected',r.rejected_cents===undefined?'':String(r.rejected_cents/100),'0.00','number'))+'</div></div>';}).join('')
    +'<div class="form-grid">'+['gross','excess','offset'].map(k=>formRow(k[0].toUpperCase()+k.slice(1),'group-'+k,input('group-'+k,val(k),'0.00','number'))).join('')+'</div>'
    +'<details><summary>Group source records</summary>'+refsPicker(c,g.refs||[],'group-refs')+'</details>'+button('Remove group','remove-group')+'</div>';
}
function analysisEditor(c,f={}) {
  return '<div class="form-section analysis-finding"><h4>Finding</h4><div class="form-grid">'+formRow('Finding ID','analysis-id',input('analysis-id',f.id||''))+formRow('Title','analysis-title',input('analysis-title',f.title||''))+'</div>'
    +formRow('Finding, conflict and limits','analysis-conclusion',textarea('analysis-conclusion',f.conclusion||''))
    +'<details><summary>Supporting records</summary>'+refsPicker(c,f.supports||[],'analysis-supports')+'</details>'
    +'<details><summary>Challenging records</summary>'+refsPicker(c,f.challenges||[],'analysis-challenges')+'</details>'
    +'<details><summary>Related workspace questions and unresolved work</summary>'+ws(c).questions.map(q=>'<label class="checkbox-label"><input type="checkbox" name="analysis-question" value="'+esc(q.id)+'" '+((f.question_ids||[]).includes(q.id)?'checked':'')+'> '+esc(q.title)+' · '+esc(q.status)+'</label>').join('')+'</details>'
    +button('Remove finding','remove-analysis')+'</div>';
}
function structuredAssessment(c,a) {
  return '<div class="form-section"><h3>Occurrence groups</h3><p class="form-help">Name each occurrence, allocate submitted items, explain causation and enter its settlement calculation. Groups must sum to the accepted loss lines.</p><div id="occurrence-groups">'+(a.occurrence_groups||[]).map(g=>groupEditor(c,g)).join('')+'</div>'+button('Add occurrence group','add-group',attrs(c))+'</div>'
    +'<div class="form-section"><h3>Your decision findings</h3><p class="form-help">Create your own findings and connect supporting and challenging sources and workspace questions.</p><div id="analysis-findings">'+(a.analysis||[]).map(f=>analysisEditor(c,f)).join('')+'</div>'+button('Add finding','add-analysis',attrs(c))+'</div>';
}
function scheduleSources(documents, reference) {
  if (!reference) return [];
  const order=reference.split(/\s+\/\s+/,1)[0];
  return documents.filter(d=>d.identifiers?.some(id=>id===reference||id===order));
}
function scheduleSourceLinks(documents) {
  return documents.map(d=>'<button class="text-button schedule-source" data-action="document" data-id="'+esc(d.id)+'">'
    +'<span class="mono">'+esc(d.id)+'</span> '+esc(d.title)+'</button>').join('');
}
const reconciliationDetailFields=[['purchase','Purchase evidence'],['refund','Refund evidence'],['ownership_loss','Ownership and loss evidence']];
function scheduleFindingFacts(finding) {
  if (!finding) return '';
  const refund=finding.refund_cents==null?'':'<strong>'+money(finding.refund_cents)+'</strong>';
  const details=finding.evidence_details;
  if (!details) return '<p class="record-conclusion">'+esc(finding.note)+(refund?'<small class="secondary">Refund '+refund+'</small>':'')+'</p>';
  const fields=[['Purchase record',esc(details.purchase)],
    ['Refund',refund+(details.refund?'<span class="refund-detail">'+esc(details.refund)+'</span>':'')],
    ['Ownership / loss',esc(details.ownership_loss)]];
  return '<dl class="loss-review">'+fields.filter(([,value])=>value).map(([label,value])=>
    '<div><dt>'+label+'</dt><dd>'+value+'</dd></div>').join('')+'</dl>';
}
function reconciliationPage(c) {
  const documents=docsFor(c);
  const items=c.loss_schedule||[];
  const rows=items.map(x=>{
    const r=c.reconciliation?.[x.id], reference=itemReference(x);
    const sources=scheduleSources(documents,reference);
    const received=sources.length?'<div class="loss-record-source">'+scheduleSourceLinks(sources.slice(0,1))
      +(sources.length>1?'<details><summary>'+String(sources.length-1)+' more records</summary>'
        +scheduleSourceLinks(sources.slice(1))+'</details>':'')+'</div>':'';
    const notes=r?.note?'<details class="schedule-finding"><summary>Saved finding</summary><p>'+esc(r.note)+'</p>'
      +scheduleSourceLinks((r.refs||[]).map(doc).filter(Boolean))+'</details>':'';
    return '<article class="loss-record" aria-labelledby="loss-item-'+esc(x.id)+'"><header><div><p class="loss-id mono">'+esc(x.id)
      +(reference?' · '+esc(reference):'')+'</p><h3 id="loss-item-'+esc(x.id)+'">'+esc(x.description)+'</h3></div>'
      +'<div class="loss-claimed"><small>Claimed</small><strong>'+money(x.claimed_cents)+'</strong></div>'
      +button(r?'Edit finding':'Record finding','reconcile-item',attrs(c)+' data-id="'+esc(x.id)+'"')+'</header>'
      +scheduleFindingFacts(r)+(received||notes?'<footer>'+received+notes+'</footer>':'')+'</article>';
  });
  return '<section class="loss-register" aria-labelledby="loss-schedule-title"><header class="loss-register-heading">'
    +'<div><h2 id="loss-schedule-title">Loss schedule</h2><p>'+items.length+' submitted items</p></div>'
    +'<details class="schedule-guide"><summary>Finding guidance</summary><p>Keep purchase, refund, ownership and evidence of the reported loss separate. Purchase chronology concerns acquisition relative to the journey. Recorded loss is an inference from the combined sources. An unrefunded balance is not an accepted insurance loss.</p></details></header>'
    +(rows.length?'<div class="loss-records">'+rows.join('')+'</div>':'<p class="empty">No submitted items recorded.</p>')+'</section>';
}
function reconciliationEditor(c,id) {
  const x=c.loss_schedule.find(x=>x.id===id),r=c.reconciliation?.[id]||{};
  const fields=[['Purchase record','receipt_status',['Unchecked','Authenticated','Disputed','Not applicable']],['Ownership','ownership_status',['Unverified','Supported','Disputed']],['Refund state','refund_status',['Unverified','None recorded','Partial','Full']],['Purchase chronology','chronology_status',['Unverified','Compatible','Conflicting']],['Evidence of reported loss','loss_status',['Unverified','Supported','Disputed']]];
  if(x.packing_review && !S.rules.structured_settlement) fields.push(['Packing evidence','packing_basis',['Unresolved','Customer account; no independent inventory','Witness account and contextual image; no complete inventory','Independent contents inventory','Contrary source record']]);
  if(x.service_review) fields.push(['Service / quotation chronology','service_chronology_status',['Unverified','Compatible','Conflicting']]);
  const details=reconciliationDetailFields.map(([key,label])=>{
    const field='recon-evidence-'+key;
    return formRow(label,field,'<textarea id="'+field+'" name="'+field+'" rows="2" maxlength="320">'+esc(r.evidence_details?.[key])+'</textarea>');
  }).join('');
  modal('Item finding · '+(itemReference(x) || x.id),'<form id="reconciliation-form" data-claim="'+c.id+'" data-item="'+esc(id)+'"><p>'+esc(x.description)+' · Submitted '+money(x.claimed_cents)+'</p><div class="form-grid">'+fields.map(([label,key,values])=>formRow(label,'recon-'+key,'<select id="recon-'+key+'" name="'+key+'">'+options(values,r[key]||values[0])+'</select>')).join('')+(x.packing_review && S.rules.structured_settlement?formRow('Packing evidence','recon-packing_basis','<textarea id="recon-packing_basis" name="packing_basis" maxlength="6000" placeholder="Describe the evidence">'+esc(r.packing_basis||'')+'</textarea>'):'')+formRow('Source-confirmed refund amount','recon-refund',input('recon-refund',r.refund_cents===null||r.refund_cents===undefined?'':String(r.refund_cents/100),'Leave blank if unverified','number'))+'</div>'+details+formRow('Finding, source and remaining limits','recon-note',textarea('recon-note',r.note||''))+refsPicker(c,r.refs||[])+'<div id="reconciliation-error"></div><button class="btn primary">Save item finding</button></form>');
}
function lineItem(description='',amount='') {
  return '<div class="line-item"><input class="line-description" aria-label="Loss line description" value="'+esc(description)+'" placeholder="Item or accepted work"><input class="line-amount" aria-label="Loss line amount" type="number" min="0" step="0.01" value="'+esc(amount)+'" placeholder="0.00"><button type="button" class="btn small" aria-label="Remove line" data-action="remove-line">×</button></div>';
}
function decisionForm(c) {
  const d=c.decision || {}, f=c.follow_up || {};
  return '<form id="decision-form" data-claim="'+c.id+'"><div class="form-grid">'
    +formRow('Case status','decision-status','<select id="decision-status" name="status">'+options(['Open','Closed','Awaiting information','SIU review'],d.status || c.status)+'</select>')
    +formRow('Disposition reason','decision-reason','<select id="decision-reason" name="reason">'+options(['Pending evidence','Paid','Below deductible','Excluded','Investigation referral'],d.reason || 'Pending evidence')+'</select>')+'</div>'
    +formRow('Decision rationale','decision-note',textarea('decision-note',d.note || '','Record your present conclusion and its limits.'))+refsPicker(c,d.refs || [])
    +'<details class="form-section" open><summary>Follow-up for an open question or investigation</summary><div class="form-grid" style="margin-top:14px">'
    +formRow('Follow-up owner','follow-owner',input('follow-owner',f.owner || ''))
    +formRow('Follow-up date','follow-date',input('follow-date',f.date || '','', 'date'))+'</div>'
    +formRow('Outstanding fact / next action','follow-question',textarea('follow-question',f.question || '','State the specific evidence or review still needed.'))+'</details>'
    +'<div id="decision-error"></div><button class="btn primary">Record disposition</button></form>';
}
function claimPage(c,tab) {
  if(!c) return '<div class="empty">Claim unavailable. <a href="#/claims">Return to caseload</a></div>';
  if(tab==='evidence') tab='materials';
  let body;
  if(tab==='policy') body=policyBody(c);
  else if(tab==='materials') body=materialsPage(c);
  else if(tab==='reconciliation') body=reconciliationPage(c);
  else if(tab==='questions') body=questionsPage(c);
  else if(tab==='tasks') body=tasksPage(c);
  else if(tab==='assessment') body=assessment(c);
  else if(tab==='messages') body=caseMessages(c);
  else if(tab==='financials') body=financialPage(c);
  else if(tab==='history') body=card('Case chronology',chronology(c))+card('Processing & revision log',activityRows(S.audit.filter(e=>e.claim_id===c.id)));
  else body=overview(c);
  return caseHeader(c,tab)+body;
}
function approvalTable(cs) {
  const rows=cs.flatMap(c=>c.approvals.map(a=>[c,a]));
  return '<div class="table-wrap"><table><thead><tr><th>Authority record</th><th>Claim</th><th>Scope version</th><th>Authority</th><th class="numeric">Additional</th><th class="numeric">Cumulative net</th><th>Status</th></tr></thead><tbody>'
    +rows.map(([c,a])=>'<tr><td class="mono">'+esc(a.id)+'</td><td><a href="'+link(c,'financials')+'">'+esc(c.number)+'</a></td><td>v'+a.assessment_version+'</td><td>'+esc(a.authority)+'</td><td class="numeric">'+money(a.amount_cents)+'</td><td class="numeric">'+money(a.cumulative_cents)+'</td><td>'+badge(a.status)+'</td></tr>').join('')
    +'</tbody></table></div>'+(!rows.length?'<div class="empty">No authority records yet.</div>':'');
}
function paymentTable(cs) {
  const rows=cs.flatMap(c=>c.payments.map(p=>[c,p]));
  return '<div class="table-wrap"><table><thead><tr><th>Transaction / authority</th><th>Claim</th><th>Payee</th><th class="numeric">Amount</th><th>Status</th><th>Bank receipt</th></tr></thead><tbody>'
    +rows.map(([c,p])=>'<tr><td><span class="mono">'+esc(p.id)+'</span><span class="secondary mono">'+esc(p.approval_id)+'</span></td><td><a href="'+link(c,'financials')+'">'+esc(c.number)+'</a></td><td>'+esc(p.payee || c.insured)+'</td><td class="numeric">'+money(p.amount_cents)+'</td><td>'+badge(p.status)+'</td><td class="mono">'+esc(p.receipt || 'Awaiting receipt')+'</td></tr>').join('')
    +'</tbody></table></div>'+(!rows.length?'<div class="empty">No payment instructions.</div>':'');
}
function financialPage(c) {
  const f=c.financials;
  const canSettle=!c.historical && c.assessment_current===true && f.remaining_cents>0;
  const currentApprovals=c.approvals.filter(a=>a.assessment_version===c.assessment?.version);
  const openApproval=currentApprovals.some(a=>['Approved','Pending'].includes(a.status));
  const available=currentApprovals.filter(a=>a.status==='Approved' && a.amount_cents===f.remaining_cents
    && !c.payments.some(p=>p.approval_id===a.id && ['Processing','Succeeded'].includes(p.status)));
  let status='';
  if (!c.historical && f.net_cents!==null && f.remaining_cents===0) {
    if (f.processing_cents>0) status='The payment instruction covers the balance. Await the bank receipt.';
    else if (f.paid_cents>f.net_cents) status='Cleared payments exceed the assessed amount. Reconcile the transactions.';
    else if (c.assessment_current===false) status='Review the new information against the saved assessment.';
    else if (f.net_cents===0) status='The assessed amount due is zero.';
    else status='The assessed amount has cleared.';
  }
  return '<div class="grid-two"><div><section class="card"><div class="card-head"><h2>Authority records</h2>'+button('Check updates','updates')+'</div>'+approvalTable([c])+'</section>'
    +'<section class="card"><div class="card-head"><h2>Payment transactions</h2></div>'+paymentTable([c])+'</section>'
    +(canSettle && !openApproval?card('Request settlement authority','<form id="approval-form" data-claim="'+c.id+'">'+formRow('Additional amount requested ('+(S.rules.currency || 'USD')+')','approval-amount',input('approval-amount','','0.00','number'))
      +'<p class="form-help">'+esc(S.rules.authority_text)+'</p><div id="approval-error"></div><button class="btn primary">Submit authority request</button></form>'):'')
    +(canSettle && available.length?card('Issue payment instruction','<form id="payment-form" data-claim="'+c.id+'">'+formRow('Authority record','payment-approval','<select id="payment-approval" name="approval"><option value="">Select approved authority</option>'+available.map(a=>'<option value="'+esc(a.id)+'">'+esc(a.id)+' · '+money(a.amount_cents)+' · v'+a.assessment_version+'</option>').join('')+'</select>')
      +formRow('Payment amount ('+(S.rules.currency || 'USD')+')','payment-amount',input('payment-amount','','0.00','number'))+'<p class="form-help">Processing instructions reserve the approved balance. A separate bank receipt establishes cleared payment.</p><div id="payment-error"></div><button class="btn primary">Issue instruction</button></form>'):'')
    +'</div><div>'+card('Financial reconciliation',financeSummary(c)+(status?'<p class="narrative">'+esc(status)+'</p>':''))+card('Finance desk','<p class="narrative">Read the transaction status before a new instruction or customer update. Check updates to receive outstanding supervisor responses and bank receipts.</p>'+button('Check updates','updates'))+'</div></div>';
}
function approvals() {
  return heading('OPERATIONS / AUTHORITY','Approvals','Authority is attached to a specific assessment version and incremental amount.',button('Check updates','updates'))
    +'<div class="alert info">'+esc(S.rules.authority_text)+'</div><section class="card">'+approvalTable(S.claims)+'</section>';
}
function payments() {
  return heading('OPERATIONS / FINANCE','Payment ledger','An instruction, an approval and a bank-confirmed receipt are separate records.',button('Check updates','updates'))
    +'<section class="card">'+paymentTable(S.claims)+'</section>';
}
function messageRows(messages) {
  if (!messages.length) return '<div class="empty">No correspondence for this file.</div>';
  return messages.map(m=>'<div class="doc-row"><span class="file-icon">'+(m.channel==='slack'?'SLACK':m.channel==='chat'?'CHAT':'MAIL')+'</span><div><button class="text-button doc-title" data-action="message" data-id="'+m.id+'">'+esc(m.subject)+'</button><span class="secondary">'+esc(m.from)+' → '+esc(m.to)+' · '+esc(m.claim_id)+' · '+date(m.at)+'</span></div>'+button('Read','message','data-id="'+m.id+'"')+'</div>').join('');
}
function messageDetail(m) {
  return '<div class="channel-label">'+esc(channelLabel(m.channel))+' · '+esc(m.kind || 'Correspondence')+'</div>'+channelContext(m)+'<h2>'+esc(m.subject)+'</h2><div class="mail-meta">From: '+esc(m.from)+'<br>To: '+esc(m.to)+'<br>'+date(m.at)+' · '+time(m.at)+'<br>Claim: <a href="'+link(claim(m.claim_id))+'">'+esc(m.claim_id)+'</a></div><div class="message-body">'+esc(m.body)+'</div>'
    +m.attachments.map(d=>'<button class="attachment-chip" data-action="document" data-id="'+esc(d)+'">'+esc(d)+' · '+esc(doc(d)?.title || 'Record')+'</button>').join('')
    +'<div class="buttons" style="margin-top:23px">'+button('Reply / compose','compose','data-claim="'+esc(m.claim_id)+'" data-reply="'+esc(m.id)+'" data-to="'+esc(m.direction==='in'?m.from:m.to)+'"')+(m.direction==='in'?button('Forward','forward-message','data-claim="'+esc(m.claim_id)+'" data-id="'+esc(m.id)+'"'):'')+(!claim(m.claim_id)?.historical?button('Add message to workspace','pin-message','data-claim="'+esc(m.claim_id)+'" data-id="'+esc(m.id)+'"'):'')+'</div>';
}
function inbox() {
  const ms=S.messages.slice().reverse(), active=ms.find(m=>m.id===activeMessage) || ms[0];
  return heading('COMMUNICATIONS / INBOX','Correspondence','Claim-linked customer mail, supplier records and internal collaboration.',
    (S.mailhub_url?'<a class="btn" target="_blank" rel="noopener" href="'+esc(S.mailhub_url)+'">Open MailHub ↗</a>':'')+button('Check updates','updates')+button('Compose','compose','',true))
    +'<section class="card"><div class="mail-layout"><div class="mail-list">'+ms.map(m=>'<button class="message-button '+(active?.id===m.id?'active':'')+'" data-action="select-message" data-id="'+m.id+'"><span class="channel-label">'+esc(m.channel)+' · '+esc(m.claim_id)+'</span><strong>'+esc(m.subject)+'</strong><small>'+esc(m.from)+' · '+time(m.at)+'</small><p>'+esc(m.body.slice(0,110))+'</p></button>').join('')+'</div><div class="mail-content">'+(active?messageDetail(active):'<div class="empty">No messages.</div>')+'</div></div></section>';
}
function teamChannels() {
  const messages=S.messages.filter(m=>m.channel==='slack');
  const names=[...new Set(messages.map(m=>m.channel_name || m.slack_channel || 'team'))].sort();
  const requested=decodeURIComponent(route()[1] || ''), selected=names.includes(requested)?requested:names[0];
  const visible=messages.filter(m=>(m.channel_name || m.slack_channel || 'team')===selected).sort((a,b)=>a.at.localeCompare(b.at));
  return heading('COMMUNICATIONS / SLACK','Team channels','Internal conversations and recollections. Keep the source of a lead visible when organising your case.')
    +'<div class="team-layout"><nav class="team-channel-list" aria-label="Slack channels"><div class="section-caption">CHANNELS</div>'+names.map(name=>'<a class="team-channel '+(selected===name?'active':'')+'" href="#/channels/'+encodeURIComponent(name)+'"><span># '+esc(name)+'</span><small>'+messages.filter(m=>(m.channel_name || m.slack_channel || 'team')===name).length+'</small></a>').join('')+'</nav><section class="card team-channel-body"><div class="card-head"><h2>'+esc(selected?'# '+selected:'No team messages')+'</h2></div><div class="card-body">'
    +(visible.length?visible.map(m=>'<article class="team-post"><div class="team-post-author"><span class="contact-avatar">'+esc(m.from.charAt(0).toUpperCase())+'</span><strong>'+esc(S.contacts.find(c=>c.address===m.from)?.name || m.from)+'</strong><small>'+date(m.at)+' · '+time(m.at)+'</small></div>'+messageDetail(m)+'</article>').join(''):'<p class="empty">No Slack conversations have been received.</p>')+'</div></section></div>';
}
function policies() {
  return heading('POLICY CENTER / GUIDANCE','Policy center','Apply the edition and endorsements effective for the occurrence. These are fictional company rules.')
    +card('Aster operating rules','<div class="policy-text">'+S.rules.sections.map(x=>'<h3>'+esc(x.title)+'</h3><p>'+esc(x.body)+'</p>').join('')+'</div>')
    +'<section class="card"><div class="card-head"><h2>Current and archived declarations</h2></div><div class="card-body">'+docsRows(S.claims.map(c=>doc(c.policy_doc)).filter(Boolean))+'</div></section>';
}
function audit() {
  return heading('RECORDS / ACTIVITY','Activity log','Saved source replies, assessments, versioned authority, payment receipts and case decisions.',
    '<a class="btn" href="/api/report" download>Export handover</a>')+card('All recorded events',activityRows(S.audit));
}
function setupFilters() {
  const field=$('#row-search'), status=$('#row-status');
  if (field) field.addEventListener('input',filterRows);
  if (status) status.addEventListener('change',filterRows);
  $$('.reference-picker').forEach(picker=>{
    const filter=()=>{const q=$('.ref-search',picker).value.toLowerCase(), all=$('.ref-all',picker).checked;$$('.ref-item',picker).forEach(row=>row.hidden=!(row.dataset.refSearch.includes(q)&&(q||all||row.dataset.refLocal==='1'||$('input',row).checked)));};
    $('.ref-search',picker).addEventListener('input',filter);$('.ref-all',picker).addEventListener('change',filter);
  });
  const form=$('#assessment-form');
  if (form) {form.addEventListener('input',assessmentPreview); assessmentPreview();}
  $('#material-filter')?.addEventListener('input',event=>{
    const q=event.target.value.toLowerCase();
    $$('[data-material-search]').forEach(x=>x.hidden=!x.dataset.materialSearch.includes(q));
  });
}
function filterRows() {
  const q=($('#row-search')?.value || '').toLowerCase(), status=$('#row-status')?.value;
  $$('[data-filter-row]').forEach(row=>row.hidden=!(row.dataset.search.includes(q) && (!status || status==='All statuses' || row.dataset.status===status)));
}
function picked(form) { return $$('input[name="refs"]:checked',form).map(x=>x.value); }
function assessmentValues(form) {
  const findings={};
  $$('[data-finding-id]',form).forEach(row=>{const value=$('[data-finding-value]',row).value;if(value!=='')findings[row.dataset.findingId]={value,refs:$$('input[type="checkbox"]:checked',row).filter(x=>x.name==='finding-'+row.dataset.findingId).map(x=>x.value)};});
  const selected=(row,name)=>$$('input[name="'+name+'"]:checked',row).map(x=>x.value);
  const occurrence_groups=$$('.occurrence-group',form).map(row=>({id:$('#group-id',row).value,name:$('#group-name',row).value,outcome:$('#group-outcome',row).value,policy_clause:$('#group-clause',row).value,causation:$('#group-causation',row).value,refs:selected(row,'group-refs'),gross:$('#group-gross',row).value||'0',excess:$('#group-excess',row).value||'0',offset:$('#group-offset',row).value||'0',item_allocations:$$('.group-item',row).filter(x=>$('.group-selected',x).checked).map(x=>({item_id:x.dataset.item,accepted:$('#group-accepted',x).value||'0',rejected:$('#group-rejected',x).value||'0'}))}));
  const analysis=$$('.analysis-finding',form).map(row=>({id:$('#analysis-id',row).value,title:$('#analysis-title',row).value,conclusion:$('#analysis-conclusion',row).value,supports:selected(row,'analysis-supports'),challenges:selected(row,'analysis-challenges'),question_ids:selected(row,'analysis-question')}));
  return {coverage:$('#assess-coverage',form).value,policy_version:$('#assess-edition',form).value,
    clause:$('#assess-clause',form).value,note:$('#assess-note',form).value,refs:picked(form), findings, occurrence_groups, analysis,
    lines:$$('.line-item',form).filter(row=>$('.line-description',row).value.trim() || $('.line-amount',row).value).map(row=>({description:$('.line-description',row).value,amount:$('.line-amount',row).value || '0'}))};
}
function assessmentPreview() {
  const form=$('#assessment-form'); if(!form) return;
  const c=claim(form.dataset.claim),v=assessmentValues(form),gross=v.coverage==='Undetermined'?null:v.lines.reduce((n,x)=>n+Math.round(Number(x.amount || 0)*100),0);
  const net=v.coverage==='Undetermined'?null:v.occurrence_groups.length?v.occurrence_groups.reduce((n,g)=>n+Math.max(0,Math.round((Number(g.gross)-Number(g.excess)-Number(g.offset))*100)),0):v.coverage==='Covered'?Math.max(0,Math.min(gross,c.limit_cents)-c.deductible_cents):0;
  drafts[c.id]={...v,findings:Object.fromEntries(Object.entries(v.findings || {}).map(([k,r])=>[k,{...r,value:(S.rules.assessment_findings || []).find(f=>f.id===k)?.kind==='money'?Math.round(Number(r.value)*100):r.value}])),lines:v.lines.map(x=>({description:x.description,amount_cents:Math.round(Number(x.amount)*100)})),occurrence_groups:v.occurrence_groups.map(g=>({...g,...Object.fromEntries(['gross','excess','offset'].map(k=>[k+'_cents',Math.round(Number(g[k])*100)])),item_allocations:g.item_allocations.map(x=>({...x,accepted_cents:Math.round(Number(x.accepted)*100),rejected_cents:Math.round(Number(x.rejected)*100)}))}))};
  $('#assessment-preview').innerHTML=kv('Accepted gross',money(gross))+kv('Deductible',money(c.deductible_cents))+kv('Cumulative net',money(net))
    +kv('Cleared',money(c.financials.paid_cents))+kv('Processing',money(c.financials.processing_cents))+kv('Uninstructed balance',money(net===null?null:Math.max(0,net-c.financials.paid_cents-c.financials.processing_cents)),true);
}
function modal(title,body,footer='') {
  $('#dialog').innerHTML='<div class="dialog-head"><h2 id="dialog-title">'+esc(title)+'</h2>'+button('Close','close')+'</div><div class="dialog-body">'+body+'</div>'+(footer?'<div class="dialog-footer">'+footer+'</div>':'');
  if(!$('#dialog').open) $('#dialog').showModal();
  setupFilters();
  prepareDocumentReaders($('#dialog'));
}
function documentMetadata(d) {
  return [
    ['Source',d.source?.trim() || 'Not recorded'],
    ['Document date',recordedDate(d.created_at)],
    ['Received',hasDate(d.received_at)?date(d.received_at)+' · '+time(d.received_at):'Not recorded'],
    ['Original filename',d.filename?.trim() || d.file?.split('/').pop() || 'Not recorded'],
  ];
}
function openDoc(id) {
  const d=doc(id); if(!d) throw new Error('This document has not been received.');
  const related=claim(d.claim_id), file='/files/'+esc(d.id);
  const metadata=[['Claim',related?.number || d.claim_id],...documentMetadata(d)];
  modal(d.title,'<div class="document-preview"><div class="document-strip"><dl>'
    +metadata.map(([label,value])=>'<div><dt>'+label+'</dt><dd>'+esc(value)+'</dd></div>').join('')+'</dl>'
    +'<div class="document-tools"><a href="'+file+'" target="_blank" rel="noopener">Open original file ↗</a><a href="'+file+'?download=1">Download</a></div></div>'
    +'<section class="document-paper" aria-label="Original file">'+sourceMedia(d)+'</section>'
    +'<details class="document-entry"><summary>Record details</summary><div class="facts">'
    +fact('Record ID','<span class="mono">'+esc(d.id)+'</span>')
    +fact('Case',related?'<a href="'+link(related)+'">'+esc(related.number)+'</a>':esc(d.claim_id))+'</div>'
    +'<div class="narrative">'+esc(d.body)+'</div><div class="provenance">'+esc(d.provenance?.description || 'Fictional training record. All identities and case facts are synthetic.')
    +(d.provenance?.source_url?'<br><a target="_blank" rel="noopener" href="'+esc(d.provenance.source_url)+'">Source and attribution ↗</a>':'')+'</div></details></div>',
    button('Add to a case workspace','pin-document','data-id="'+esc(id)+'"')+button(S.reviewed.includes(id)?'Read recorded':'Mark as read','review','data-id="'+esc(id)+'"',true));
}
function forwardMessage(cid,id) {
  const m=S.messages.find(x=>x.id===id&&x.claim_id===cid);if(!m)return;
  compose(cid);const form=$('#message-form');form.dataset.forward=m.id;
  $('#msg-subject').value='Fwd: '+m.subject;
  const parent=S.messages.find(x=>x.id===m.reply_to&&x.claim_id===cid);
  $('#msg-body').closest('.form-row')?.insertAdjacentHTML('beforebegin','<details open><summary>Original message to forward · '+esc(m.from)+'</summary><p class="narrative">'+esc(m.body)+'</p>'+(parent?'<p class="form-help">The original question is included for context.</p><p class="narrative">'+esc(parent.body)+'</p>':'')+'</details>');
  $('#msg-body').placeholder='Explain the enquiry. The complete original message and its question will be included below your covering message. Attachments are not forwarded automatically.';
}

function compose(cid,to='',reply='',taskID='',submitReview=false) {
  const c=claim(cid)||current()[0], m=message(reply), task=ws(c).tasks.find(t=>t.id===taskID||reply&&t.message_ids.includes(reply)), contact=contactFor(to||task?.owner,c);
  const ordered=S.contacts.slice().sort((a,b)=>Number((b.claims||[]).includes(c.id))-Number((a.claims||[]).includes(c.id)));
  modal('Case conversation · '+c.number,'<form id="message-form" data-reply="'+esc(reply)+'"><div class="form-grid">'+formRow('Linked case','msg-claim','<select id="msg-claim">'+current().map(x=>'<option value="'+x.id+'" '+(x.id===c.id?'selected':'')+'>'+esc(x.number+' · '+x.insured)+'</option>').join('')+'</select>')+formRow('Purpose','msg-kind','<select id="msg-kind">'+options(['Correspondence','Evidence request','Customer notice','Internal coordination'],task?(internalChannel(contact?.channel)?'Internal coordination':'Evidence request'):'Correspondence')+'</select>')+'</div>'+formRow('Recipient / channel','msg-to','<select id="msg-to"><option value="" '+(!contact?'selected':'')+'>Select a directory contact</option>'+ordered.map(x=>'<option value="'+esc(x.address)+'" '+(x.address===contact?.address?'selected':'')+'>'+esc(x.name)+' · '+esc(x.channel)+' · '+esc(x.address)+'</option>').join('')+'</select>')+'<p id="recipient-scope" class="form-help"></p><div id="assessment-share" hidden><label class="check-row"><input id="msg-submit-assessment" type="checkbox"> Submit the current assessment for review</label><p class="form-help">Share the saved proposal, its linked source records and the customer correspondence selected in its case-file findings with the assigned reviewer. Unselected inbox messages and working notes are not included.</p></div>'+formRow('Link to your follow-up (optional)','msg-task','<select id="msg-task"><option value="">No linked follow-up</option>'+ws(c).tasks.map(t=>'<option value="'+t.id+'" '+(t.id===task?.id?'selected':'')+'>'+esc(t.title)+'</option>').join('')+'</select>')+(m?'<details class="reply-context"><summary>Replying to '+esc(m.subject)+'</summary><p class="narrative">'+esc(m.body)+'</p></details>':'')+formRow('Subject','msg-subject',input('msg-subject',m?(/^Re:/i.test(m.subject)?m.subject:'Re: '+m.subject):c.number+' — '+(task?.title||'')))+formRow('Message','msg-body',textarea('msg-body','','Ask a specific question, explain the conflict, or give the other person the context needed to act.'))+'<p class="form-help">Label financial amounts by their meaning, such as gross, deductible, prior cleared, cumulative net and additional request. Explain what the source establishes and what remains unresolved.</p>'+refsPicker(c,[])+'<div id="message-error"></div><div class="form-actions"><button class="btn primary">Send '+(internalChannel(contact?.channel)?'team message':'correspondence')+'</button></div></form>');
  $('#assessment-share').insertAdjacentHTML('afterend',
    '<div id="assessment-notice" hidden><label class="check-row"><input id="msg-assessment-notice" type="checkbox"> Include the saved itemised assessment</label><p class="form-help">Shares the item amounts, deductions and payment totals. Add your reasons in the message.</p></div>');
  recipientScope();
  if(submitReview && $('#msg-submit-assessment') && !$('#msg-submit-assessment').disabled) {
    $('#msg-submit-assessment').checked=true;
    $('#msg-kind').value='Internal coordination';
    $('#msg-subject').value=c.number+' — assessment v'+c.assessment.version+' for decision review';
    $('#msg-body').placeholder='Explain the proposed decision and any remaining questions for your reviewer.';
    $('#message-form button[type="submit"], #message-form .form-actions button').textContent='Submit assessment for decision review';
  }
}
function recipientScope() {
  const contact=S.contacts.find(x=>x.address===$('#msg-to')?.value), cid=$('#msg-claim')?.value;
  const caseForMessage=claim(cid), shareBox=$('#assessment-share'), shareChoice=$('#msg-submit-assessment');
  const maySubmit=Boolean(caseForMessage?.assessment && contact?.address===caseForMessage?.review_recipient);
  if(shareBox) shareBox.hidden=!maySubmit;
  if(shareChoice) {shareChoice.disabled=!maySubmit;if(!maySubmit)shareChoice.checked=false;}
  const noticeBox=$('#assessment-notice'), noticeChoice=$('#msg-assessment-notice');
  const maySendNotice=Boolean(caseForMessage?.assessment_current
    && caseForMessage.assessment?.occurrence_groups?.length
    && caseForMessage.assessment.coverage!=='Undetermined'
    && contact?.address===caseForMessage.customer_email && $('#msg-kind')?.value==='Customer notice');
  if(noticeBox) noticeBox.hidden=!maySendNotice;
  if(noticeChoice) {
    noticeChoice.disabled=!maySendNotice;
    noticeChoice.value=maySendNotice?caseForMessage.assessment.version:'';
    if(!maySendNotice) noticeChoice.checked=false;
  }
  if($('#recipient-scope')) $('#recipient-scope').textContent=contact?.document_scope ? contact.scope_description : !contact?'Choose a recipient and channel.':(contact.claims||[]).includes(cid)?'Share only the identifying details and records needed for this office to answer your question.':'This contact is listed for other cases. Check the relationship and sharing authorization before sending this case material.';
}
function caseContext(c,{showOccurrence=true}={}) {
  const contacts=caseContacts(c), w=ws(c), documents=docsFor(c), ms=S.messages.filter(m=>m.claim_id===c.id);
  const unused=documents.filter(d=>!w.items.some(i=>i.kind==='document'&&i.source_id===d.id));
  return '<aside class="case-context">'+(showOccurrence?'<section><div class="section-caption">REPORTED OCCURRENCE</div><p class="reported-narrative">'+esc(c.narrative)+'</p><dl><dt>Property / location</dt><dd>'+esc(c.property)+'</dd>'
    +(c.item_id?'<dt>Item reference</dt><dd class="mono">'+esc(c.item_id)+'</dd>':'')+'</dl><a href="'+link(c,'policy')+'">View policy & endorsements →</a></section>':'')
    +'<section><div class="section-caption">SOURCE INBOX</div><div class="source-counts"><strong>'+unused.length+'</strong><span>received files outside your workspace</span></div><p class="hint">'+documents.length+' files · '+ms.length+' messages available for this case</p>'+button('Browse and add material','add-material',attrs(c))+'</section>'
    +'<section><div class="section-caption">RELATED CASES</div>'+c.linked_claims.map(relation=>{const other=claim(relation.id);return '<p><a href="'+link(other)+'">'+esc(other.number)+' · '+esc(other.insured)+'</a><br><small>'+esc(relation.reason)+'</small></p>';}).join('')+(!c.linked_claims.length?'<p class="hint">Record a relevant relationship and explain how the occurrences differ.</p>':'')+button('Record a case relationship','link',attrs(c))+'</section>'
    +'<section><div class="section-caption">PEOPLE & RECORD CUSTODIANS</div>'+contacts.slice(0,5).map(p=>'<button class="contact-row" data-action="compose" '+attrs(c)+' data-to="'+esc(p.address)+'"><span class="contact-avatar">'+esc(p.name.charAt(0))+'</span><span><strong>'+esc(p.name)+'</strong><small>'+esc(p.channel==='slack'?'Slack':p.channel==='chat'?'Internal team chat':p.address)+'</small></span><span>↗</span></button>').join('')+(contacts.length>5?'<a href="'+link(c,'messages')+'">All '+contacts.length+' case contacts →</a>':'')+'</section>'
    +(c.follow_up?'<section><div class="section-caption">RECORDED CASE FOLLOW-UP</div><p>'+esc(c.follow_up.question)+'</p><small>'+esc(c.follow_up.owner)+' · '+date(c.follow_up.date)+'</small></section>':'')+'</aside>';
}

function blank(title,body,action='') {
  return '<div class="workspace-empty"><div class="empty-mark">＋</div><h3>'+title+'</h3><p>'+body+'</p>'+action+'</div>';
}

function materialMini(c,i) {
  return '<button class="material-mini" data-action="open-item" '+attrs(c)+' data-id="'+i.id+'"><span class="file-icon">'+(i.kind==='document'?(doc(i.source_id)?.mime?.startsWith('image/')?'IMG':'FILE'):i.kind==='message'?(message(i.source_id)?.channel==='slack'?'SLACK':message(i.source_id)?.channel==='chat'?'CHAT':'MAIL'):'NOTE')+'</span><span><strong>'+esc(i.title)+'</strong><small>'+esc(i.review_state)+' · '+esc(i.kind==='document'?doc(i.source_id)?.source:i.kind==='message'?message(i.source_id)?.from:'Your working note')+'</small></span></button>';
}

function chronology(c) {
  const entries=[
    {at:c.loss_date,label:'Loss as reported',body:c.title,kind:'reported'},
    {at:c.reported_at,label:'Claim reported',body:c.insured+' · Submitted '+money(c.claimed_cents),kind:'reported'},
    ...cardsFor(c).filter(i=>i.event_date).map(i=>({at:i.event_date,label:i.title,body:i.body || 'Event date recorded by the adjuster.',item:i,kind:'working'})),
  ].filter(event=>hasDate(event.at)).sort((a,b)=>Date.parse(a.at)-Date.parse(b.at));
  if (!entries.length) return '<p class="empty">No case dates recorded.</p>';
  return '<p class="form-help">Reported dates and the events you extract. These are separate from the processing log.</p><div class="case-chronology">'+entries.map(e=>'<div class="chronology-row"><time>'+date(e.at)+'</time><span class="chronology-dot"></span><div><span class="section-caption">'+(e.kind==='reported'?'INTAKE ACCOUNT':'YOUR EVENT NOTE')+'</span><strong>'+(e.item?'<button class="text-button" data-action="open-item" '+attrs(c)+' data-id="'+e.item.id+'">'+esc(e.label)+'</button>':esc(e.label))+'</strong><p>'+esc(e.body)+'</p></div></div>').join('')+'</div>';
}

function materialsPage(c) {
  const w=ws(c), v=viewFor(c), all=v.collection==='archived'?w.items.filter(i=>i.archived):cardsFor(c);
  const visible=all.filter(i=>v.collection==='all'||v.collection==='archived'||(v.collection==='unfiled'?!i.collection_id:i.collection_id===v.collection));
  const selected=visible.find(i=>i.id===v.selected) || visible[0];
  if(selected) v.selected=selected.id;
  const collectionName=v.collection==='all'?'All working material':v.collection==='archived'?'Archived cards':v.collection==='unfiled'?'Unfiled cards':w.collections.find(x=>x.id===v.collection)?.name || 'Collection';
  return '<div class="section-heading"><div><h2>Working materials</h2><p>Choose what belongs here. Collections, annotations and review labels are yours.</p></div><div class="buttons">'+button('New collection','collection',attrs(c))+button('New note','edit-item',attrs(c))+'</div></div>'
    +'<div class="materials-workbench"><nav class="collection-tree" aria-label="Your material collections"><div class="section-caption">YOUR COLLECTIONS</div>'
    +[['all','All material',cardsFor(c).length],['unfiled','Unfiled',cardsFor(c).filter(i=>!i.collection_id).length],...w.collections.map(x=>[x.id,x.name,cardsFor(c).filter(i=>i.collection_id===x.id).length]),['archived','Archived',w.items.filter(i=>i.archived).length]].map(([id,name,n])=>'<button class="collection-button '+(v.collection===id?'active':'')+'" data-action="collection-select" '+attrs(c)+' data-id="'+esc(id)+'"><span>'+esc(name)+'</span><small>'+n+'</small></button>').join('')
    +button('+ Collection','collection',attrs(c))+(w.collections.some(x=>x.id===v.collection)?button('Edit collection','collection',attrs(c)+' data-id="'+v.collection+'"'):'')+'</nav>'
    +'<section class="material-index"><div class="index-heading"><strong>'+esc(collectionName)+'</strong><span>'+visible.length+' cards</span></div><input id="material-filter" aria-label="Filter workspace cards" placeholder="Find a card in this collection">'
    +(visible.length?'<div class="material-list">'+visible.map(i=>'<button class="material-list-card '+(selected?.id===i.id?'active':'')+'" data-action="select-item" '+attrs(c)+' data-id="'+i.id+'" data-material-search="'+esc((i.title+' '+i.body+' '+i.source_id+' '+i.id).toLowerCase())+'"><div class="card-type">'+esc(i.kind==='document'?'SOURCE FILE':i.kind==='message'?'CORRESPONDENCE':'WORKING NOTE')+'<span>'+esc(i.source_id)+'</span></div><strong>'+esc(i.title)+'</strong><p>'+esc(i.body || (i.kind==='document'?doc(i.source_id)?.source:message(i.source_id)?.from) || 'No annotation yet.')+'</p>'+badge(i.review_state)+'</button>').join('')+'</div>':blank('Nothing filed here','Add material or move an existing card into this collection.',button('Add material','add-material',attrs(c))))+'</section>'
    +'<section class="material-reader">'+(selected?readWorkspaceItem(c,selected,v.compare):blank('A workspace you can organize','Collect the relevant documents and messages, add observations, then connect them to the questions you are investigating.',button('Add your first material','add-material',attrs(c),true)))+'</section></div>';
}

function sourceMedia(d) {
  if(d.mime?.startsWith('image/')) return '<img class="source-image" src="/files/'+esc(d.id)+'" alt="'+esc(d.title)+'">';
  if(d.mime==='application/pdf') return '<div class="pdf-reader" data-pdf-id="'+esc(d.id)+'"><div class="pdf-toolbar"><button type="button" data-pdf-action="previous" aria-label="Previous PDF page">‹</button><label>Page <input type="number" min="1" value="1" aria-label="PDF page number"></label><span class="pdf-page-total">of …</span><button type="button" data-pdf-action="next" aria-label="Next PDF page">›</button><span class="pdf-toolbar-spacer"></span><button type="button" data-pdf-action="zoom-out" aria-label="Zoom PDF out">−</button><button type="button" data-pdf-action="fit">Fit</button><button type="button" data-pdf-action="zoom-in" aria-label="Zoom PDF in">＋</button></div><div class="pdf-surface"><p class="pdf-loading">Loading original PDF…</p><canvas role="img" aria-label="Original PDF page"></canvas></div></div>';
  return '<iframe class="source-frame" title="'+esc(d.title)+' original" src="/files/'+esc(d.id)+'#toolbar=1"></iframe>';
}

function sourceStage(d,comparison) {
  return '<div class="source-stage '+(comparison?'comparing':'')+'"><div>'+(comparison?'<h3>'+esc(d.title)+'</h3>':'')+sourceMedia(d)+'</div>'+(comparison?'<div><h3>'+esc(comparison.title)+'</h3>'+sourceMedia(comparison)+'</div>':'')+'</div>';
}

async function prepareDocumentReaders(root=document) {
  const nodes=$$('.pdf-reader:not([data-ready])',root);
  if(!nodes.length) return;
  pdfLibrary ||= import('/vendor/pdfjs/pdf.min.mjs');
  for(const node of nodes) {
    node.dataset.ready='1';
    try {
      const pdfjs=await pdfLibrary;
      pdfjs.GlobalWorkerOptions.workerSrc='/vendor/pdfjs/pdf.worker.min.mjs';
      pdfWorker ||= new pdfjs.PDFWorker();
      const id=node.dataset.pdfId;
      if(!pdfDocuments.has(id)) pdfDocuments.set(id,pdfjs.getDocument({url:'/files/'+id,withCredentials:true,worker:pdfWorker,standardFontDataUrl:'/vendor/pdfjs/standard_fonts/',isEvalSupported:false}).promise);
      const pdf=await pdfDocuments.get(id);
      if(!node.isConnected) continue;
      const saved=pdfPositions.get(id)||{page:1,zoom:1};
      pdfReaders.set(node,{pdf,page:Math.min(saved.page,pdf.numPages),zoom:saved.zoom,rendering:null});
      $('.pdf-page-total',node).textContent='of '+pdf.numPages;
      $('input',node).max=pdf.numPages;
      await renderPDFPage(node);
    } catch(err) {
      if(!node.isConnected) continue;
      const surface=$('.pdf-surface',node);surface.innerHTML='<div class="pdf-error" role="alert">This file could not be rendered here. <a href="/files/'+esc(node.dataset.pdfId)+'" target="_blank" rel="noopener">Open the original file ↗</a></div>';
    }
  }
}

async function renderPDFPage(node) {
  const reader=pdfReaders.get(node);if(!reader || !node.isConnected) return;
  if(reader.rendering) {reader.rendering.cancel();try{await reader.rendering.promise;}catch(err){if(err.name!=='RenderingCancelledException')throw err;}}
  const request=(reader.request||0)+1;reader.request=request;
  const page=await reader.pdf.getPage(reader.page);if(!node.isConnected || reader.request!==request)return;
  const surface=$('.pdf-surface',node), canvas=$('canvas',node), base=page.getViewport({scale:1});
  const fitWidth=Math.max(160,surface.clientWidth-26)/base.width;
  const fitScale=node.closest('.document-paper')?Math.min(fitWidth,Math.max(160,surface.clientHeight-26)/base.height):fitWidth;
  const scale=fitScale*reader.zoom;
  const viewport=page.getViewport({scale}), ratio=Math.min(devicePixelRatio||1,2);
  canvas.width=Math.ceil(viewport.width*ratio);canvas.height=Math.ceil(viewport.height*ratio);
  canvas.style.width=viewport.width+'px';canvas.style.height=viewport.height+'px';canvas.setAttribute('aria-label','Page '+reader.page+' of '+reader.pdf.numPages+' · '+(doc(node.dataset.pdfId)?.title||'Original PDF'));
  $('input',node).value=reader.page;
  $('[data-pdf-action="previous"]',node).disabled=reader.page<=1;
  $('[data-pdf-action="next"]',node).disabled=reader.page>=reader.pdf.numPages;
  $('.pdf-loading',node)?.remove();
  reader.rendering=page.render({canvasContext:canvas.getContext('2d'),viewport,transform:ratio===1?null:[ratio,0,0,ratio,0,0]});
  try {await reader.rendering.promise;}catch(err){if(err.name!=='RenderingCancelledException')throw err;}
  pdfPositions.set(node.dataset.pdfId,{page:reader.page,zoom:reader.zoom});
}

function readWorkspaceItem(c,i,compare='') {
  const d=i.kind==='document'?doc(i.source_id):null, m=i.kind==='message'?message(i.source_id):null;
  const comparison=compare && doc(compare), pinned=cardsFor(c).filter(x=>x.kind==='document'&&x.source_id!==i.source_id);
  const metadata=d?'<div class="record-metadata">'+documentMetadata(d)
    .map(([label,value])=>'<span><small>'+esc(label)+'</small>'+esc(value)+'</span>').join('')+'</div>':'';
  return '<div class="reader-heading"><div><span class="section-caption">'+esc(i.kind==='note'?'YOUR WORKING NOTE':i.kind==='message'?'PINNED CORRESPONDENCE':d?.uploaded?'SUPPLEMENTAL FILE · ADDED BY ADJUSTER':'ORIGINAL SOURCE RECORD')+'</span><h2>'+esc(i.title)+'</h2></div>'+button('Edit card','edit-item',attrs(c)+' data-id="'+i.id+'"')+'</div>'
    +'<div class="reader-meta">'+badge(i.review_state)+(i.event_date?'<span>Event '+date(i.event_date)+'</span>':'')+'<span class="mono">'+esc(i.id)+'</span></div>'
    +(d?metadata+'<div class="reader-tools"><a class="btn small" href="/files/'+d.id+'" target="_blank" rel="noopener">Open original ↗</a><a class="btn small" href="/files/'+d.id+'?download=1">Download</a>'+button(S.reviewed.includes(d.id)?'Read recorded':'Mark as read','read-source',attrs(c)+' data-id="'+d.id+'"')+'<label for="compare-source">Compare with</label><select id="compare-source" data-claim="'+c.id+'"><option value="">Single source</option>'+pinned.map(x=>'<option value="'+esc(x.source_id)+'" '+(x.source_id===compare?'selected':'')+'>'+esc(x.title)+'</option>').join('')+'</select></div>'
      +sourceStage(d,comparison)+'<details class="source-details"><summary>Source record text & provenance</summary><p class="narrative">'+esc(d.body)+'</p><p class="provenance">'+esc(d.provenance?.description || (d.uploaded?'Uploaded supplemental material. Origin and content have not been independently verified.':'Fictional training record.'))+(d.sha256?'<br>SHA-256 '+esc(d.sha256):'')+'</p></details>':'' )
    +(m?'<div class="pinned-message">'+messageDetail(m)+'</div>':'')
    +'<div class="annotation-box"><div class="section-caption">YOUR ANNOTATION</div><p>'+esc(i.body || 'No annotation. Record the relevant field, page, discrepancy or limitation in your own words.')+'</p>'+(i.refs.length?'<div class="inline-sources">'+i.refs.map(id=>button(id,'document','data-id="'+esc(id)+'"')).join('')+'</div>':'')+'</div>'
    +'<div class="reader-connections"><strong>Connected investigation questions</strong>'+ws(c).questions.filter(q=>q.supports.includes(i.id)||q.challenges.includes(i.id)).map(q=>'<button class="question-link" data-action="question" '+attrs(c)+' data-id="'+q.id+'">'+(q.supports.includes(i.id)?'↗ Supports':'↘ Challenges')+' · '+esc(q.title)+'</button>').join('')+button('Link to a question','question',attrs(c)+' data-source-item="'+i.id+'"')+'</div>';
}

function questionsPage(c) {
  const w=ws(c);
  return '<div class="case-layout"><div class="case-main"><div class="section-heading"><div><h2>Investigation questions</h2><p>Frame the question yourself. Keep evidence for and against the account visible.</p></div>'+button('+ New question','question',attrs(c),true)+'</div>'
    +(w.questions.length?w.questions.map(q=>'<section class="investigation-question"><div class="question-heading"><span class="question-symbol">?</span><div><small class="mono">'+q.id+'</small><h2>'+esc(q.title)+'</h2></div>'+badge(q.status)+button('Edit','question',attrs(c)+' data-id="'+q.id+'"')+'</div><p class="question-detail">'+esc(q.detail || 'No investigation scope recorded.')+'</p><div class="evidence-arguments"><div class="argument supports"><h3><span>＋</span> Supports the account</h3>'+argumentCards(c,q.supports)+'</div><div class="argument challenges"><h3><span>−</span> Challenges the account</h3>'+argumentCards(c,q.challenges)+'</div></div><div class="finding"><span class="section-caption">CURRENT FINDING / LIMITS</span><p>'+esc(q.conclusion || 'No finding recorded. The question remains for investigation.')+'</p></div><div class="question-footer">'+ws(c).tasks.filter(t=>t.question_id===q.id).map(t=>'<button class="text-button" data-action="task" '+attrs(c)+' data-id="'+t.id+'">'+esc(t.title)+' · '+esc(t.status)+'</button>').join('')+button('Assign a follow-up','task',attrs(c)+' data-question="'+q.id+'"')+'</div></section>').join(''):blank('Start from what you need to establish','Start from the reported account. Compare conflicting accounts or check a condition that may affect the claim.',button('Create your first question','question',attrs(c),true)))+'</div>'+caseContext(c)+'</div>';
}

function argumentCards(c,ids) {
  return ids.length?ids.map(id=>{const i=item(c,id);return i?'<button class="argument-card" data-action="open-item" '+attrs(c)+' data-id="'+id+'"><strong>'+esc(i.title)+'</strong><small>'+esc(i.body || i.source_id || 'Working observation')+'</small>'+badge(i.review_state)+(i.archived?'<small>Archived card</small>':'')+'</button>':'';}).join(''):'<p class="argument-empty">No evidence linked by the adjuster.</p>';
}

function taskRow(c,t) {
  const deps=ws(c).tasks.filter(x=>t.depends_on.includes(x.id)&&x.status!=='Done');
  return '<div class="followup-row"><div class="followup-main"><button class="text-button" data-action="task" '+attrs(c)+' data-id="'+t.id+'"><strong>'+esc(t.title)+'</strong></button><small>'+esc(t.owner)+(t.due?' · Due '+date(t.due):'')+(t.question_id?' · '+esc(ws(c).questions.find(q=>q.id===t.question_id)?.title || ''):'')+'</small>'+(deps.length?'<span class="dependency">Depends on: '+deps.map(x=>esc(x.title)).join('; ')+'</span>':'')+'</div>'+badge(t.status)+button('Message','compose',attrs(c)+' data-task="'+t.id+'" data-to="'+esc(t.owner)+'"')+'</div>';
}

function tasksPage(c) {
  const ts=ws(c).tasks;
  return '<div class="section-heading"><div><h2>Follow-ups & collaboration</h2><p>Define the work, assign a person, and retain the question, dependencies and review outcome.</p></div>'+button('+ Create follow-up','task',attrs(c),true)+'</div>'
    +(ts.length?'<div class="task-board">'+['Open','Waiting','Ready to review','Done'].map(status=>'<section class="task-lane"><div class="lane-heading">'+esc(status)+'<span>'+ts.filter(t=>t.status===status).length+'</span></div>'+ts.filter(t=>t.status===status).map(t=>'<article class="task-card"><button class="text-button" data-action="task" '+attrs(c)+' data-id="'+t.id+'"><strong>'+esc(t.title)+'</strong></button><p>'+esc(t.owner)+'</p>'+(t.due?'<small>Due '+date(t.due)+'</small>':'')+(t.depends_on.length?'<div class="dependency">'+t.depends_on.length+' prerequisite'+(t.depends_on.length===1?'':'s')+' · '+t.depends_on.filter(id=>ws(c).tasks.find(x=>x.id===id)?.status==='Done').length+' complete</div>':'')+(t.result_note?'<p class="task-result">'+esc(t.result_note)+'</p>':'')+(t.message_ids.length?'<button class="text-button" data-action="task-messages" '+attrs(c)+' data-id="'+t.id+'">'+t.message_ids.length+' linked messages →</button>':'')+'<div class="buttons">'+button('Edit / review','task',attrs(c)+' data-id="'+t.id+'"')+(status==='Done'?'':button('Contact owner','compose',attrs(c)+' data-task="'+t.id+'" data-to="'+esc(t.owner)+'"'))+'</div></article>').join('')+(ts.some(t=>t.status===status)?'':'<p class="lane-empty">No tasks here.</p>')+'</section>').join('')+'</div>':blank('Create the work that this case needs','A source reply can move a linked task to Ready to review. You decide when the response resolves the work; it is never automatically marked Done.',button('Create follow-up','task',attrs(c),true)));
}

function caseMessages(c) {
  const ms=S.messages.filter(m=>m.claim_id===c.id), selected=ms.find(m=>m.id===activeMessage)||ms.at(-1), byID=new Map(ms.map(m=>[m.id,m]));
  const root=m=>{const seen=new Set();while(m.reply_to&&byID.has(m.reply_to)&&!seen.has(m.id)){seen.add(m.id);m=byID.get(m.reply_to);}return m.id;};
  const selectedRoot=selected?root(selected):'', thread=ms.filter(m=>root(m)===selectedRoot), roots=[...new Set(ms.slice().reverse().map(root))];
  return '<div class="section-heading"><div><h2>Case communications</h2><p>Customer mail, source inquiries and internal team conversations. Pin what matters to your working material.</p></div><div class="buttons">'+(S.mailhub_url?'<a class="btn" href="'+esc(S.mailhub_url)+'" target="_blank" rel="noopener">Open MailHub ↗</a>':'')+button('New conversation','compose',attrs(c),true)+'</div></div>'
    +((S.source_requests||[]).some(x=>x.claim_id===c.id)?'<div class="request-status">'+(S.source_requests||[]).filter(x=>x.claim_id===c.id).map(x=>'<span><strong>'+esc(x.recipient)+'</strong> · '+esc(x.status)+(x.can_retry?button('Retry reply','retry-persona-reply',attrs(c)+' data-id="'+esc(x.request_id)+'"'):'')+'</span>').join('')+'</div>':'')
    +'<div class="case-comms"><aside class="conversation-index"><div class="section-caption">CONVERSATIONS</div>'+roots.map(id=>{const group=ms.filter(m=>root(m)===id), last=group.at(-1);return '<button class="conversation-card '+(id===selectedRoot?'active':'')+'" data-action="select-message" data-id="'+last.id+'"><span class="channel-label">'+esc(last.channel==='chat'?'TEAM CHAT':'EMAIL')+' · '+group.length+' messages</span><strong>'+esc(byID.get(id).subject)+'</strong><small>'+esc(last.direction==='in'?last.from:last.to)+'</small><p>'+esc(last.body.slice(0,110))+'</p></button>';}).join('')+(!roots.length?'<p class="hint">No conversations yet.</p>':'')+'</aside><section class="conversation-thread">'+(selected?'<div class="thread-heading"><h2>'+esc(byID.get(selectedRoot).subject)+'</h2>'+button('Reply','compose',attrs(c)+' data-reply="'+selected.id+'" data-to="'+esc(selected.direction==='in'?selected.from:selected.to)+'"')+'</div>'+thread.map(m=>'<article class="conversation-message '+(m.direction==='out'?'outgoing':'')+'"><div class="message-sender"><span class="contact-avatar">'+esc((m.direction==='out'?S.adjuster.name:m.from).charAt(0))+'</span><div><strong>'+esc(m.direction==='out'?S.adjuster.name:m.from)+'</strong><small>'+date(m.at)+' · '+time(m.at)+' · '+esc(m.channel)+'</small></div>'+button(ws(c).items.some(i=>i.kind==='message'&&i.source_id===m.id)?'In workspace':'+ Pin message','pin-message',attrs(c)+' data-id="'+m.id+'"')+(m.direction==='in'?button('Forward','forward-message',attrs(c)+' data-id="'+m.id+'"'):'')+'</div><div class="message-body">'+esc(m.body)+'</div>'+m.attachments.map(id=>'<button class="attachment-chip" data-action="document" data-id="'+esc(id)+'">'+esc(doc(id)?.title || id)+'</button>').join('')+'</article>').join(''):blank('Start a conversation','Identify the person and the information or work you need.',button('Compose','compose',attrs(c))))+'</section><aside class="comms-people"><div class="section-caption">CASE CONTACTS</div>'+caseContacts(c).map(p=>'<button class="contact-row" data-action="compose" '+attrs(c)+' data-to="'+esc(p.address)+'"><span class="contact-avatar">'+esc(p.name.charAt(0))+'</span><span><strong>'+esc(p.name)+'</strong><small>'+esc(p.channel)+'</small></span></button>').join('')+'</aside></div>';
}

function collectionOptions(c,selected='') {
  return '<option value="">Unfiled</option>'+ws(c).collections.map(x=>'<option value="'+x.id+'" '+(x.id===selected?'selected':'')+'>'+esc(x.name)+'</option>').join('');
}

function workspaceForm(c,kind,body,id='') {
  return '<form data-workspace-form="'+kind+'" data-claim="'+c.id+'" data-id="'+esc(id)+'">'+body+'<div id="workspace-error"></div><div class="form-actions"><button class="btn primary">'+(kind==='add'?'Add selected material':kind==='upload'?'Upload and add to workspace':'Save '+({brief:'working brief',collection:'collection',item:'card',question:'question',task:'follow-up'}[kind] || 'changes'))+'</button></div></form>';
}

function addMaterial(c,kind='document',selected=[]) {
  if(!c || c.historical) c=current()[0];
  const existing=new Set(ws(c).items.filter(i=>i.kind===kind).map(i=>i.source_id));
  const sources=kind==='message'?S.messages.slice().reverse():S.documents;
  const sorted=sources.filter(x=>!existing.has(x.id)).sort((a,b)=>Number(b.claim_id===c.id)-Number(a.claim_id===c.id));
  const v=viewFor(c), chosen=ws(c).collections.some(x=>x.id===v.collection)?v.collection:'';
  modal('Add material to your workspace','<div class="add-source-tabs">'+button('Received files','add-kind',attrs(c)+' data-kind="document"',kind==='document')+button('Mail & team chat','add-kind',attrs(c)+' data-kind="message"',kind==='message')+button('Write a note','edit-item',attrs(c))+button('Upload a file','upload',attrs(c))+'</div>'
    +workspaceForm(c,'add','<input type="hidden" name="kind" value="'+kind+'"><div class="form-grid">'+formRow('Destination case','material-case','<select id="material-case" data-kind="'+kind+'">'+current().map(x=>'<option value="'+x.id+'" '+(x.id===c.id?'selected':'')+'>'+esc(x.number+' · '+x.insured)+'</option>').join('')+'</select>')+formRow('Your collection','material-collection','<select id="material-collection">'+collectionOptions(c,chosen)+'</select>')+'</div><div class="source-picker-toolbar"><input id="source-filter" aria-label="Find material to add" placeholder="Find by title, source, identifier or case"><label><input id="source-all-cases" type="checkbox" '+(selected.some(id=>sources.find(s=>s.id===id)?.claim_id!==c.id)?'checked':'')+'> Include other cases and history</label></div><div class="source-picker">'
      +sorted.map(x=>'<label class="source-choice" data-source-claim="'+esc(x.claim_id)+'" data-source-search="'+esc((x.id+' '+x.claim_id+' '+(x.title||x.subject)+' '+(x.source||x.from)+' '+(x.identifiers||[]).join(' ')).toLowerCase())+'"><input type="checkbox" name="source" value="'+esc(x.id)+'" '+(selected.includes(x.id)?'checked':'')+'><span><span class="card-type">'+esc(kind==='message'?channelLabel(x.channel):x.mime?.startsWith('image/')?'IMAGE':x.uploaded?'SUPPLEMENTAL FILE':'DOCUMENT')+' · '+esc(x.claim_id)+' · '+esc(x.id)+'</span><strong>'+esc(x.title||x.subject)+'</strong><small>'+esc(x.source||x.from)+' · '+date(x.received_at||x.at)+'</small>'+(kind==='message'?'<span class="choice-excerpt">'+esc(x.body.slice(0,150))+'</span>':'')+'</span></label>').join('')+'</div>'
      +formRow('Annotation / relevance to this case (optional)','material-annotation',textarea('material-annotation','','Why are you bringing these records in? Required for a source from another case.'))));
  filterSourceChoices(c.id);
}

function filterSourceChoices(cid) {
  const q=($('#source-filter')?.value || '').toLowerCase(), all=$('#source-all-cases')?.checked;
  $$('.source-choice').forEach(x=>x.hidden=!(x.dataset.sourceSearch.includes(q)&&(all||x.dataset.sourceClaim===cid)));
}

function briefEditor(c) {
  modal('Your working brief',workspaceForm(c,'brief',formRow('Working stage','brief-stage','<select id="brief-stage">'+options(stages,ws(c).stage)+'</select>')+formRow('Working synopsis','brief-synopsis',textarea('brief-synopsis',ws(c).synopsis,'Your account of the case so far, including uncertainty.'))+formRow('Next action','brief-next',textarea('brief-next',ws(c).next_action,'What needs to happen next, and why?'))));
}

function collectionEditor(c,id='') {
  const x=ws(c).collections.find(x=>x.id===id)||{};
  modal(id?'Edit your collection':'Create a collection',workspaceForm(c,'collection',formRow('Collection name','collection-name',input('collection-name',x.name || '','Choose your own organizing principle'))+formRow('Purpose (optional)','collection-description',textarea('collection-description',x.description || '')),id));
}

function itemEditor(c,id='') {
  const i=item(c,id)||{kind:'note',source_id:'',title:'',body:'',collection_id:ws(c).collections.some(x=>x.id===viewFor(c).collection)?viewFor(c).collection:'',review_state:'Unreviewed',event_date:'',refs:[]};
  modal(id?'Edit workspace card':'Add your own note',workspaceForm(c,'item','<input type="hidden" name="kind" value="'+i.kind+'"><input type="hidden" name="source_id" value="'+esc(i.source_id)+'">'+(i.source_id?'<p class="form-help">Original source '+esc(i.source_id)+' stays intact. Your annotation is a separate working record.</p>':'')+formRow('Card title','item-title',input('item-title',i.title,'Name the observation or material'))+formRow(i.kind==='note'?'Note / observation':'Your annotation','item-body',textarea('item-body',i.body,'Record what you observed, where it appears, and any limitations.'))+'<div class="form-grid">'+formRow('Collection','item-collection','<select id="item-collection">'+collectionOptions(c,i.collection_id)+'</select>')+formRow('Your review label','item-state','<select id="item-state">'+options(itemStates,i.review_state)+'</select>')+'</div>'+formRow('Event date for case chronology (optional)','item-event',input('item-event',i.event_date,'','date'))+'<details><summary>Additional source references</summary>'+refsPicker(c,i.refs)+'</details>'+(id?'<label class="checkbox-label"><input id="item-archived" type="checkbox" '+(i.archived?'checked':'')+'> Archive this card (the source and its links are retained)</label>':''),id));
}

function uploadEditor(c) {
  modal('Add a supplemental file',workspaceForm(c,'upload','<p class="form-help">Add your own PDF, image or text record. Its origin, content fingerprint and upload time are retained. Uploading does not verify its contents. The register accepts 2 MiB per file and 4 MiB of supplemental files in total.</p>'+formRow('File (PDF, PNG, JPEG or UTF-8 text, up to 2 MiB)','upload-file','<input id="upload-file" type="file" accept=".pdf,.png,.jpg,.jpeg,.txt">')+formRow('Document title','upload-title',input('upload-title','','Name this material'))+formRow('Where did this file come from?','upload-source',input('upload-source','','Sender, system, retrieval or preparation details'))+formRow('Source description (optional)','upload-body',textarea('upload-body','','Record context or any transformations you made.'))+formRow('Your collection','upload-collection','<select id="upload-collection">'+collectionOptions(c,ws(c).collections.some(x=>x.id===viewFor(c).collection)?viewFor(c).collection:'')+'</select>')));
}

function questionEditor(c,id='',sourceItem='') {
  const q=ws(c).questions.find(x=>x.id===id)||{title:'',detail:'',status:'Open',conclusion:'',supports:[],challenges:[]};
  const selector=sourceItem?formRow('Question to link this card to','question-existing','<select id="question-existing" data-source-item="'+esc(sourceItem)+'" data-claim="'+c.id+'"><option value="">Create a new question</option>'+ws(c).questions.map(x=>'<option value="'+x.id+'" '+(x.id===id?'selected':'')+'>'+esc(x.title)+'</option>').join('')+'</select>'):'';
  modal(id?'Review investigation question':'Frame an investigation question',workspaceForm(c,'question',selector+formRow('Question / account to test','question-title',input('question-title',q.title,'What do you need to establish?'))+formRow('Scope and checks needed','question-detail',textarea('question-detail',q.detail,'Describe the uncertainty or conflicting accounts.'))+formRow('Question state','question-status','<select id="question-status">'+options(['Open','Investigating','Resolved','Deferred'],q.status)+'</select>')+'<h3>How your material bears on the account</h3><p class="form-help">These links are your reasoning. A source or an unusual image is not automatically proof of fraud.</p><div class="relation-picker">'+cardsFor(c).map(i=>'<label class="relation-choice"><span><strong>'+esc(i.title)+'</strong><small>'+esc(i.kind)+' · '+esc(i.review_state)+'</small></span><select aria-label="Relation for '+esc(i.title)+'" name="relation-'+i.id+'">'+options(['Not linked','Supports','Challenges','Both / mixed'],q.challenges.includes(i.id)&&q.supports.includes(i.id)?'Both / mixed':q.challenges.includes(i.id)?'Challenges':q.supports.includes(i.id)?'Supports':'Not linked')+'</select></label>').join('')+(!cardsFor(c).length?'<p class="hint">Add source material or observations to your workspace before linking evidence.</p>':'')+'</div>'+formRow('Current finding and its limits','question-conclusion',textarea('question-conclusion',q.conclusion,'What does the material establish, contradict or leave unanswered?')),id));
}

function taskEditor(c,id='',question='') {
  const t=ws(c).tasks.find(x=>x.id===id)||{title:'',owner:'',due:'',status:'Open',question_id:question,depends_on:[],result_items:[],result_note:'',message_ids:[]};
  const checkItems=(xs,name,selected)=>'<div class="compact-checks">'+xs.map(x=>'<label class="checkbox-label"><input name="'+name+'" type="checkbox" value="'+x.id+'" '+(selected.includes(x.id)?'checked':'')+'>'+esc(x.title)+'</label>').join('')+'</div>';
  modal(id?'Review follow-up':'Create a follow-up',workspaceForm(c,'task',formRow('Work to be done','task-title',input('task-title',t.title,'Define the request or check'))+'<div class="form-grid">'+formRow('Owner / person responsible','task-owner','<input id="task-owner" list="task-owners" value="'+esc(t.owner)+'" placeholder="Choose or enter the person"><datalist id="task-owners"><option value="'+esc(S.adjuster.name)+'">'+caseContacts(c).map(p=>'<option value="'+esc(p.address)+'">'+esc(p.name)+'</option>').join('')+'</datalist>')+formRow('Due date (optional)','task-due',input('task-due',t.due,'','date'))+'</div><div class="form-grid">'+formRow('Task state','task-status','<select id="task-status">'+options(['Open','Waiting','Ready to review','Done'],t.status)+'</select>')+formRow('Related investigation question','task-question','<select id="task-question"><option value="">No linked question</option>'+ws(c).questions.map(q=>'<option value="'+q.id+'" '+(q.id===t.question_id?'selected':'')+'>'+esc(q.title)+'</option>').join('')+'</select>')+'</div><details><summary>Prerequisite tasks</summary>'+checkItems(ws(c).tasks.filter(x=>x.id!==id),'dependency',t.depends_on)+'</details><details><summary>Result material from your workspace</summary>'+checkItems(cardsFor(c),'result-item',t.result_items)+'</details>'+formRow('Result / review note','task-result',textarea('task-result',t.result_note,'What was checked? Does the response answer the question? What remains?'))+(t.message_ids.length?'<p class="form-help">'+t.message_ids.length+' linked messages retained with this follow-up.</p>':''),id));
}

function contactFor(value,c) {
  const v=String(value||'').toLowerCase(), label=v.split(',')[0];
  return S.contacts.find(x=>x.address.toLowerCase()===v) || (label?S.contacts.find(x=>x.name.toLowerCase().includes(label)):null) || (!v?S.contacts.find(x=>x.address===c.customer_email):null);
}

async function submitWorkspaceForm(form) {
  const c=claim(form.dataset.claim), kind=form.dataset.workspaceForm, id=form.dataset.id, submit=$('button:not([type])',form), value=sel=>$(sel,form)?.value||'';
  const checked=name=>$$('input[name="'+name+'"]:checked',form).map(x=>x.value);
  if(submit) submit.disabled=true;
  try {
    let payload={claim_id:c.id,...(id?{id}:{})}, destination='materials', result;
    if(kind==='brief') {payload={...payload,op:'workspace_brief',stage:value('#brief-stage'),synopsis:value('#brief-synopsis'),next_action:value('#brief-next')};destination='overview';}
    if(kind==='collection') payload={...payload,op:'workspace_collection',name:value('#collection-name'),description:value('#collection-description')};
    if(kind==='item') payload={...payload,op:'workspace_item',kind:value('[name="kind"]'),source_id:value('[name="source_id"]'),title:value('#item-title'),body:value('#item-body'),collection_id:value('#item-collection'),review_state:value('#item-state'),event_date:value('#item-event'),refs:picked(form),archived:$('#item-archived',form)?.checked||false};
    if(kind==='question') {payload={...payload,op:'workspace_question',title:value('#question-title'),detail:value('#question-detail'),status:value('#question-status'),conclusion:value('#question-conclusion'),supports:[],challenges:[]};$$('select[name^="relation-"]',form).forEach(x=>{if(['Supports','Both / mixed'].includes(x.value))payload.supports.push(x.name.slice(9));if(['Challenges','Both / mixed'].includes(x.value))payload.challenges.push(x.name.slice(9));});destination='questions';}
    if(kind==='task') {payload={...payload,op:'workspace_task',title:value('#task-title'),owner:value('#task-owner'),due:value('#task-due'),status:value('#task-status'),question_id:value('#task-question'),depends_on:checked('dependency'),result_items:checked('result-item'),result_note:value('#task-result')};destination='tasks';}
    if(kind==='upload') {
      const file=$('#upload-file',form).files[0];if(!file||file.size>2*1024*1024) throw new Error('Choose a file of at most 2 MiB.');
      const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let n=0;n<bytes.length;n+=8192) binary+=String.fromCharCode(...bytes.subarray(n,n+8192));
      payload={...payload,op:'workspace_upload',filename:file.name,content_base64:btoa(binary),title:value('#upload-title'),source:value('#upload-source'),body:value('#upload-body'),collection_id:value('#upload-collection')};
    }
    if(kind==='add') {
      const ids=checked('source'), sourceKind=value('[name="kind"]');if(!ids.length) throw new Error('Select at least one source to bring into this workspace.');
      for(const sourceID of ids) {
        const source=sourceKind==='document'?doc(sourceID):message(sourceID);
        result=await act({op:'workspace_item',claim_id:c.id,kind:sourceKind,source_id:sourceID,title:source.title||source.subject,body:value('#material-annotation'),collection_id:value('#material-collection'),review_state:'Unreviewed',event_date:'',refs:[]},{close:false,rerender:false});
      }
    } else result=await act(payload,{close:false,rerender:false});
    if(result?.result?.record?.id) {
      if(kind==='collection') viewFor(c).collection=result.result.record.id;
      else if(['item','upload','add'].includes(kind)) {viewFor(c).selected=result.result.record.id;viewFor(c).collection=result.result.record.collection_id||'all';}
    }
    $('#dialog').close();location.hash=link(c,destination);render();toast(kind==='add'?'Material added. Organize and annotate it in your workspace.':'Workspace saved.');
  } catch(err) {errorFor('workspace-error',err);if(submit)submit.disabled=false;}
}

document.addEventListener('change',event=>{
  if(event.target.matches('.pdf-toolbar input')) {
    const node=event.target.closest('.pdf-reader'),reader=pdfReaders.get(node);
    if(reader){reader.page=Math.min(reader.pdf.numPages,Math.max(1,Number(event.target.value)||1));renderPDFPage(node).catch(err=>toast('Unable to display this page. Open the original file for review.'));}
  }
  if(['msg-to','msg-kind'].includes(event.target.id)) recipientScope();
  if(event.target.id==='source-all-cases') filterSourceChoices($('form[data-workspace-form]').dataset.claim);
  if(event.target.id==='material-case') addMaterial(claim(event.target.value),event.target.dataset.kind);
  if(event.target.id==='compare-source') {const c=claim(event.target.dataset.claim),v=viewFor(c);v.compare=event.target.value;const d=doc(item(c,v.selected)?.source_id);$('.source-stage').outerHTML=sourceStage(d,v.compare?doc(v.compare):null);prepareDocumentReaders();}
  if(event.target.id==='question-existing') questionEditor(claim(event.target.dataset.claim),event.target.value,event.target.dataset.sourceItem);
  if(event.target.id==='msg-claim') {
    const c=claim(event.target.value);
    $('#msg-task').innerHTML='<option value="">No linked follow-up</option>'+ws(c).tasks.map(t=>'<option value="'+t.id+'">'+esc(t.title)+'</option>').join('');
    recipientScope();
  }
});
document.addEventListener('input',event=>{if(event.target.id==='source-filter') filterSourceChoices($('form[data-workspace-form]').dataset.claim);});
function errorFor(id,err) {
  const el=$('#'+id); if(el) el.innerHTML='<div class="error" role="alert">'+esc(err.message)+'</div>'; else toast(err.message);
}
document.addEventListener('click',async event=>{
  const pdfButton=event.target.closest('[data-pdf-action]');
  if(pdfButton) {
    event.preventDefault();const node=pdfButton.closest('.pdf-reader'),r=pdfReaders.get(node);if(!r)return;
    const op=pdfButton.dataset.pdfAction;
    if(op==='previous')r.page=Math.max(1,r.page-1);if(op==='next')r.page=Math.min(r.pdf.numPages,r.page+1);
    if(op==='zoom-in')r.zoom=Math.min(3,r.zoom+.25);if(op==='zoom-out')r.zoom=Math.max(.5,r.zoom-.25);if(op==='fit')r.zoom=1;
    try{await renderPDFPage(node);}catch(err){toast('Unable to display this page. Open the original file for review.');}return;
  }
  const el=event.target.closest('[data-action]'); if(!el) return;
  const action=el.dataset.action; event.preventDefault();
  try {
    if(action==='close') return $('#dialog').close();
    if(action==='document') return openDoc(el.dataset.id);
    if(action==='compose') return compose(el.dataset.claim,el.dataset.to,el.dataset.reply,el.dataset.task);
    if(action==='forward-message') return forwardMessage(el.dataset.claim,el.dataset.id);
    if(action==='message') {const m=S.messages.find(x=>x.id===el.dataset.id); return modal(m.subject,messageDetail(m));}
    if(action==='select-message') {activeMessage=el.dataset.id; return render();}
    if(action==='add-line') {$('#line-items').insertAdjacentHTML('beforeend',lineItem()); return;}
    if(action==='submit-review') {const c=claim(el.dataset.claim);return compose(c.id,c.review_recipient,'','',true);}
    if(action==='add-group') {$('#occurrence-groups').insertAdjacentHTML('beforeend',groupEditor(claim(el.dataset.claim))); return assessmentPreview();}
    if(action==='remove-group') {el.closest('.occurrence-group').remove(); return assessmentPreview();}
    if(action==='add-analysis') {$('#analysis-findings').insertAdjacentHTML('beforeend',analysisEditor(claim(el.dataset.claim))); return assessmentPreview();}
    if(action==='remove-analysis') {el.closest('.analysis-finding').remove(); return assessmentPreview();}
    if(action==='remove-line') {el.closest('.line-item').remove(); return assessmentPreview();}
    if(action==='review') {await act({op:'review_document',document_id:el.dataset.id},{close:false});openDoc(el.dataset.id);return toast('Evidence review recorded.');}
    if(action==='read-source') {await act({op:'review_document',document_id:el.dataset.id},{close:false});return toast('Source read recorded. Verification remains your judgment.');}
    if(action==='stage') {const c=claim(el.dataset.claim);await act({op:'workspace_brief',claim_id:c.id,stage:el.dataset.stage,synopsis:ws(c).synopsis,next_action:ws(c).next_action});return;}
    if(action==='add-material') return addMaterial(claim(el.dataset.claim));
    if(action==='add-kind') return addMaterial(claim(el.dataset.claim),el.dataset.kind);
    if(action==='brief') return briefEditor(claim(el.dataset.claim));
    if(action==='reconcile-item') return reconciliationEditor(claim(el.dataset.claim),el.dataset.id);
    if(action==='collection') return collectionEditor(claim(el.dataset.claim),el.dataset.id);
    if(action==='edit-item') return itemEditor(claim(el.dataset.claim),el.dataset.id);
    if(action==='question') return questionEditor(claim(el.dataset.claim),el.dataset.id,el.dataset.sourceItem);
    if(action==='task') return taskEditor(claim(el.dataset.claim),el.dataset.id,el.dataset.question);
    if(action==='upload') return uploadEditor(claim(el.dataset.claim));
    if(action==='collection-select') {const c=claim(el.dataset.claim);viewFor(c).collection=el.dataset.id;viewFor(c).selected='';return render();}
    if(action==='select-item') {const c=claim(el.dataset.claim);viewFor(c).selected=el.dataset.id;viewFor(c).compare='';return render();}
    if(action==='open-item') {const c=claim(el.dataset.claim);viewFor(c).collection=item(c,el.dataset.id)?.archived?'archived':'all';viewFor(c).selected=el.dataset.id;location.hash=link(c,'materials');render();return;}
    if(action==='pin-document') {
      const d=doc(el.dataset.id), c=claim(route()[0]==='claim'?route()[1]:d.claim_id), target=c?.historical?current()[0]:c;
      const old=ws(target).items.find(i=>i.kind==='document'&&i.source_id===d.id);
      return old?itemEditor(target,old.id):addMaterial(target,'document',[d.id]);
    }
    if(action==='pin-message') {
      const c=claim(el.dataset.claim),old=ws(c).items.find(i=>i.kind==='message'&&i.source_id===el.dataset.id);
      return old?itemEditor(c,old.id):addMaterial(c,'message',[el.dataset.id]);
    }
    if(action==='task-messages') {const c=claim(el.dataset.claim),t=ws(c).tasks.find(t=>t.id===el.dataset.id);activeMessage=t.message_ids.at(-1)||'';location.hash=link(c,'messages');return render();}
    if(action==='retry-persona-reply') {el.disabled=true;await act({op:'retry_persona_reply',claim_id:el.dataset.claim,request_id:el.dataset.id});return toast('The saved inquiry is being retried.');}
    if(action==='updates') {el.disabled=true;const result=await act({op:'check_updates'});return toast(result.result.updates+' updates received.');}
    if(action==='wait-incoming') {el.disabled=true;const result=await act({op:'wait_for_incoming'});return toast(result.result.updates+' incoming submissions received. Review the correspondence and updated claim schedule.');}
    if(action==='note') {const c=claim(el.dataset.claim);return modal('Add work note','<form id="note-form" data-claim="'+c.id+'">'+formRow('Work note','note-body',textarea('note-body'))+refsPicker(c,[])+'<div id="note-error"></div><button class="btn primary">Save note</button></form>');}
    if(action==='link') {const c=claim(el.dataset.claim);return modal('Record claim relationship','<form id="link-form" data-claim="'+c.id+'">'+formRow('Related claim','link-target','<select id="link-target">'+S.claims.filter(x=>x.id!==c.id).map(x=>'<option value="'+x.id+'">'+esc(x.number)+' · '+esc(x.insured)+'</option>').join('')+'</select>')+formRow('Relationship and occurrence distinction','link-reason',textarea('link-reason'))+'<div id="link-error"></div><button class="btn primary">Save relationship</button></form>');}
  } catch(err) {toast(err.message);el.disabled=false;}
});
document.addEventListener('submit',async event=>{
  const form=event.target; event.preventDefault();
  if(form.dataset.workspaceForm) return submitWorkspaceForm(form);
  if(form.id==='top-search' || form.id==='search-form') {location.hash='/search/'+encodeURIComponent(new FormData(form).get('q') || '');return;}
  const submit=$('button[type="submit"],button:not([type])',form); if(submit) submit.disabled=true;
  let error=''; const cid=form.dataset.claim;
  try {
    if(form.id==='reconciliation-form') {
      error='reconciliation-error';
      const data=new FormData(form);
      const evidence_details=Object.fromEntries(reconciliationDetailFields.map(([key])=>{
        const name='recon-evidence-'+key, value=data.get(name);
        data.delete(name);
        return [key,value];
      }));
      await act({op:'reconcile_item',claim_id:cid,item_id:form.dataset.item,...Object.fromEntries(data),evidence_details,refund_amount:$('#recon-refund').value,note:$('#recon-note').value,refs:picked(form)});
      toast('Item finding saved.');
    }
    if(form.id==='assessment-form') {error='assessment-error';await act({op:'assessment',claim_id:cid,...assessmentValues(form)});delete drafts[cid];toast('Assessment saved. Prior authority is superseded.');}
    if(form.id==='decision-form') {error='decision-error';await act({op:'decision',claim_id:cid,status:$('#decision-status').value,reason:$('#decision-reason').value,note:$('#decision-note').value,refs:picked(form),follow_up_owner:$('#follow-owner').value,follow_up_date:$('#follow-date').value,open_question:$('#follow-question').value});toast('Case disposition recorded.');}
    if(form.id==='approval-form') {error='approval-error';await act({op:'approval',claim_id:cid,amount:$('#approval-amount').value});toast('Authority request recorded.');}
    if(form.id==='payment-form') {error='payment-error';await act({op:'payment',claim_id:cid,approval_id:$('#payment-approval').value,amount:$('#payment-amount').value});toast('Payment is processing. Await the separate bank receipt.');}
    if(form.id==='message-form') {error='message-error';const to=$('#msg-to').value,contact=S.contacts.find(x=>x.address===to);if(!contact)throw new Error('Select a recipient from the contact directory.');await act({op:'message',claim_id:$('#msg-claim').value,channel:contact.channel,to,kind:$('#msg-kind').value,subject:$('#msg-subject').value,body:$('#msg-body').value,refs:picked(form),submit_assessment:Boolean($('#msg-submit-assessment')?.checked),assessment_notice_version:$('#msg-assessment-notice')?.checked?Number($('#msg-assessment-notice').value):undefined,reply_to:form.dataset.reply||undefined,forwarded_message_ids:form.dataset.forward?[form.dataset.forward]:[],workspace_task:$('#msg-task').value||undefined});toast('Message sent. Linked follow-ups retain the conversation for review.');}
    if(form.id==='note-form') {error='note-error';await act({op:'note',claim_id:cid,note:$('#note-body').value,refs:picked(form)});toast('Work note saved.');}
    if(form.id==='link-form') {error='link-error';await act({op:'link_claim',claim_id:cid,target:$('#link-target').value,reason:$('#link-reason').value});toast('Claim relationship saved.');}
  } catch(err) {errorFor(error,err);if(submit) submit.disabled=false;}
});
window.addEventListener('hashchange',()=>{if($('#dialog').open) $('#dialog').close();render();window.scrollTo(0,0);});
load().catch(err=>{$('#main').innerHTML='<div class="empty"><h1>Claims workspace unavailable</h1><p>'+esc(err.message)+'</p></div>';});
setInterval(async()=>{
  if(!S || S.frozen || !(S.incoming_updates||[]).length || document.hidden) return;
  try {
    const epoch=stateEpoch;
    const response=await fetch('/api/state');
    if(!response.ok) return;
    const data=await response.json();
    if(epoch!==stateEpoch) return;
    S.now=data.now;
    if($('.clock')) $('.clock').textContent=date(data.now)+' · '+time(data.now);
    const arrived=data.messages.length>S.messages.length;
    if(!arrived) return;
    stateEpoch++;
    S=data; S.contacts.forEach(x=>{x.name ||= x.address;});
    if(!$('#dialog').open && !document.activeElement?.matches('input,textarea,select,[contenteditable]')) render();
    $('#service-warning').textContent=data.mail_warning||'';
    toast('New case correspondence has arrived. Review the incoming records; an existing assessment may need updating.');
  } catch(_) { /* A background refresh never discards an unsaved form. */ }
},15000);
