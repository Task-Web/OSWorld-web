function bookingChangesPage(){
 const requests=S.change_requests.filter(p=>p.form==='booking-change-v1');
 return `<div class="pagehead"><h1>Reservation changes</h1><button data-bc-new>New change request</button></div><p>Prepare reservation and support changes, then send them to the people involved for confirmation.</p>${table(['Request','State','Confirmations','Actions'],requests.map(p=>`<tr><td>${esc(p.title)}<br><small>${esc(name(p.owner))}</small></td><td>${directEntry()&&p.status==='executed'?'Execution recorded':pill(p.status)} · revision ${p.revision}</td><td>${p.recipients.map(u=>`${esc(name(u))}: ${p.decisions[u]?.revision===p.revision?(p.decisions[u].choice==='agree'?'Agreed':'Declined'):'Pending'}`).join('<br>')}</td><td><button data-bc="view" data-id="${p.id}">Review details</button>${p.can_edit&&(['draft','submitted'].includes(p.status)||(directEntry()&&p.status==='executed'))?`<button data-bc="edit" data-id="${p.id}">Edit</button>`:''}${p.can_edit&&p.status==='draft'?`<button data-bc="submit" data-id="${p.id}">Submit for confirmation</button>`:''}${p.can_confirm&&p.status==='submitted'?`<button data-bc="confirm" data-id="${p.id}">Agree to this revision</button><button data-bc="reject" data-id="${p.id}">Decline</button>`:''}${p.can_execute?`<button data-bc="execute" data-id="${p.id}">Execute changes</button>`:''}${p.can_edit&&p.status==='submitted'?`<button data-bc="withdraw" data-id="${p.id}">Withdraw</button>`:''}</td></tr>`))}<h2>My equipment and support</h2>${table(['Resource','Reference','Controller','Current assignments'],S.resources.map(r=>`<tr><td>${esc(r.name)}</td><td>${esc(r.id)}</td><td>${esc(name(r.controller))}</td><td>${S.resource_assignments.filter(a=>a.resource===r.id&&a.status==='confirmed').map(a=>{const b=S.bookings.find(b=>b.id===a.booking);return `${esc(b?S.rooms.find(r=>r.id===b.room)?.name:'Shared reservation')} · ${esc(a.start.slice(0,16))} – ${esc(a.end.slice(0,16))}`}).join('<br>')}</td></tr>`))}`;
}
function bcSelect(label,name,values,empty='Select…'){
 return choose(label,name,[{id:'',name:empty},...values]);
}
function bcOptional(label,name,type='text',value='',placeholder=''){
 return `<label class="field">${label}<input name="${name}" type="${fieldType(type)}" value="${esc(fieldValue(type,value))}"${placeholder?` placeholder="${esc(placeholder)}"`:''}></label>`;
}
function bcRow(r={}){
 return `<fieldset class="bc-row"><legend>Reservation change</legend><div class="bc-grid">${bcSelect('Current organiser','current_owner',S.users)}${bcSelect('Current room','current_room',S.rooms)}${field('Current start (UTC)','current_start','datetime-local')}${field('Current end (UTC)','current_end','datetime-local')}${bcSelect('New organiser','owner',S.users,'Keep current organiser')}${bcSelect('New room','room',S.rooms)}${field('New start (UTC)','start','datetime-local')}${field('New end (UTC)','end','datetime-local')}${bcOptional('New attendee count (optional)','attendees','number','','Keep current count')}${bcOptional('New activity title (optional)','title')}</div><button type="button" data-bc-remove>Remove reservation row</button></fieldset>`;
}
function bcSupport(r={}){
 return `<fieldset class="bc-support"><legend>Equipment / support</legend><div class="bc-grid">${field('Resource ID','resource')}${bcSelect('Resource controller','controller',S.users)}${bcSelect('New beneficiary','owner',S.users)}${field('Destination reservation row number','booking_row','number')}${field('New support start (UTC)','start','datetime-local')}${field('New support end (UTC)','end','datetime-local')}${bcOptional('Existing reservation row number (blank: new assignment)','current_booking_row','number')}${bcSelect('Existing beneficiary','current_owner',S.users,'Only for replacement')}${bcOptional('Existing support start (UTC)','current_start','datetime-local')}${bcOptional('Existing support end (UTC)','current_end','datetime-local')}</div><button type="button" data-bc-remove>Remove support row</button></fieldset>`;
}
function bcAdd(kind,row={}){
 const target=$(kind==='row'?'#bc-rows':'#bc-support');target.insertAdjacentHTML('beforeend',kind==='row'?bcRow(row):bcSupport(row));
 const node=target.lastElementChild;
 for(const [key,value] of Object.entries(row)){
  const input=node.querySelector(`[name="${key}"]`);if(!input)continue;
  input.value=key.endsWith('row')?(value===''||value==null?'':Number(value)+1):key.includes('start')||key.includes('end')?rawTime(String(value)):value;
 }
 document.querySelectorAll('#bc-rows .bc-row legend').forEach((legend,i)=>legend.textContent='Reservation change '+(i+1));
}
function bcEditor(p=null){
 modal(p?'Edit change request':'New change request',`<p>Applicant: ${esc(name(p?.owner||S.me.id))}</p>${field('Request title','title','text',p?.title||'')}${field('Reason','reason','text',p?.reason||'')}${choose('Co-editors (optional)','editors',S.users.filter(u=>u.id!==(p?.owner||S.me.id)),true)}<h3>Reservation changes</h3><div id="bc-rows"></div><button type="button" data-bc-add="row">Add reservation change</button><h3>Equipment and support</h3><div id="bc-support"></div><button type="button" data-bc-add="support">Add equipment / support</button>`,async(f,form)=>{
  const parse=node=>{const result={};for(const input of node.querySelectorAll('input,select')){
   if(!input.value&&!directEntry())continue;
   result[input.name]=input.type==='datetime-local'?(directEntry()?inputTime(input.value):input.value+':00Z'):directEntry()?(input.name.endsWith('row')&&/^\d+$/.test(input.value)?Number(input.value)-1:input.value):[ 'attendees','booking_row','current_booking_row'].includes(input.name)?Number(input.value)-(input.name.endsWith('row')?1:0):input.value;
  }return result;};
  await act('booking_changes/'+(p?'revise':'create'),{title:f.get('title'),reason:f.get('reason'),editors:p&&p.owner!==S.me.id?p.editors:f.getAll('editors'),rows:[...form.querySelectorAll('.bc-row')].map(parse),support:[...form.querySelectorAll('.bc-support')].map(parse),...(p?{id:p.id,version:p.version}:{})});
 },'Save draft');
 $('dialog').classList.add('booking-change-dialog');
 for(const option of $('dialog [name=editors]').options)option.selected=(p?.editors||[]).includes(option.value);
 if(p&&p.owner!==S.me.id)$('dialog [name=editors]').disabled=true;
 (p?.rows||[{}]).forEach(r=>bcAdd('row',r));(p?.support||[]).forEach(r=>bcAdd('support',r));
}
function bcDetails(p){
 const room=id=>S.rooms.find(r=>r.id===id),time=t=>esc(t?.slice(0,16).replace('T',' '));
 return `<p>Applicant: ${esc(name(p.owner))} · Revision ${p.revision}</p><p>${esc(p.reason)}</p>${p.rows.map(r=>`<article class="bc-review-row"><h3>Reservation ${r.index+1}: ${esc(name(r.current_owner))}</h3><p>Current: ${esc(room(r.current_room)?.name)} · ${time(r.current_start)} – ${time(r.current_end)}</p><p>Proposed: <strong>${esc(room(r.room)?.name)}</strong> · ${time(r.start)} – ${time(r.end)}</p><p>New organiser: ${esc(name(r.owner))}${r.attendees?' · '+r.attendees+' attendees':''}</p><p>Destination: ${room(r.room)?.capacity} seats · ${esc(room(r.room)?.features.join(', '))}</p></article>`).join('')}<h3>Equipment / support</h3>${p.support.map(r=>`<p>${esc(r.resource)} · controller ${esc(name(r.controller))} · beneficiary ${esc(name(r.owner))} · reservation row ${r.booking_row+1} · ${time(r.start)} – ${time(r.end)}</p>`).join('')||'<p>No additional equipment changes listed.</p>'}<h3>Existing support affected</h3>${(p.retained_support||[]).map(r=>`<p>${esc(r.name)} · ${esc(S.rooms.find(x=>x.id===r.current_room)?.name)} → ${esc(S.rooms.find(x=>x.id===r.room)?.name)} · ${time(r.start)} – ${time(r.end)} · ${r.replaced?'Reassigned':'Continues with changed reservation'}</p>`).join('')||'<p>None.</p>'}<p>Agreement applies to this revision. Current reservations remain until all required parties agree and execution succeeds.</p>`;
}
function bcReview(p){
 if(p.status!=='submitted'||!p.can_confirm)return modal('Review: '+p.title,bcDetails(p),async()=>{},'Close');
 modal('Review: '+p.title,bcDetails(p),()=>act('booking_changes/confirm',{id:p.id,version:p.version}),'Agree to this revision');
 const decline=document.createElement('button');decline.type='button';decline.textContent='Decline';
 decline.onclick=async()=>{try{await act('booking_changes/reject',{id:p.id,version:p.version});$('dialog').close();}catch(err){toast(err.message)}};
 $('dialog footer').prepend(decline);
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b)return;
 try{
  if(b.hasAttribute('data-bc-new'))return bcEditor();
  if(b.dataset.bcAdd)return bcAdd(b.dataset.bcAdd);
  if(b.hasAttribute('data-bc-remove')){b.closest('fieldset').remove();document.querySelectorAll('#bc-rows .bc-row legend').forEach((n,i)=>n.textContent='Reservation change '+(i+1));return;}
  if(!b.dataset.bc)return;const p=S.change_requests.find(p=>p.id===b.dataset.id),op=b.dataset.bc;
  if(op==='edit')return bcEditor(p);
  if(op==='view')return bcReview(p);
  if(op==='submit')return modal('Send for confirmation',`<p>${esc(p.title)} · revision ${p.revision}</p><h3>People listed in this request</h3><p>${p.recipients.map(name).map(esc).join('<br>')}</p>`,()=>act('booking_changes/submit',{id:p.id,version:p.version}),'Submit and send');
  if(op==='confirm'||op==='reject')return modal(op==='confirm'?'Agree to this revision':'Decline this revision',bcDetails(p),()=>act('booking_changes/'+op,{id:p.id,version:p.version}),op==='confirm'?'Agree':'Decline');
  await act('booking_changes/'+op,{id:p.id,version:p.version});
 }catch(err){toast(err.message);}
});
