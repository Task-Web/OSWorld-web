/* Calendar week view, event editor, searchable attendee picker, and scheduling assistant. */
if(typeof ensureOutmailStyle==='function')ensureOutmailStyle();
else if(typeof document!=='undefined'&&!document.getElementById('outmail-web-style')){
 const link=document.createElement('link');
 link.id='outmail-web-style';
 link.rel='stylesheet';
 link.href='/static/outmail.css';
 document.head.appendChild(link);
}

function outmailLayoutDayEvents(evts,dayIso,hrs=11){
 const winStart=Date.parse(dayIso+'T08:00:00Z'),maxMin=hrs*60,winEnd=winStart+maxMin*60000,minVisualMin=30;
 const items=evts.filter(e=>Date.parse(e.start)<winEnd&&Date.parse(e.end)>winStart).map(e=>{
  const stMs=Math.max(winStart,Date.parse(e.start)),enMs=Math.min(winEnd,Date.parse(e.end));
  const sMin=Math.min(maxMin-30,Math.max(0,(stMs-winStart)/60000));
  const eMin=Math.min(maxMin,Math.max(sMin+6,(enMs-winStart)/60000));
  const occEnd=Math.min(maxMin,Math.max(eMin,sMin+minVisualMin));
  return {e,sMin,eMin,occEnd,col:0,cols:1};
 }).sort((a,b)=>a.sMin-b.sMin||(b.occEnd-b.sMin)-(a.occEnd-a.sMin));
 let cluster=[],clusterEnd=-1;
 const flush=()=>{
  if(!cluster.length)return;
  const ends=[];
  for(const it of cluster){
   let c=ends.findIndex(x=>x<=it.sMin);
   if(c<0){c=ends.length;ends.push(it.occEnd)}
   else ends[c]=it.occEnd;
   it.col=c;
  }
  const total=Math.max(1,ends.length);
  for(const it of cluster)it.cols=total;
  cluster=[];
 };
 for(const it of items){
  if(cluster.length&&it.sMin>=clusterEnd){flush();clusterEnd=-1}
  cluster.push(it);
  clusterEnd=Math.max(clusterEnd,it.occEnd);
 }
 flush();
 return items;
}

function calendarGrid(){
 const todayIso=S.clock.slice(0,10);
 const monday=new Date(todayIso+'T00:00:00Z');
 monday.setUTCDate(monday.getUTCDate()-((monday.getUTCDay()+6)%7)+calendarOffset*7);
 const days=Array.from({length:7},(_,i)=>{const d=new Date(monday);d.setUTCDate(d.getUTCDate()+i);return d});
 const pxHr=40,hrs=11,maxPx=hrs*pxHr;
 return `<div class="week-nav">${btn('Today','week-today')}${btn('‹ Previous','week-prev')}<strong>${days[0].toLocaleDateString('en-US',{month:'long',day:'numeric',timeZone:'UTC'})} – ${days[6].toLocaleDateString('en-US',{month:'long',day:'numeric',year:'numeric',timeZone:'UTC'})}</strong>${btn('Next ›','week-next')}</div><div class="calendar-week"><div class="hour-column"><div class="day-name">UTC</div>${Array.from({length:hrs},(_,i)=>`<div class="hour-label" style="height:${pxHr}px">${String(i+8).padStart(2,'0')}:00</div>`).join('')}</div>${days.map(d=>{
  const dayIso=d.toISOString().slice(0,10);
  const dow=d.getUTCDay();
  const cls=['calendar-day',dayIso===todayIso?'is-today':'',dow===0||dow===6?'is-weekend':''].filter(Boolean).join(' ');
  const dayEvts=outmailLayoutDayEvents(S.calendar.filter(e=>e.status!=='cancelled'&&match(e)),dayIso,hrs);
  const dayNum=d.toLocaleDateString('en-US',{day:'numeric',timeZone:'UTC'});
  const dayWk=d.toLocaleDateString('en-US',{weekday:'short',timeZone:'UTC'});
  return `<div class="${cls}"><div class="day-name"><span class="day-num">${esc(dayNum)}</span><span class="day-wk">${esc(dayWk)}</span></div><div class="day-slots" style="height:${maxPx}px;background-image:repeating-linear-gradient(transparent 0px,transparent ${pxHr-1}px,#ecebe9 ${pxHr-1}px,#ecebe9 ${pxHr}px)">${dayEvts.map(({e,sMin,eMin,col,cols})=>{
   const top=Math.floor(Math.min(maxPx-20,Math.max(0,sMin/60*pxHr))*10)/10;
   const h=Math.floor(Math.min(maxPx-top,Math.max(20,(eMin-sMin)/60*pxHr))*10)/10;
   const wPct=100/cols,lPct=col*wPct;
   const tone=/defense/i.test(e.title)?'ev-defense':/restricted/i.test(e.title)?'ev-restricted':/setup|clearance/i.test(e.title)?'ev-ops':'';
   return `<button class="week-event ${tone}" title="${esc(e.title+' · '+e.start.slice(11,16)+'–'+e.end.slice(11,16)+' · '+e.location)}" style="top:${top.toFixed(1)}px;height:${h.toFixed(1)}px;left:calc(${lPct.toFixed(2)}% + 1px);width:calc(${wPct.toFixed(2)}% - 2px);right:auto" data-action="event-details" data-id="${e.id}"><strong>${esc(e.title)}</strong>${h>=34&&cols<=3?`${esc(e.start.slice(11,16))}–${esc(e.end.slice(11,16))}`:''}${h>=54&&cols<=2?`<br>${esc(e.location)}`:''}</button>`;
  }).join('')}</div></div>`;
 }).join('')}</div>`;
}

function calendarPeoplePicker(fieldName='invitees'){
 const inputId=`people-search-${fieldName}`;
 return `<div class="people-picker-field" data-people-picker="${esc(fieldName)}"><div class="people-picker-label-row"><label class="people-picker-label" for="${esc(inputId)}">People</label><span class="people-picker-summary" data-people-summary></span></div><div class="people-picker"><div class="people-picker-chips" data-people-chips></div><div class="people-picker-search-wrap"><svg class="people-picker-search-icon" viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.8" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10.7 10.7L14 14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><input id="${esc(inputId)}" type="search" class="people-picker-search" placeholder="Search by name, email, or department" autocomplete="off" aria-label="Search people"><button type="button" class="people-picker-clear" data-people-clear hidden>Clear</button></div><div class="people-picker-list" role="listbox" aria-multiselectable="true" aria-label="Directory people" data-people-list></div><div class="people-picker-values" data-people-values></div></div></div>`;
}

function initCalendarPeoplePicker(root,initialIds=[],fieldName='invitees'){
 const box=root.querySelector(`[data-people-picker="${fieldName}"]`);
 if(!box)return;
 const deptMap=new Map((S.departments||[]).map(d=>[d.id,d.name]));
 const directory=S.users.filter(u=>u.id!==S.me.id).map(u=>{
  const deptName=deptMap.get(u.department)||u.department||'';
  return {
   ...u,
   deptName,
   haystack:[u.name,u.email,u.department,deptName].filter(Boolean).join(' ').toLocaleLowerCase()
  };
 });
 const selectedIds=new Set((initialIds||[]).filter(id=>directory.some(u=>u.id===id)));
 const chipsEl=box.querySelector('[data-people-chips]');
 const searchEl=box.querySelector('.people-picker-search');
 const clearEl=box.querySelector('[data-people-clear]');
 const listEl=box.querySelector('[data-people-list]');
 const valuesEl=box.querySelector('[data-people-values]');
 const summaryEl=box.querySelector('[data-people-summary]');
 const DEFAULT_LIMIT=24, SEARCH_LIMIT=50;

 function syncHiddenValues(){
  valuesEl.innerHTML=[...selectedIds].map(id=>`<input type="hidden" name="${esc(fieldName)}" value="${esc(id)}">`).join('');
 }

 function renderChips(){
  const chosen=directory.filter(u=>selectedIds.has(u.id));
  summaryEl.textContent=chosen.length?`${chosen.length} selected`:`${directory.length} in directory`;
  chipsEl.innerHTML=chosen.map(u=>`<span class="people-chip"><span class="people-chip-name">${esc(u.name)}</span><button type="button" data-remove-person="${esc(u.id)}" aria-label="Remove ${esc(u.name)}">×</button></span>`).join('');
 }

 function filteredUsers(){
  const raw=searchEl.value.trim().toLocaleLowerCase();
  const tokens=raw?raw.split(/\s+/).filter(Boolean):[];
  const matched=tokens.length?directory.filter(u=>tokens.every(t=>u.haystack.includes(t))):directory;
  if(tokens.length)return {raw,matched,shown:matched.slice(0,SEARCH_LIMIT)};
  const chosen=matched.filter(u=>selectedIds.has(u.id));
  const rest=matched.filter(u=>!selectedIds.has(u.id));
  return {raw,matched,shown:[...chosen,...rest.slice(0,Math.max(0,DEFAULT_LIMIT-chosen.length))]};
 }

 function renderList(){
  const {raw,matched,shown}=filteredUsers();
  clearEl.hidden=!raw;
  if(!shown.length){
   listEl.innerHTML=`<div class="people-picker-note">No matching people found for “${esc(searchEl.value.trim())}”.</div>`;
   return;
  }
  const rowsHtml=shown.map(u=>{
   const isSel=selectedIds.has(u.id);
   const label=u.deptName&&!u.name.includes(' — ')&&!u.name.toLocaleLowerCase().includes(u.deptName.toLocaleLowerCase())?u.name+' — '+u.deptName:u.name;
   return `<button type="button" class="people-option ${isSel?'selected':''}" role="option" aria-selected="${isSel?'true':'false'}" data-toggle-person="${esc(u.id)}"><span class="people-option-check" aria-hidden="true">${isSel?'✓':''}</span><span class="people-option-main"><span class="people-option-name">${esc(label)}</span><span class="people-option-meta">${esc(u.email)}</span></span></button>`;
  }).join('');
  const remaining=matched.length-shown.length;
  const note=remaining>0?`<div class="people-picker-note">Showing ${shown.length} of ${matched.length} people — type to search by name, email, or department.</div>`:'';
  listEl.innerHTML=rowsHtml+note;
 }

 function togglePerson(uid,restoreFocus=false){
  if(selectedIds.has(uid))selectedIds.delete(uid);
  else selectedIds.add(uid);
  syncHiddenValues();
  renderChips();
  renderList();
  if(restoreFocus){
   const btn=[...listEl.querySelectorAll('[data-toggle-person]')].find(el=>el.dataset.togglePerson===uid);
   if(btn)btn.focus({preventScroll:true});
  }
 }

 searchEl.oninput=()=>renderList();
 searchEl.onkeydown=e=>{
  if(e.key==='Enter')e.preventDefault();
 };
 clearEl.onclick=()=>{searchEl.value='';renderList();searchEl.focus()};
 chipsEl.onclick=e=>{
  const b=e.target.closest('[data-remove-person]');
  if(b)togglePerson(b.dataset.removePerson);
 };
 listEl.onclick=e=>{
  const b=e.target.closest('[data-toggle-person]');
  if(b)togglePerson(b.dataset.togglePerson,document.activeElement===b);
 };

 syncHiddenValues();
 renderChips();
 renderList();
}

function calendarEditor(id){
 const old=S.calendar.find(e=>e.id===id);
 modal(
  old?'Edit event':'New event',
  `<div class="event-form">${field('Add a title','title','text',old?.title||'')}${calendarPeoplePicker('invitees')}<div class="formgrid">${field('Start (UTC)','start','datetime-local',rawTime(old?.start)||S.clock.slice(0,10)+(directEntry()?'T10:00Z':'T10:00'))}${field('End (UTC)','end','datetime-local',rawTime(old?.end)||S.clock.slice(0,10)+(directEntry()?'T11:00Z':'T11:00'))}</div><label class="field">Location<input name="location" value="${esc(old?.location||'')}" placeholder="Add a location"></label><label class="field">Description<textarea name="body" placeholder="Add a description">${esc(old?.body||'')}</textarea></label>${links(old?.attachments||[])}<label class="field">Attachments${fileControl('files','multiple','📎 Attach files')}</label><button type="button" id="event-availability">Scheduling Assistant</button><div id="availability-result"></div></div>`,
  async(f,form)=>act(old?'calendar/action':'calendar/create',{
   ...(old?{id:old.id,version:old.version,action:'edit'}:{}),
   title:f.get('title'),
   attachments:[...(old?.attachments||[]),...await files(form)],
   start:inputTime(f.get('start')),
   end:inputTime(f.get('end')),
   location:f.get('location'),
   body:f.get('body'),
   invitees:f.getAll('invitees')
  }),
  old?'Send update':'Send'
 );
 const dialog=$('dialog');
 dialog.classList.add('outmail-event-dialog');
 dialog.querySelector('header').insertAdjacentHTML('beforeend','<button type="button" data-action="close" aria-label="Close">×</button>');
 initCalendarPeoplePicker(dialog,old?Object.keys(old.invitees||{}):[],'invitees');
 $('#event-availability').onclick=()=>availabilityInForm($('dialog form'),$('#availability-result'));
}

async function availabilityInForm(form,target){
 let f=new FormData(form),start=inputTime(f.get('start')),end=inputTime(f.get('end')),ids=[S.me.id,...f.getAll('invitees')];
 target.innerHTML='<p>Checking calendars…</p>';
 try{
  if(new Date(end)<=new Date(start))throw Error('End must be after start');
  const rows=await Promise.all([...new Set(ids)].map(async id=>({id,busy:await api('/api/freebusy?'+new URLSearchParams({user_id:id,start,end}))})));
  let a=new Date(start),b=new Date(end);
  if((b-a)>86400000)throw Error('Choose a single day to view availability');
  let slots=[];for(let t=+a;t<+b;t+=1800000)slots.push(t);
  target.innerHTML=`<p class="help-text">Availability only — private meeting details are not shown.</p><div class="availability-scroll">${table(['Attendee',...slots.map(t=>new Date(t).toISOString().slice(11,16))],rows.map(r=>`<tr><td>${esc(name(r.id))}</td>${slots.map(t=>{let match=r.busy.filter(v=>+new Date(v.start)<t+1800000&&+new Date(v.end)>t),state=match.some(v=>v.status==='busy')?'Busy':match.length?'Tentative':'Free';return `<td class="availability-${state.toLowerCase()}">${state}</td>`}).join('')}</tr>`))}</div>`;
 }catch(e){target.innerHTML=`<p class="error">${esc(e.message)}</p>`}
}

function schedulingAssistant(){
 modal('Scheduling Assistant',calendarPeoplePicker('invitees')+times()+'<button type="button" id="check-calendars">Check availability</button><div id="availability-result"></div>',async()=>{},'Close');
 const dialog=$('dialog');
 dialog.classList.add('outmail-event-dialog');
 initCalendarPeoplePicker(dialog,[],'invitees');
 $('#check-calendars').onclick=()=>availabilityInForm($('dialog form'),$('#availability-result'));
}
