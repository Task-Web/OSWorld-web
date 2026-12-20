/* Mail reading/compose lifecycle. Draft writes are serialized; recipients are directory identities. */
function ensureOutmailStyle(){
 if(typeof document==='undefined'||document.getElementById('outmail-web-style'))return;
 const link=document.createElement('link');
 link.id='outmail-web-style';
 link.rel='stylesheet';
 link.href='/static/outmail.css';
 document.head.appendChild(link);
}
ensureOutmailStyle();
let mailFilter='all', draftQueue=Promise.resolve(), draftTimer;
// Reading and toolbar actions can overlap. Resolve the current record only after
// earlier mailbox mutations and their refresh have finished.
let mailUpdateQueue=Promise.resolve();
function updateMailInOrder(id,action){
 const pending=mailUpdateQueue.then(async()=>{
  const message=S.mail.find(m=>m.id===id);
  if(!message)throw Error('This message is no longer available');
  if(action==='read'&&message.read_by.includes(S.me.id))return;
  const result=await api('/api/action/mail/update',{id,version:message.version,action});
  await refresh();if(action!=='read')toast('Saved');return result;
 });
 mailUpdateQueue=pending.catch(()=>{});return pending;
}
function fmtMailTime(ts){if(!ts)return '';const d=ts.slice(0,10),t=ts.slice(11,16);return d===S?.clock?.slice(0,10)?t:d.slice(5)+' '+t}
function formatMailSender(raw){
 const text=String(raw??'');
 const idx=text.indexOf(' — ');
 if(idx>0)return `<span class="mail-sender-primary">${esc(text.slice(0,idx))}</span><span class="mail-sender-unit">${esc(text.slice(idx))}</span>`;
 return `<span class="mail-sender-primary">${esc(text)}</span>`;
}
function mailPage(){
 ensureOutmailStyle();
 const rows=S.mail.filter(m=>m.folders[S.me.id]===folder&&match(m)&&(mailFilter==='all'||mailFilter==='unread'&&!m.read_by.includes(S.me.id)||mailFilter==='flagged'&&m.flags.includes(S.me.id))).sort((a,b)=>(b.sequence||0)-(a.sequence||0));
 const m=rows.find(r=>r.id===selected);
 const actions=m?`${m.draft?btn('Edit draft','draft',m.id):btn('Reply','reply',m.id)+btn('Reply all','reply-all',m.id)+btn('Forward','forward',m.id)}${!m.draft?btn('Archive','archive',m.id):''}${btn('Delete','trash',m.id)}${btn(m.flags.includes(S.me.id)?'Remove flag':'Flag',m.flags.includes(S.me.id)?'unflag':'flag',m.id)}${folder==='trash'?btn('Restore','inbox',m.id):''}`:'';
 return `<div class="ribbon mail-toolbar">${btn('New mail','compose')}${actions}</div><div class="mail-layout"><section class="message-list"><div class="message-list-heading"><strong>${{inbox:'Inbox',sent:'Sent Items',drafts:'Drafts',archive:'Archive',trash:'Deleted Items'}[folder]}</strong><select id="mail-filter" aria-label="Filter messages">${['all','unread','flagged'].map(f=>`<option value="${f}" ${mailFilter===f?'selected':''}>${f[0].toUpperCase()+f.slice(1)}</option>`).join('')}</select></div>${rows.map(r=>{const senderLabel=folder==='sent'?r.to.map(name).join(', '):name(r.sender);return `<button class="mailitem ${r.read_by.includes(S.me.id)?'':'unread'} ${r.id===selected?'selected':''}" data-action="open-mail" data-id="${r.id}"><span class="sender-circle">${esc(initials(name(r.sender)))}</span><span class="mailitem-text"><span class="mailitem-head"><span class="mail-sender" title="${esc(senderLabel)}">${formatMailSender(senderLabel)}</span><small class="mail-time">${r.flags.includes(S.me.id)?'<span class="mail-flag" aria-label="Flagged">⚑</span>':''}${r.attachments.length?'<span class="mail-attach" aria-label="Has attachment">📎</span>':''}<span class="mail-time-text">${esc(fmtMailTime(r.sent_at))}</span></small></span><strong class="mail-subject">${r.draft?'<em>Draft </em>':''}${esc(r.subject||'(No subject)')}</strong><span class="mail-preview">${esc(r.body.split('\n').find(Boolean)||'')}</span></span></button>`}).join('')||'<div class="empty-state"><h3>You’re all caught up</h3><p>No messages in this view.</p></div>'}</section><article class="mailreader">${m?`<h2>${esc(m.subject||'(No subject)')}</h2>${S.mail.filter(x=>x.id===m.id||x.thread===m.thread&&!x.draft).sort((a,b)=>(a.sequence||0)-(b.sequence||0)).map(x=>`<section class="mail-card"><div class="mail-card-header"><span class="sender-circle">${esc(initials(name(x.sender)))}</span><div class="mail-card-meta"><div class="mail-card-top"><strong class="mail-card-sender">${esc(name(x.sender))}</strong><time class="mail-card-time">${esc(x.sent_at.replace('T',' ').slice(0,16))} UTC</time></div><small class="mail-card-email">${esc(S.users.find(u=>u.id===x.sender)?.email||'notifications@northstar.example')}</small><small class="mail-card-recipients">To: ${esc(x.to.map(name).join('; '))}${x.cc.length?' · Cc: '+esc(x.cc.map(name).join('; ')):''}</small>${x.sender===S.me.id&&x.bcc?.length?`<small class="mail-card-recipients">Bcc: ${esc(x.bcc.map(name).join('; '))}</small>`:''}</div></div>${links(x.attachments)}<div class="mailbody">${esc(x.body)}</div>${S.change_requests.some(p=>p.id===x.object_id&&p.form==='booking-change-v1')?`<p><a href="/coordination?request=${encodeURIComponent(x.object_id)}">Review reservation change</a></p>`:''}${x.draft?'':`<div class="mail-reply-actions">${btn('Reply','reply',x.id)}${btn('Reply all','reply-all',x.id)}${btn('Forward','forward',x.id)}</div>`}</section>`).join('')}`:'<div class="empty-state"><div class="empty-envelope">✉</div><h2>Select an item to read</h2><p>Nothing is selected</p></div>'}</article></div>`;
}
function compose(id,mode=false,recipient=null){
 const old=S.mail.find(m=>m.id===id),editing=mode===true||mode==='draft',forward=mode==='forward',all=mode==='reply-all';
 let draft=editing?old:null,recipients={to:editing?[...old.to]:old&&!forward?[...(old.sender===S.me.id?old.to:[old.sender])]:[],cc:editing?[...old.cc]:all?[...new Set([...old.to,...old.cc])].filter(u=>u!==S.me.id&&u!==old.sender):[],bcc:editing?[...(old.bcc||[])]:[]};
 if(recipient&&S.users.some(u=>u.id===recipient))recipients.to=[recipient];
 let attachments=editing||forward?[...(old?.attachments||[])]:[],closed=false,uploading=false,revision=0,persisted=-1;
 const quote=old&&!editing?`\n\n________________________________\nFrom: ${name(old.sender)}\nSent: ${old.sent_at}\nTo: ${old.to.map(name).join('; ')}\nSubject: ${old.subject}\n\n${old.body}`:'';
 const subject=editing?old.subject:old?(forward?'Fw: ':/^re:/i.test(old.subject)?'':'Re: ')+old.subject:'';
 const dialog=$('dialog');dialog.className='compose-dialog';dialog.innerHTML=`<form id="mail-compose"><header><h2>${editing?'Edit draft':forward?'Forward':old?'Reply':'New message'}</h2><button type="button" id="compose-close" aria-label="Save and close">×</button></header><section><div class="compose-from">From: ${esc(S.me.name)} &lt;${esc(S.me.email)}&gt;</div>${['to','cc','bcc'].map(k=>`<div class="recipient-line"><label for="recipient-${k}">${{to:'To',cc:'Cc',bcc:'Bcc'}[k]}</label><div class="recipient-control" data-field="${k}"><span class="chips"></span><input id="recipient-${k}" name="${k}" list="directory-options" placeholder="Add a name or email address" autocomplete="off"></div></div>`).join('')}<datalist id="directory-options">${S.users.map(u=>`<option value="${esc(u.email)}">${esc(u.name)}</option>`).join('')}</datalist><label class="compose-subject"><span>Subject</span><input name="subject" value="${esc(subject)}" placeholder="Add a subject"></label><div id="compose-attachments"></div><textarea name="body" aria-label="Message" placeholder="Type your message">${esc(editing?old.body:quote)}</textarea><p class="error" role="alert"></p></section><footer><button type="submit" class="primary">Send</button><button type="button" id="draft-save">Save draft</button><label class="attach-control file-picker"><span class="file-picker-btn">📎 Attach file</span><span class="file-picker-name">No file selected</span><input type="file" name="files" multiple></label><button type="button" id="draft-discard">Discard</button><span id="draft-status" role="status"></span></footer></form>`;
 dialog.showModal();const form=dialog.querySelector('form');const error=dialog.querySelector('.error'),status=dialog.querySelector('#draft-status');
 function chips(){for(const k of ['to','cc','bcc']){const target=dialog.querySelector(`[data-field=${k}] .chips`);target.innerHTML=recipients[k].map(u=>`<span class="recipient-chip">${esc(name(u))}<button type="button" aria-label="Remove ${esc(name(u))}" data-remove="${esc(u)}">×</button></span>`).join('');target.querySelectorAll('button').forEach(b=>b.onclick=()=>{recipients[k]=recipients[k].filter(u=>u!==b.dataset.remove);chips();changed()})}}
 function resolve(k){const input=form.elements[k],text=input.value.trim();if(!text)return true;const u=S.users.find(u=>[u.email,u.name,u.id].some(v=>v.toLowerCase()===text.toLowerCase()));if(!u){error.textContent=`We couldn't find “${text}” in the company directory.`;return false}if(!recipients[k].includes(u.id))recipients[k].push(u.id);input.value='';error.textContent='';chips();changed();return true}
 function showAttachments(){dialog.querySelector('#compose-attachments').innerHTML=attachments.map(a=>`<span class="attachment">${esc(S.files.find(f=>f.id===a)?.name||'Attachment')} <button type="button" data-remove-file="${a}" aria-label="Remove attachment">×</button></span>`).join('');dialog.querySelectorAll('[data-remove-file]').forEach(b=>b.onclick=()=>{attachments=attachments.filter(a=>a!==b.dataset.removeFile);showAttachments();changed()})}
 function payload(isDraft){return {...recipients,subject:form.elements.subject.value,body:form.elements.body.value,attachments:[...attachments],draft:isDraft,...(draft?{id:draft.id,version:draft.version}:old&&!forward&&!editing?{reply_to:old.id}:{})}}
 function save(isDraft=true){const change=revision;const task=async()=>{if(closed)return;if(uploading)throw Error('Wait for attachment upload to finish');if(isDraft&&change===persisted)return;status.textContent='Saving…';const result=await api('/api/action/mail/send',payload(isDraft));draft=result;persisted=change;status.textContent=isDraft?'Saved to Drafts':'Sent';return result};const pending=draftQueue.then(task);draftQueue=pending.catch(()=>{});return pending}
 function changed(){revision++;status.textContent='Unsaved changes';clearTimeout(draftTimer);draftTimer=setTimeout(()=>{save(true).catch(e=>{error.textContent=e.message;status.textContent='Not saved'})},1000)}
 async function finish(){clearTimeout(draftTimer);if(['to','cc','bcc'].some(k=>!resolve(k)))return;try{if(revision||editing){await save(true)}closed=true;dialog.close();dialog.className='';await refresh()}catch(e){error.textContent=e.message}}
 chips();showAttachments();for(const k of ['to','cc','bcc']){form.elements[k].onkeydown=e=>{if(e.key==='Enter'||e.key===';'||e.key===','){e.preventDefault();resolve(k)}};form.elements[k].onchange=()=>resolve(k)}
 form.elements.subject.oninput=changed;form.elements.body.oninput=changed;
 form.elements.files.onchange=async()=>{uploading=true;error.textContent='';clearTimeout(draftTimer);try{attachments.push(...await files(form));await refresh(false);showAttachments();form.elements.files.value='';const lbl=form.elements.files.closest('.file-picker')?.querySelector('.file-picker-name');if(lbl)lbl.textContent='No file selected';uploading=false;changed()}catch(e){error.textContent=e.message;uploading=false}};
 form.onsubmit=async e=>{e.preventDefault();clearTimeout(draftTimer);if(['to','cc','bcc'].some(k=>!resolve(k)))return;clearTimeout(draftTimer);let b=form.querySelector('[type=submit]');b.disabled=true;try{await save(false);closed=true;dialog.close();dialog.className='';await refresh();toast('Message sent')}catch(e){error.textContent=e.message}finally{b.disabled=false}};
 dialog.querySelector('#draft-save').onclick=async()=>{if(['to','cc','bcc'].some(k=>!resolve(k)))return;clearTimeout(draftTimer);try{await save(true)}catch(e){error.textContent=e.message}};
 dialog.querySelector('#compose-close').onclick=finish;dialog.oncancel=e=>{e.preventDefault();finish()};
 dialog.querySelector('#draft-discard').onclick=async()=>{clearTimeout(draftTimer);try{await draftQueue;if(draft)await api('/api/action/mail/update',{id:draft.id,version:draft.version,action:'trash'});closed=true;dialog.close();dialog.className='';await refresh()}catch(e){error.textContent=e.message}};
 form.elements.body.focus();if(old&&!editing)changed();
}
document.addEventListener('change',e=>{if(e.target.id==='mail-filter'){mailFilter=e.target.value;draw()}});
