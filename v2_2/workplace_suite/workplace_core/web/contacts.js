function showContacts(){
 modal('People','<label class="field">Search people<input id="directory-search" type="search" placeholder="Name, email or department" autocomplete="off"></label><div id="directory-results" class="directory-results"></div>',async()=>{},'Close');
 $('dialog').classList.add('people-dialog');
 const input=$('#directory-search'),results=$('#directory-results');
 const count=app==='spaces'?document.createElement('small'):null;
 if(count){
  count.className='directory-count';
  count.setAttribute('role','status');
  results.after(count);
 }
 const render=()=>{
  const term=input.value.trim().toLocaleLowerCase();
  const users=S.users.filter(u=>[u.name,u.email,u.department,S.departments.find(d=>d.id===u.department)?.name||''].some(v=>v.toLocaleLowerCase().includes(term)));
  if(count)count.textContent=users.length===1?'1 person':users.length+' people';
  results.innerHTML=`<table class="directory-table"><colgroup><col class="col-name"><col class="col-email"><col class="col-dept"><col class="col-actions"></colgroup><thead><tr><th>Name</th><th>Email</th><th>Department</th><th class="col-actions-head">Actions</th></tr></thead><tbody>${users.map(u=>`<tr><td class="dir-name">${esc(u.name)}</td><td class="dir-email">${esc(u.email)}</td><td class="dir-dept">${esc(S.departments.find(d=>d.id===u.department)?.name||u.department)}</td><td class="dir-actions">${u.id===S.me.id?'':`<div class="directory-actions"><button type="button" data-directory-mail="${esc(u.id)}">Email</button><button type="button" data-directory-chat="${esc(u.id)}">Chat</button></div>`}</td></tr>`).join('')||'<tr><td colspan="4">No matching people</td></tr>'}</tbody></table>`;
 };
 input.oninput=render;render();input.focus();
 results.onclick=async e=>{
  const button=e.target.closest('button');if(!button)return;
  const id=button.dataset.directoryMail||button.dataset.directoryChat;
  const user=S.users.find(u=>u.id===id);if(!user)return;
  if(button.dataset.directoryMail){$('dialog').close();compose(null,false,id);return;}
  button.disabled=true;
  try{
   const channel=await api('/api/action/chat/channel',{members:[id],name:user.name});
   $('dialog').close();app='chat';teamsView='chat';chatFilter='all';selected=channel.id;query='';history.pushState({},'', '/chat');await refresh();
  }catch(err){button.disabled=false;toast(err.message);}
 };
}
