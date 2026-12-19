function driveManaged(item){
  const seen=new Set();
  while(item&&!seen.has(item.id)){
    seen.add(item.id);
    if(item.team_channel||item.calendar_event)return true;
    item=S.drive.find(i=>i.id===item.parent);
  }
  return false;
}

function driveCanWrite(item){
  if(item.owner===S.me.id)return true;
  const visited=new Set();
  while(item&&!visited.has(item.id)){
    visited.add(item.id);
    if(item.team_channel&&S.channels.some(c=>c.id===item.team_channel&&c.members.includes(S.me.id)))return true;
    if(item.calendar_event)return item.owner===S.me.id;
    if(item.shared?.[S.me.id]==='edit')return true;
    item=S.drive.find(i=>i.id===item.parent);
  }
  return false;
}

let driveTab='mine',driveParent=null,drivePerson='';

const DRIVE_TAB_LABELS={
  mine:'My files',
  shared:'Shared',
  favorites:'Favorites',
  people:'People',
  meetings:'Meetings',
  media:'Media',
  trash:'Recycle bin'
};

const DRIVE_SEARCH_PLACEHOLDER='Search OneDrive files';

function isDriveActive(){
  return typeof app!=='undefined'&&app==='chat'&&typeof teamsView!=='undefined'&&teamsView==='files';
}

function syncDriveChrome(){
  const input=document.querySelector('.global-search');
  if(!input)return;
  if(isDriveActive()){
    input.placeholder=DRIVE_SEARCH_PLACEHOLDER;
    input.setAttribute('aria-label',DRIVE_SEARCH_PLACEHOLDER);
  }else if(input.placeholder===DRIVE_SEARCH_PLACEHOLDER&&typeof names!=='undefined'&&typeof app!=='undefined'){
    input.placeholder='Search '+(names[app]||'');
    input.setAttribute('aria-label','Search');
  }
}

function ensureDriveStyles(){
  if(typeof document==='undefined'||document.getElementById('onedrive-styles'))return;
  const style=document.createElement('style');
  style.id='onedrive-styles';
  style.textContent=[
    '.chat:has(.drive-page)>.workspace>.sidebar{width:224px;padding:18px 12px;display:flex;flex-direction:column}',
    '.chat:has(.drive-page) .sidebar h4{padding:0;margin:22px 12px 8px;font-size:12px;font-weight:600;color:#605e5c}',
    '.drive-title{padding:0 12px;margin:0 0 12px;font-size:20px;font-weight:600;color:#242424}',
    '.chat:has(.drive-page)>.workspace>.sidebar .workspace-date{margin-top:auto;padding-top:14px;border-top:1px solid #e1dfdd}',
    '.drive-page{padding:24px 28px 96px;overflow:auto;height:100%;background:#fff}',
    '.drive-page header{display:flex;align-items:center;gap:12px;padding-bottom:16px;margin-bottom:16px;border-bottom:1px solid #edebe9;flex-wrap:wrap}',
    '.drive-heading{margin-right:auto;min-width:0}',
    '.drive-page header h2{margin:0;font-size:22px;font-weight:600;color:#242424;line-height:1.25}',
    '.drive-count{margin:4px 0 0;font-size:12.5px;color:#605e5c}',
    '.drive-toolbar{display:flex;align-items:center;gap:8px;flex-shrink:0}',
    '.drive-toolbar button[data-drive-new]{background:#fff;color:#242424;border-color:#d1d1d1;font-weight:500}',
    '.drive-toolbar button[data-drive-new]:hover{background:#f5f5f5}',
    '.drive-toolbar button[data-drive-upload]{background:#0f6cbd;color:#fff;border-color:#0f6cbd;font-weight:500}',
    '.drive-toolbar button[data-drive-upload]:hover{background:#115ea3;border-color:#115ea3}',
    '.drive-subbar{display:flex;align-items:center;gap:12px;margin-bottom:14px;flex-wrap:wrap}',
    '.drive-breadcrumb{display:flex;align-items:center;gap:6px;font-size:13px;color:#605e5c;min-width:0;flex-wrap:wrap}',
    '.drive-breadcrumb button{border:0;background:transparent;padding:2px 4px;margin:0;color:#0f6cbd;font-size:13px}',
    '.drive-breadcrumb button:hover{background:#eff6fc;text-decoration:underline}',
    '.drive-breadcrumb strong{color:#242424;font-weight:600}',
    '.drive-filter-bar{display:inline-flex;align-items:center;gap:8px;font-size:13px;color:#424242}',
    '.drive-filter-bar select{padding:6px 10px;border:1px solid #d1d1d1;border-radius:4px;background:#fff;color:#242424}',
    '.drive-table-wrap{width:100%;overflow:visible}',
    '.drive-page table.drive-table{width:100%;min-width:0;table-layout:fixed;border-collapse:collapse}',
    '.drive-table col.drive-col-name{width:auto}',
    '.drive-table col.drive-col-modified{width:142px}',
    '.drive-table col.drive-col-owner{width:27%}',
    '.drive-table col.drive-col-actions{width:176px}',
    '.drive-table th{background:#fff;font-size:12px;font-weight:600;color:#605e5c;padding:10px 12px;border-bottom:1px solid #e1dfdd;white-space:nowrap}',
    '.drive-table th.drive-col-actions-head{text-align:right}',
    '.drive-table td{padding:11px 12px;border-bottom:1px solid #f0eeec;vertical-align:middle;font-size:13.5px;color:#242424}',
    '.drive-table tbody tr:hover{background:#f5f8fc}',
    '.drive-table tbody tr:last-child td{border-bottom:1px solid #f0eeec}',
    '.drive-name-cell{min-width:0}',
    '.drive-page td .drive-name-btn,.drive-page td .drive-name-link{display:inline-flex;align-items:center;gap:10px;max-width:100%;min-width:0;border:0;background:transparent;padding:2px 0;margin:0;font-size:13.5px;font-weight:500;color:#242424;text-align:left;text-decoration:none;cursor:pointer;line-height:1.35}',
    '.drive-page td .drive-name-btn:hover,.drive-page td .drive-name-link:hover{color:#0f6cbd;text-decoration:underline;background:transparent}',
    '.drive-name-text{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}',
    '.drive-item-icon{width:20px;height:20px;flex-shrink:0;display:block}',
    '.drive-fav-star{color:#d97706;font-size:12px;flex-shrink:0;line-height:1}',
    '.drive-modified-cell{white-space:nowrap;color:#605e5c;font-size:12.5px;font-variant-numeric:tabular-nums}',
    '.drive-owner-cell{min-width:0}',
    '.drive-owner-text{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#424242;font-size:13px}',
    '.drive-actions-cell{text-align:right;white-space:nowrap}',
    '.drive-actions{display:inline-flex;align-items:center;justify-content:flex-end;gap:6px;max-width:100%}',
    '.drive-page td .drive-action-btn{display:inline-flex;align-items:center;justify-content:center;padding:4px 9px;margin:0;font-size:12px;line-height:1.35;border:1px solid #d1d1d1;border-radius:4px;background:#fff;color:#242424;text-decoration:none;cursor:pointer;white-space:nowrap}',
    '.drive-page td .drive-action-btn:hover{background:#f3f2f1;border-color:#c8c6c4;text-decoration:none;color:#242424}',
    '.drive-row-menu{position:relative;display:inline-block;text-align:left}',
    '.drive-row-menu>summary{list-style:none;display:inline-flex;align-items:center;justify-content:center;width:28px;height:26px;border:1px solid transparent;border-radius:4px;cursor:pointer;color:#424242;font-size:12px;letter-spacing:1px;user-select:none}',
    '.drive-row-menu>summary::-webkit-details-marker{display:none}',
    '.drive-row-menu>summary:hover,.drive-row-menu[open]>summary{background:#edebe9;border-color:#d1d1d1}',
    '.drive-row-menu-list{position:absolute;right:0;top:calc(100% + 4px);min-width:176px;background:#fff;border:1px solid #e1dfdd;border-radius:6px;box-shadow:0 6px 20px rgba(15,23,42,.14);padding:5px;z-index:30;display:flex;flex-direction:column;gap:2px}',
    '.drive-table tbody tr:nth-last-child(-n+2):not(:nth-child(-n+2)) .drive-row-menu-list{top:auto;bottom:calc(100% + 4px)}',
    '.drive-page td .drive-row-menu-list button,.drive-page td .drive-row-menu-list a{display:block;width:100%;text-align:left;padding:7px 10px;border:0;border-radius:4px;background:transparent;color:#242424;font-size:12.5px;text-decoration:none;cursor:pointer;margin:0;white-space:nowrap}',
    '.drive-page td .drive-row-menu-list button:hover,.drive-page td .drive-row-menu-list a:hover{background:#f3f2f1;text-decoration:none}',
    '.drive-page td .drive-row-menu-list button[data-drive-operation="delete"]{color:#a4262c}',
    '.drive-page td .drive-row-menu-list button[data-drive-operation="delete"]:hover{background:#fde7e9}',
    '.drive-page:has(>.drive-empty){display:flex;flex-direction:column}',
    '#app.chat:has(.drive-page) + dialog .field :is(input,select):focus{outline:2px solid #0f6cbd;outline-offset:1px}',
    '.drive-empty{max-width:480px;margin:auto;padding:32px 24px;text-align:center;color:#605e5c}',
    '.drive-empty-icon{width:56px;height:56px;margin:0 auto 16px;border-radius:14px;background:#eff6fc;color:#0f6cbd;display:flex;align-items:center;justify-content:center}',
    '.drive-empty-icon.tone-meetings{background:#f1f0fa;color:#5b5fc7}',
    '.drive-empty-icon.tone-trash{background:#f3f2f1;color:#605e5c}',
    '.drive-empty-icon svg{width:28px;height:28px;display:block}',
    '.drive-empty h3{margin:0 0 8px;font-size:17px;font-weight:600;color:#242424}',
    '.drive-empty p{margin:0;font-size:13.5px;line-height:1.55;color:#605e5c}',
    '.drive-empty-actions{margin-top:18px;display:flex;justify-content:center;gap:10px}',
    '@media(max-width:1080px){.chat:has(.drive-page)>.workspace>.sidebar{width:184px;padding:16px 10px}.drive-page{padding:20px 18px 96px}.drive-table th,.drive-table td{padding:10px 8px}.drive-table col.drive-col-modified{width:114px}.drive-table col.drive-col-owner{width:23%}.drive-table col.drive-col-actions{width:124px}.drive-modified-cell{font-size:12px}.drive-owner-text{font-size:12.5px}.drive-actions{gap:4px}.drive-page td .drive-action-btn{padding:3px 7px;font-size:11.5px}.drive-row-menu>summary{width:24px;height:24px}}'
  ].join('');
  document.head.append(style);
}

function driveSidebar(){
  const quick=S.drive.filter(i=>i.team_channel&&driveAlive(i));
  return `<h2 class="drive-title">OneDrive</h2>${[['mine','My files'],['shared','Shared'],['favorites','Favorites'],['people','People'],['meetings','Meetings'],['media','Media'],['trash','Recycle bin']].map(([id,label])=>`<button class="navitem ${driveTab===id?'active':''}" data-drive-tab="${id}">${label}</button>`).join('')}${quick.length?'<h4>Quick access</h4>'+quick.map(i=>`<button class="navitem" data-drive-open="${i.id}">${esc(i.name)}</button>`).join(''):''}`;
}

function driveAlive(item){
  const visited=new Set();
  while(item){
    if(item.deleted||visited.has(item.id))return false;
    visited.add(item.id);
    item=S.drive.find(i=>i.id===item.parent);
  }
  return true;
}

function driveItemIcon(item){
  if(item.type==='folder'){
    return '<svg class="drive-item-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M2.5 5.2A1.7 1.7 0 0 1 4.2 3.5h3.55c.46 0 .9.19 1.22.52l1.05 1.08c.24.25.58.4.93.4h4.85a1.7 1.7 0 0 1 1.7 1.7v7.6a1.7 1.7 0 0 1-1.7 1.7H4.2a1.7 1.7 0 0 1-1.7-1.7V5.2Z" fill="#efb839"/><path d="M2.5 7.5h15v7.3a1.7 1.7 0 0 1-1.7 1.7H4.2a1.7 1.7 0 0 1-1.7-1.7V7.5Z" fill="#f5c954"/></svg>';
  }
  const n=String(item.name||'').toLowerCase();
  if(n.endsWith('.pdf')){
    return '<svg class="drive-item-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M4.5 2.5h7.2L16 6.8v10.7a1 1 0 0 1-1 1H4.5a1 1 0 0 1-1-1v-14a1 1 0 0 1 1-1Z" fill="#fff" stroke="#d13438" stroke-width="1.3"/><path d="M11.5 2.5v4.5H16" stroke="#d13438" stroke-width="1.3"/><rect x="5.5" y="10.5" width="9" height="4.8" rx="1" fill="#d13438"/><path d="M7.2 14v-2.2h1a.75.75 0 0 1 0 1.5h-.3V14m2.1 0v-2.2h.9a1.1 1.1 0 0 1 0 2.2H10m2.6 0v-2.2h1.3m-1.3 1.1h1" stroke="#fff" stroke-width=".9" stroke-linecap="round"/></svg>';
  }
  if(/\.docx?$/.test(n)){
    return '<svg class="drive-item-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M4.5 2.5h7.2L16 6.8v10.7a1 1 0 0 1-1 1H4.5a1 1 0 0 1-1-1v-14a1 1 0 0 1 1-1Z" fill="#fff" stroke="#185abd" stroke-width="1.3"/><path d="M11.5 2.5v4.5H16" stroke="#185abd" stroke-width="1.3"/><path d="M6.5 10.5h7M6.5 13h7M6.5 15.5h4.5" stroke="#185abd" stroke-width="1.3" stroke-linecap="round"/></svg>';
  }
  if(/\.(xlsx?|csv)$/.test(n)){
    return '<svg class="drive-item-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M4.5 2.5h7.2L16 6.8v10.7a1 1 0 0 1-1 1H4.5a1 1 0 0 1-1-1v-14a1 1 0 0 1 1-1Z" fill="#fff" stroke="#107c41" stroke-width="1.3"/><path d="M11.5 2.5v4.5H16" stroke="#107c41" stroke-width="1.3"/><path d="M6.5 10.5h7v5h-7v-5Zm3.5 0v5M6.5 13h7" stroke="#107c41" stroke-width="1.1"/></svg>';
  }
  if(/\.(png|jpe?g|gif|webp|svg|mp4|mov|webm|mp3|wav)$/.test(n)){
    return '<svg class="drive-item-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><rect x="3" y="4" width="14" height="12" rx="1.8" fill="#fff" stroke="#7719aa" stroke-width="1.3"/><circle cx="7.3" cy="8" r="1.2" fill="#7719aa"/><path d="M4.5 14.5 8.5 10.5l2.7 2.5 1.8-1.7 2.5 3.2" stroke="#7719aa" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  }
  return '<svg class="drive-item-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M4.5 2.5h7.2L16 6.8v10.7a1 1 0 0 1-1 1H4.5a1 1 0 0 1-1-1v-14a1 1 0 0 1 1-1Z" fill="#fff" stroke="#605e5c" stroke-width="1.3"/><path d="M11.5 2.5v4.5H16" stroke="#605e5c" stroke-width="1.3"/><path d="M6.5 10.5h7M6.5 13h7M6.5 15.5h4.5" stroke="#605e5c" stroke-width="1.2" stroke-linecap="round"/></svg>';
}

function driveEmptyIcon(kind){
  if(kind==='search'){
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  }
  if(kind==='meetings'){
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18M8 14h4M8 17h7"/></svg>';
  }
  if(kind==='trash'){
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16"/><path d="M9 7V4.8A.8.8 0 0 1 9.8 4h4.4a.8.8 0 0 1 .8.8V7"/><path d="M6.5 7 7.4 19a1.5 1.5 0 0 0 1.5 1.4h6.2a1.5 1.5 0 0 0 1.5-1.4L17.5 7"/><path d="M10 11v5M14 11v5"/></svg>';
  }
  if(kind==='favorites'){
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.2 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.2 5.9-.9L12 3.5Z"/></svg>';
  }
  if(kind==='shared'||kind==='people'){
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="8" r="3.2"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0"/><circle cx="17" cy="9.5" r="2.5"/><path d="M16.5 19a4.2 4.2 0 0 1 4-4.2"/></svg>';
  }
  if(kind==='media'){
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10" r="1.5"/><path d="m5 17 5-5 3.5 3.2 2.2-2.2L19 17"/></svg>';
  }
  return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 7A2 2 0 0 1 5.5 5h4.2l2 2h6.8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V7Z"/></svg>';
}

function driveEmptyState(parent,title){
  const q=String(typeof query!=='undefined'?query:'').trim();
  if(q){
    return `<div class="drive-empty" data-drive-empty="search"><div class="drive-empty-icon">${driveEmptyIcon('search')}</div><h3>No matching files</h3><p>No items in ${esc(title)} match “${esc(q)}”. Try another file name or clear the search box.</p><div class="drive-empty-actions"><button type="button" data-drive-clear-search>Clear search</button></div></div>`;
  }
  if(parent){
    const canAdd=driveTab!=='trash'&&driveCanWrite(parent);
    return `<div class="drive-empty" data-drive-empty="folder"><div class="drive-empty-icon">${driveEmptyIcon('folder')}</div><h3>This folder is empty</h3><p>${canAdd?`Use New folder or Upload above to add files to “${esc(parent.name)}”.`:`No files have been added to “${esc(parent.name)}” yet.`}</p></div>`;
  }
  const copy={
    mine:{
      icon:'mine',
      tone:'',
      title:'No files in My files yet',
      body:'Use New folder or Upload above to organize folders and add documents. Items saved here stay private until you share them.'
    },
    shared:{
      icon:'shared',
      tone:'',
      title:'Nothing has been shared with you yet',
      body:'Files and folders that colleagues share with you across the organization will appear here.'
    },
    favorites:{
      icon:'favorites',
      tone:'',
      title:'No favorites yet',
      body:'Open the actions menu on any file or folder and choose Favorite to keep important items easy to reach here.'
    },
    people:{
      icon:'people',
      tone:'',
      title:drivePerson?`No files from ${name(drivePerson)}`:'No accessible files to browse by person',
      body:drivePerson?`Files owned by ${name(drivePerson)} that you can access will appear here.`:'Choose a colleague above to filter accessible files by owner.'
    },
    meetings:{
      icon:'meetings',
      tone:'tone-meetings',
      title:'No meeting files yet',
      body:'Files attached to your Calendar meetings will appear here once a calendar meeting includes attachments.'
    },
    media:{
      icon:'media',
      tone:'',
      title:'No photos or media files yet',
      body:'Images, audio recordings, and videos stored in your accessible folders will appear here.'
    },
    trash:{
      icon:'trash',
      tone:'tone-trash',
      title:'Recycle bin is empty',
      body:'Files and folders you delete from My files move here first so you can restore them if needed.'
    }
  }[driveTab]||{
    icon:'mine',
    tone:'',
    title:'No files to show',
    body:'Files available in this view will appear here.'
  };
  return `<div class="drive-empty" data-drive-empty="${esc(driveTab)}"><div class="drive-empty-icon ${copy.tone}">${driveEmptyIcon(copy.icon)}</div><h3>${esc(copy.title)}</h3><p>${esc(copy.body)}</p></div>`;
}

function driveBreadcrumb(parent){
  if(!parent)return '';
  const chain=[];
  const seen=new Set();
  let cur=parent;
  while(cur&&!seen.has(cur.id)){
    seen.add(cur.id);
    chain.unshift(cur);
    cur=S.drive.find(i=>i.id===cur.parent);
  }
  const rootLabel=DRIVE_TAB_LABELS[driveTab]||'OneDrive';
  const crumbs=[`<button type="button" data-drive-tab="${esc(driveTab)}" aria-label="Back to ${esc(rootLabel)}">${esc(rootLabel)}</button>`];
  for(let idx=0;idx<chain.length;idx++){
    const node=chain[idx];
    crumbs.push(idx===chain.length-1?`<strong>${esc(node.name)}</strong>`:`<button type="button" data-drive-open="${esc(node.id)}">${esc(node.name)}</button>`);
  }
  return `<nav class="drive-breadcrumb" aria-label="Folder path">${crumbs.join('<span aria-hidden="true">/</span>')}</nav>`;
}

function driveRowActions(i){
  if(i.deleted){
    return `<div class="drive-actions"><button class="drive-action-btn" data-drive-operation="restore" data-id="${esc(i.id)}">Restore</button></div>`;
  }
  const isFav=S.drive_preferences.some(p=>p.item===i.id&&p.favorite);
  const canWrite=driveCanWrite(i);
  const canShare=i.owner===S.me.id&&!driveManaged(i);
  const primary=[];
  const menu=[];
  if(i.type==='file'){
    primary.push(`<a class="drive-action-btn" href="/api/drive/${encodeURIComponent(i.id)}/download?download=1" title="Download saved file" aria-label="Download ${esc(i.name)}">Download</a>`);
    if(canShare){
      primary.push(`<button class="drive-action-btn" data-drive-operation="share" data-id="${esc(i.id)}">Share</button>`);
    }
    menu.push(`<button type="button" data-drive-operation="link" data-id="${esc(i.id)}">Copy link</button>`);
    menu.push(`<button type="button" data-drive-operation="favorite" data-id="${esc(i.id)}">${isFav?'Unfavorite':'Favorite'}</button>`);
    menu.push(`<button type="button" data-drive-operation="versions" data-id="${esc(i.id)}">Version history</button>`);
    if(canWrite)menu.push(`<button type="button" data-drive-operation="version" data-id="${esc(i.id)}">Upload new version</button>`);
    if(canWrite)menu.push(`<button type="button" data-drive-operation="rename" data-id="${esc(i.id)}">Rename</button>`);
    if(canWrite)menu.push(`<button type="button" data-drive-operation="delete" data-id="${esc(i.id)}">Delete</button>`);
  }else{
    if(canShare){
      primary.push(`<button class="drive-action-btn" data-drive-operation="share" data-id="${esc(i.id)}">Share</button>`);
      menu.push(`<button type="button" data-drive-operation="link" data-id="${esc(i.id)}">Copy link</button>`);
    }else{
      primary.push(`<button class="drive-action-btn" data-drive-operation="link" data-id="${esc(i.id)}">Copy link</button>`);
    }
    menu.push(`<button type="button" data-drive-operation="favorite" data-id="${esc(i.id)}">${isFav?'Unfavorite':'Favorite'}</button>`);
    if(canWrite)menu.push(`<button type="button" data-drive-operation="rename" data-id="${esc(i.id)}">Rename</button>`);
    if(canWrite)menu.push(`<button type="button" data-drive-operation="delete" data-id="${esc(i.id)}">Delete</button>`);
  }
  return `<div class="drive-actions">${primary.join('')}<details class="drive-row-menu"><summary aria-label="More actions for ${esc(i.name)}" title="More actions">•••</summary><div class="drive-row-menu-list">${menu.join('')}</div></details></div>`;
}

function drivePage(){
  ensureDriveStyles();
  if(driveTab==='home')driveTab='mine';
  const parent=S.drive.find(i=>i.id===driveParent);
  const rows=S.drive.filter(i=>{
    if(driveTab==='trash')return i.owner===S.me.id&&i.deleted;
    if(!driveAlive(i))return false;
    if(driveParent)return i.parent===driveParent;
    if(driveTab==='favorites')return S.drive_preferences.some(p=>p.item===i.id&&p.favorite);
    if(driveTab==='people')return i.type==='file'&&(!drivePerson||i.owner===drivePerson);
    if(driveTab==='meetings')return !!i.calendar_event;
    if(driveTab==='media')return i.type==='file'&&/^(image|audio|video)\//.test(S.files.find(f=>f.id===i.versions.at(-1)?.file)?.mime||'');
    return driveTab==='shared'?i.owner!==S.me.id&&(!i.parent||!S.drive.some(p=>p.id===i.parent)):i.owner===S.me.id&&!i.parent;
  }).filter(match);
  const title=parent?.name||DRIVE_TAB_LABELS[driveTab]||'OneDrive';
  const canCreate=driveTab!=='trash'&&(parent?driveCanWrite(parent):driveTab==='mine');
  const countText=rows.length?`${rows.length} ${rows.length===1?'item':'items'}`:'';
  const subbarParts=[];
  if(parent){
    subbarParts.push('<button type="button" data-drive-up>‹ Back</button>'+driveBreadcrumb(parent));
  }
  if(driveTab==='people'){
    subbarParts.push(`<label class="drive-filter-bar">Person <select id="drive-person"><option value="">Everyone</option>${S.users.map(u=>`<option value="${u.id}" ${drivePerson===u.id?'selected':''}>${esc(u.name)}</option>`).join('')}</select></label>`);
  }
  const bodyHtml=rows.length
    ?`<div class="drive-table-wrap"><table class="drive-table"><colgroup><col class="drive-col-name"><col class="drive-col-modified"><col class="drive-col-owner"><col class="drive-col-actions"></colgroup><thead><tr><th>Name</th><th>Modified</th><th>Owner</th><th class="drive-col-actions-head">Actions</th></tr></thead><tbody>${rows.map(i=>{
      const isFav=S.drive_preferences.some(p=>p.item===i.id&&p.favorite);
      const ownerLabel=name(i.owner);
      const modifiedLabel=String(i.modified||'').slice(0,16).replace('T',' ');
      const fileHref=S.office_enabled&&/\.docx$/i.test(i.name)?'/office/'+encodeURIComponent(i.id):'/api/drive/'+encodeURIComponent(i.id)+'/download';
      const nameControl=i.type==='folder'
        ?`<button type="button" class="drive-name-btn" data-drive-open="${esc(i.id)}" title="${esc(i.name)}">${driveItemIcon(i)}<span class="drive-name-text">${esc(i.name)}</span>${isFav?'<span class="drive-fav-star" title="Favorited" aria-label="Favorited">★</span>':''}</button>`
        :`<a class="drive-name-link" href="${fileHref}" title="${esc(i.name)}">${driveItemIcon(i)}<span class="drive-name-text">${esc(i.name)}</span>${isFav?'<span class="drive-fav-star" title="Favorited" aria-label="Favorited">★</span>':''}</a>`;
      return `<tr><td class="drive-name-cell">${nameControl}</td><td class="drive-modified-cell" title="${esc(modifiedLabel)} UTC">${esc(modifiedLabel)}</td><td class="drive-owner-cell"><span class="drive-owner-text" title="${esc(ownerLabel)}">${esc(ownerLabel)}</span></td><td class="drive-actions-cell">${driveRowActions(i)}</td></tr>`;
    }).join('')}</tbody></table></div>`
    :driveEmptyState(parent,title);
  return `<section class="drive-page"><header><div class="drive-heading"><h2>${esc(title)}</h2>${countText?`<p class="drive-count">${esc(countText)}</p>`:''}</div>${canCreate?'<div class="drive-toolbar"><button type="button" data-drive-new>New folder</button><button type="button" data-drive-upload>Upload</button></div>':''}</header>${subbarParts.length?`<div class="drive-subbar">${subbarParts.join('')}</div>`:''}${bodyHtml}</section>`;
}

if(typeof draw==='function'&&!draw._onedriveWrapped){
  const baseDraw=draw;
  draw=function onedriveDraw(...args){
    const result=baseDraw.apply(this,args);
    syncDriveChrome();
    return result;
  };
  draw._onedriveWrapped=true;
}

ensureDriveStyles();

document.addEventListener('toggle',e=>{
  const menu=e.target;
  if(!menu?.matches?.('details.drive-row-menu')||!menu.open)return;
  document.querySelectorAll('details.drive-row-menu[open]').forEach(other=>{
    if(other!==menu)other.open=false;
  });
},true);

document.addEventListener('click',e=>{
  if(!e.target.closest('details.drive-row-menu')){
    document.querySelectorAll('details.drive-row-menu[open]').forEach(m=>{m.open=false});
  }
});

document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){
    document.querySelectorAll('details.drive-row-menu[open]').forEach(m=>{m.open=false});
  }
});

document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b)return;
  const openMenu=b.closest('details.drive-row-menu');
  if(openMenu)openMenu.open=false;
  try{
    if(b.hasAttribute('data-drive-clear-search')){query='';draw();return}
    if(b.dataset.driveTab){driveTab=b.dataset.driveTab==='home'?'mine':b.dataset.driveTab;driveParent=null;draw()}
    if(b.dataset.driveOpen){driveParent=b.dataset.driveOpen;draw()}
    if(b.hasAttribute('data-drive-up')){const up=S.drive.find(i=>i.id===driveParent)?.parent||null;driveParent=up&&S.drive.some(i=>i.id===up)?up:null;draw()}
    if(b.hasAttribute('data-drive-new'))modal('New folder',field('Name','name'),f=>act('drive/folder',{name:f.get('name'),parent:driveParent}),'Create');
    if(b.hasAttribute('data-drive-upload'))modal('Upload files',attachment(),async(f,form)=>{const uploaded=await files(form);for(const [index,id] of uploaded.entries())await api('/api/action/drive/upload',{name:form.elements.files.files[index].name,file:id,parent:driveParent})},'Upload');
    if(!b.dataset.driveOperation)return;
    const item=S.drive.find(i=>i.id===b.dataset.id),op=b.dataset.driveOperation;
    if(!item)return;
    if(op==='link'){
      const url=location.origin+'/chat?drive='+encodeURIComponent(item.id);
      modal('Copy link',`<p>People with existing access can use this link.</p><label class="field">Link<input readonly value="${esc(url)}" aria-label="File link"></label>`,async()=>{await navigator.clipboard.writeText(url);toast('Link copied')},'Copy');
    }
    if(op==='favorite')await act('drive/favorite',{id:item.id,favorite:!S.drive_preferences.some(p=>p.item===item.id&&p.favorite)});
    if(op==='rename')modal('Rename',field('Name','name','text',item.name),f=>act('drive/rename',{id:item.id,version:item.version,name:f.get('name')}));
    if(op==='delete')modal('Move to recycle bin',`<p>Delete ${esc(item.name)}?</p>`,()=>act('drive/delete',{id:item.id,version:item.version}),'Delete');
    if(op==='restore')await act('drive/restore',{id:item.id,version:item.version});
    if(op==='version'){
      const picker=typeof fileControl==='function'
        ?`<label class="field">File${fileControl('files','required','Choose file')}</label>`
        :'<label class="field">File<input name="files" type="file" required></label>';
      modal('Upload new version',picker,async(f,form)=>{const ids=await files(form);await act('drive/version',{id:item.id,version:item.version,file:ids[0]})},'Upload');
    }
    if(op==='share'){
      modal('Manage access',S.users.filter(u=>u.id!==item.owner).map(u=>`<label class="field">${esc(u.name)}<select name="grant-${u.id}"><option value="">No access</option><option value="view">Can view</option><option value="edit">Can edit</option></select></label>`).join(''),async f=>{
        const permissions={};
        for(const [k,v] of f)if(k.startsWith('grant-')&&v)permissions[k.slice(6)]=v;
        await act('drive/share',{id:item.id,version:item.version,permissions});
      });
      for(const [id,permission] of Object.entries(item.shared))$(`dialog [name="grant-${id}"]`).value=permission;
    }
    if(op==='versions'){
      modal('Version history',item.versions.map((v,index)=>`<p>${index+1}. ${esc(name(v.by))} · ${esc(v.at.slice(0,16))} ${links([v.file])}${driveCanWrite(item)?`<button type="button" data-drive-restore-version="${index}" data-id="${item.id}">Restore this version</button>`:''}</p>`).join(''),async()=>{},'Close');
    }
  }catch(e){toast(e.message)}
});

document.addEventListener('click',async e=>{
  const b=e.target.closest('[data-drive-restore-version]');
  if(!b)return;
  try{
    const item=S.drive.find(i=>i.id===b.dataset.id);
    await act('drive/restore_version',{id:item.id,version:item.version,index:Number(b.dataset.driveRestoreVersion)});
    $('dialog').close();
  }catch(e){toast(e.message)}
});

document.addEventListener('change',e=>{
  if(e.target.id==='drive-person'){drivePerson=e.target.value;draw()}
});
