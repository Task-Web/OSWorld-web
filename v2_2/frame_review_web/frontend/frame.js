'use strict';
let frameLibrarySearch='',frameImageIndex=0,frameSourceShare=null,frameDelivery=null;
let frameArea='projects',frameFolder='',frameSort='modified',frameLayout='grid';

function frameDestinations(p){return p.destinations||[];}

function frameAssetRows(project) {
  const stacks = new Map();
  for (const version of project.versions) {
    const key = version.stack_id || (project.archived ? version.id : version.destination);
    const previous = stacks.get(key);
    if (!previous || version.number >= previous.number) stacks.set(key, version);
  }
  const versions = [...stacks.values()].map(version => ({
    name: version.stack_name || version.filename,
    folder: version.folder_id || '', asset: getAsset(version.asset_id), version,
    count: frameVersions(project, version).length,
    comments: project.comments.filter(comment => comment.version_id === version.id).length,
    modified: version.created_at,
  }));
  const files = (project.files || []).map(file => {
    const asset = getAsset(file.asset_id);
    return {name: file.name || asset?.filename, folder: file.folder_id || '', asset,
      modified: file.created_at || asset?.created_at};
  });
  return [...versions, ...files].filter(row => row.asset);
}

function frameVersions(project, version) {
  return project.versions.filter(item => version.stack_id ? item.stack_id === version.stack_id
    : project.archived ? item.id === version.id : item.destination === version.destination);
}

function frameThumbnail(asset, cover, folder = false) {
  const image = asset?.kind === 'image' ? asset.url : asset?.poster_url || cover?.url;
  if (image) return `<img src="${esc(image)}" alt="">`;
  if (asset?.kind === 'video') return `<video src="${esc(asset.url)}#t=0.25" muted preload="metadata" aria-hidden="true"></video>`;
  return `<span class="frame-file-icon">${icon(folder ? 'folder' : asset?.kind === 'audio' ? 'play' : 'file')}</span>`;
}

function frameFileType(asset) {
  return (asset.filename?.split('.').at(-1) || asset.kind || '').toUpperCase();
}

function frameAssetCard(row, project = null) {
  const {asset, version} = row;
  const metadata = [project?.name, row.version?.status, asset.width && asset.height ? `${asset.width} × ${asset.height}` : '', frameFileType(asset)].filter(Boolean);
  const action = version ? `data-frame-open="${esc(version.id)}" data-version="${esc(version.id)}"` : `data-frame-file="${esc(asset.id)}"`;
  return `<button class="project-card frame-asset-card" ${action}>
    <div class="project-thumb">${frameThumbnail(asset, version?.cover_id && getAsset(version.cover_id))}
      ${row.count > 1 ? `<span class="frame-thumb-tag">V${version.number} <span aria-label="${row.count} versions">· ${row.count} versions</span></span>` : ''}
      ${asset.duration ? `<span class="frame-thumb-duration">${frameTimecode(asset.duration).split('.')[0]}</span>` : ''}
    </div>
    <div class="description"><h3>${esc(row.name)}</h3><p>${metadata.map(esc).join(' · ')}</p>
    ${row.comments ? `<small class="frame-comment-count">${row.comments} ${row.comments === 1 ? 'comment' : 'comments'}</small>` : ''}</div>
    <span class="frame-row-meta">${esc(row.modified ? frameDate(row.modified) : '')}</span>
  </button>`;
}

function frameDate(value) {
  return new Intl.DateTimeFormat('en-US', {month:'short', day:'numeric', year:'numeric', timeZone:'UTC'}).format(new Date(value));
}

function frameMatch(...values) {
  return values.filter(Boolean).join(' ').toLowerCase().includes(frameLibrarySearch.trim().toLowerCase());
}

function frameProjectCard(project) {
  const rows = frameAssetRows(project);
  const thumb = getAsset(project.thumbnail_asset_id) || rows.find(row => row.asset.kind === 'image')?.asset;
  return `<button class="project-card frame-project-card" data-frame-project="${esc(project.id)}" data-project="${esc(project.id)}">
    <div class="project-thumb">${frameThumbnail(thumb, null, true)}</div>
    <div class="description"><h3>${esc(project.name)}</h3><p>${esc(project.client || cfg.workspace_name || 'Workspace')} · ${rows.length} ${rows.length === 1 ? 'asset' : 'assets'}</p></div>
    <span class="frame-row-meta">${project.archived ? 'Inactive' : 'Active'}</span>
  </button>`;
}

function frameFolderCard(folder, rows) {
  const children = rows.filter(row => row.folder === folder.id);
  const thumb = children.find(row => row.asset.kind === 'image' || row.asset.kind === 'video');
  const count = children.length;
  return `<button class="project-card frame-folder-card" data-frame-folder="${esc(folder.id)}">
    <div class="project-thumb">${frameThumbnail(thumb?.asset, thumb?.version?.cover_id && getAsset(thumb.version.cover_id), true)}
      ${thumb ? `<span class="frame-thumb-folder">${icon('folder')}</span>` : ''}</div>
    <div class="description"><h3>${esc(folder.name)}</h3><p>${count} ${count === 1 ? 'asset' : 'assets'}</p></div>
    <span class="frame-row-meta">Folder</span>
  </button>`;
}

function frameShareRows(projects) {
  const items = projects.flatMap(project => project.shares.map(share => ({
    project, share, version: project.versions.find(version => version.id === share.version_id),
  }))).filter(item => item.version && frameMatch(item.project.name, item.version.filename, item.share.reviewer));
  return items.sort((a,b) => String(b.share.created_at).localeCompare(String(a.share.created_at))).map(({project, share, version}) => `
    <a class="frame-record" href="/share/${encodeURIComponent(share.id)}"><span class="frame-record-icon">${icon('link')}</span>
      <span><strong>${esc(share.name || version.stack_name || version.filename)}</strong><small>${esc(project.name)} · Version ${esc(version.number)} · ${esc(share.reviewer || project.reviewer || '')}</small></span>
      <span>${share.allow_downloads ? 'Download enabled' : 'View only'}</span><time>${share.created_at ? esc(frameDate(share.created_at)) : ''}</time>
    </a>`).join('');
}

function frameLibrary(project) {
  const projects = state.review_projects;
  const rows = project ? frameAssetRows(project) : [];
  const folders = project?.folders || [];
  const query = frameLibrarySearch.trim();
  const activeFolder = folders.find(folder => folder.id === frameFolder);
  const isShares = frameArea === 'shares';
  const isRecent = frameArea === 'recent';
  const title = isShares ? 'Shares' : isRecent ? 'Recent' : query ? 'Search results' : activeFolder?.name || project?.name || 'All projects';
  const sortRows = entries => entries.sort((a,b) => frameSort === 'name' ? a.name.localeCompare(b.name) : String(b.modified || '').localeCompare(String(a.modified || '')));
  const projectRows = projects.filter(p => frameMatch(p.name, p.client, p.folder)).sort((a,b) => frameSort === 'name'
    ? a.name.localeCompare(b.name) : String(frameProjectDate(b)).localeCompare(String(frameProjectDate(a))));
  let content, count;
  if (isShares) {
    const shares = frameShareRows(project ? [project] : projects);
    content = `<div class="frame-records">${shares || '<p class="muted">No shares found</p>'}</div>`;
  } else {
    const scoped = () => project ? rows.map(row => ({...row, project})) : projects.flatMap(p => frameAssetRows(p).map(row => ({...row, project:p})));
    const filtered = query ? sortRows(scoped().filter(row => frameMatch(row.name, row.project.name, row.version?.caption, row.version?.status,
      frameFileType(row.asset), ...(row.version ? frameVersions(row.project,row.version).map(item => item.filename) : [])))) : [];
    if (isRecent) {
      const recent = sortRows(projects.flatMap(p => frameAssetRows(p).map(row => ({...row, project:p}))).filter(row => row.modified && frameMatch(row.name,row.project.name))).slice(0,36);
      count = `${recent.length} assets`;
      content = recent.map(row => frameAssetCard(row,row.project)).join('');
    } else if (query) {
      const matchingFolders = project ? folders.filter(folder => frameMatch(folder.name)) : [];
      count = `${filtered.length} matching ${filtered.length === 1 ? 'asset' : 'assets'}`;
      content = (project ? matchingFolders.map(folder => frameFolderCard(folder,rows)) : projectRows.map(frameProjectCard)).join('') + filtered.map(row => frameAssetCard(row,row.project)).join('');
    } else if (project) {
      const visible = sortRows(rows.filter(row => row.folder === frameFolder));
      const total = activeFolder ? visible.length : rows.length;
      count = `${total} ${total === 1 ? 'asset' : 'assets'}`;
      content = (activeFolder ? '' : folders.map(folder => frameFolderCard(folder,rows)).join('')) + visible.map(row => frameAssetCard(row)).join('');
    } else {
      count = `${projects.length} projects`;
      content = projectRows.map(frameProjectCard).join('');
    }
    const upload = project && !project.archived && !query && !isRecent && !rows.length;
    content = content ? `<div class="frame-grid ${frameLayout === 'list' ? 'frame-list-view' : ''}">${content}</div>`
      : upload ? `<div class="frame-empty">${icon('upload')}<p>No files yet</p><button class="purple" data-do="new-review-version">Upload files</button></div>`
      : '<p class="frame-empty">No files found</p>';
  }
  const nav = [['projects','grid','All projects'],['shares','link','All shares'],['recent','clock','Recent']];
  return `<div class="frame frame-library"><header class="frame-top"><button class="frame-logo" data-frame-area="projects">frame.io</button><span class="frame-crumb">/　${esc(cfg.workspace_name || 'Workspace')}</span>
    <label class="searchbox">${icon('search')}<input id="frame-search" value="${esc(frameLibrarySearch)}" placeholder="Search" aria-label="Search projects and assets"></label>
    <div class="top-actions">${ib('bell','Notifications','data-do="notifications"')}<button class="avatar" data-do="account" aria-label="Profile">W</button></div></header>
    <div class="frame-main"><aside class="frame-sidebar"><nav aria-label="Workspace">${nav.map(([id,glyph,label]) => `<button class="${!project && frameArea === id ? 'active' : ''}" data-frame-area="${id}">${icon(glyph)}${label}</button>`).join('')}</nav>
    <h3>WORKSPACE</h3><button class="frame-workspace" data-frame-area="projects"><span>${esc(cfg.workspace_initials || 'W')}</span> ${esc(cfg.workspace_name || 'Workspace')}</button>
    <h3>PROJECTS</h3>${projects.filter(p=>!p.archived).map(p=>frameProjectNav(p,project)).join('')}
    <details class="frame-inactive" ${project?.archived ? 'open' : ''}><summary>Inactive projects</summary>${projects.filter(p=>p.archived).map(p=>frameProjectNav(p,project)).join('')}</details></aside>
    <main class="frame-content"><div class="frame-breadcrumb"><button data-frame-area="projects">Projects</button>${project ? ` / <button data-frame-project="${esc(project.id)}">${esc(project.name)}</button>` : ''}${activeFolder ? ' / ' + esc(activeFolder.name) : ''}</div>
    <h1>${esc(title)}</h1>${project && !query ? `<p class="muted">${esc(project.client || cfg.workspace_name || 'Workspace')} ${project.archived ? '· Inactive project' : ''}</p><div class="frame-project-tabs"><button class="${!isShares?'selected':''}" data-frame-project="${esc(project.id)}">Assets</button><button class="${isShares?'selected':''}" data-frame-project-shares>Shares</button>${project.history?.length?'<button data-frame-activity>Activity</button>':''}</div>` : ''}
    ${!isShares ? `<div class="frame-controls"><span>${count}</span><div class="frame-layout-controls"><label><span class="muted">Sort</span> <select id="frame-sort"><option value="modified" ${frameSort === 'modified' ? 'selected' : ''}>Date modified</option><option value="name" ${frameSort === 'name' ? 'selected' : ''}>Name</option></select></label>${ib('grid','Grid view',`data-frame-layout="grid" aria-pressed="${frameLayout === 'grid'}"`)}${ib('list','List view',`data-frame-layout="list" aria-pressed="${frameLayout === 'list'}"`)}${project&&!project.archived&&!query ? `<button class="purple" data-do="new-review-version">${icon('upload')} Upload</button>` : ''}</div></div>` : ''}
    ${content}</main></div></div>`;
}

function frameProjectNav(project, current) {
  return `<button class="${current?.id === project.id ? 'active' : ''}" data-frame-project="${esc(project.id)}">${icon('folder')}<span>${esc(project.name)}</span></button>`;
}

function frameProjectDate(project) {
  const dates = [project.updated_at, ...project.versions.map(version => version.created_at), ...(project.history || []).map(entry => entry.created_at)];
  return dates.filter(Boolean).sort().at(-1) || '';
}

function frameArchiveFields(asset, version = null) {
  const fields = {
    Name: version?.filename || asset.filename,
    'File type': frameFileType(asset),
    Status: version?.status,
    Resolution: asset.width && asset.height ? `${asset.width} × ${asset.height}` : '',
    Duration: asset.duration ? frameTimecode(asset.duration) : '',
    'File size': asset.bytes ? `${(asset.bytes / 1048576).toFixed(2)} MB` : '',
    Uploaded: version?.created_at || asset.created_at ? frameDate(version?.created_at || asset.created_at) : '',
    Notes: version?.caption || asset.notes,
    Credit: asset.credit,
  };
  const publisher = /^https?:\/\//i.test(asset.source_url)
    ? `<dt>Publisher source</dt><dd><a href="${esc(asset.source_url)}" target="_blank" rel="noopener noreferrer">${esc(asset.source_url)}</a></dd>`
    : '';
  return `<div class="frame-fields"><h3>File information</h3><dl>${Object.entries(fields).filter(([,value]) => value).map(([name,value]) => `<dt>${esc(name)}</dt><dd>${esc(value)}</dd>`).join('')}${publisher}</dl></div>`;
}

function frameOpenFile(asset) {
  let preview = '';
  if (asset.kind === 'image') preview = `<img src="${esc(asset.url)}" alt="${esc(asset.filename)}">`;
  if (asset.kind === 'video') preview = `<video src="${esc(asset.url)}" controls preload="metadata"></video>`;
  if (asset.kind === 'audio') preview = `<audio src="${esc(asset.url)}" controls preload="metadata"></audio>`;
  if (!preview && asset.preview_urls?.length) preview = `<img src="${esc(asset.preview_urls[0])}" alt="First page of ${esc(asset.filename)}">`;
  modal(asset.filename, `<div class="frame-archive-file">${preview}${frameArchiveFields(asset)}<a class="purple" href="${esc(asset.url)}" download="${esc(asset.filename)}">${icon('download')} Download</a></div>`,'info-form');
}

const frameCollectionNames = new Proxy({}, {get:(_target,key)=>cfg?.review_collection_names?.[key]});

function frameSourceCollection(groups) {
  const files = state.assets.filter(asset => groups.includes(asset.source_group));
  const visible = files.filter(asset => frameMatch(asset.filename, asset.title));
  return `<div class="frame frame-library"><header class="frame-top"><a class="frame-logo" href="/">frame.io</a><span class="frame-crumb">/　${esc(cfg.workspace_name || 'Workspace')}</span>
    <label class="searchbox">${icon('search')}<input id="frame-search" value="${esc(frameLibrarySearch)}" placeholder="Search files" aria-label="Search files"></label>
    <span class="avatar" title="${esc(cfg.user_name || 'User')}">${esc((cfg.user_name || 'U').slice(0,1))}</span></header>
    <main class="frame-content frame-source-collection"><div class="frame-breadcrumb"><a href="/">Projects</a> / Shared with me</div>
    <h1>${esc(groups.map(group => frameCollectionNames[group] || group).join(' / '))}</h1>
    <div class="frame-controls"><span>${visible.length} ${visible.length === 1 ? 'file' : 'files'}</span><div class="frame-layout-controls">${ib('grid','Grid view',`data-frame-layout="grid" aria-pressed="${frameLayout === 'grid'}"`)}${ib('list','List view',`data-frame-layout="list" aria-pressed="${frameLayout === 'list'}"`)}</div></div>
    <div class="frame-grid ${frameLayout === 'list' ? 'frame-list-view' : ''}">${visible.map(asset => {
      const description = [frameFileType(asset), asset.bytes ? `${(asset.bytes/1048576).toFixed(1)} MB` : ''].filter(Boolean).join(' · ');
      return `<article class="frame-source-card"><button class="project-card" data-frame-file="${esc(asset.id)}">
      <div class="project-thumb">${asset.kind === 'video' && !asset.poster_url ? `<span class="frame-file-icon">${icon('video')}</span>` : frameThumbnail(asset)}${asset.duration ? `<span class="frame-thumb-duration">${frameTimecode(asset.duration).split('.')[0]}</span>` : ''}</div>
      <div class="description"><h3>${esc(asset.filename)}</h3><p>${esc(description)}</p></div></button>
      <a class="frame-source-download" href="${esc(asset.url)}" download="${esc(asset.filename)}">${icon('download')} Download</a>
      ${asset.local_archive_path ? `<p class="frame-source-path">Studio archive: ${esc(asset.local_archive_path)}</p>` : ''}</article>`;
    }).join('') || '<p class="frame-empty">No files found</p>'}</div></main></div>`;
}

let frameCommentSearch='',frameCommentFilter='All comments',frameCommentSort='Oldest first',frameShareId=null;
function frameTimecode(value){if(value===null||value===undefined)return '';const n=Math.max(0,Number(value));return String(Math.floor(n/60)).padStart(2,'0')+':'+(n%60).toFixed(2).padStart(5,'0');}
function frameCommentCard(c,p,children=[]){
 const range=c.end_timecode!=null?' – '+frameTimecode(c.end_timecode):'';
 return `<article class="review-comment ${c.completed?'completed':''}" data-review-comment="${c.id}"><div class="who"><span class="avatar">${esc(c.author.slice(0,1))}</span><b>${esc(c.author)}</b><time>${esc(c.at?when(c.at):'')}</time><button ${p.archived?'disabled':''} data-resolve="${c.id}" title="${c.completed?'Reopen comment':'Mark as complete'}" aria-label="${c.completed?'Reopen comment':'Mark as complete'}">${c.completed?'☑':'☐'}</button></div>${c.timecode!=null?`<button class="timecode" data-seek="${c.timecode}">${frameTimecode(c.timecode)}${range}</button>`:'<span class="general-comment-label">General comment</span>'}<p>${esc(c.body)}</p>${p.archived?'':`<button class="frame-reply" data-frame-reply="${c.id}">Reply</button>`}${children.map(child=>frameCommentCard(child,p)).join('')}</article>`;
}
function nativeFrame(){
 if(frameDelivery)return nativeDeliveryShare(frameDelivery);
 const groups=new URLSearchParams(location.search).get('sources')?.split(',');
 if(groups&&!frameSourceShare)return frameSourceCollection(groups);

 if(frameSourceShare){const a=frameSourceShare.asset;return `<div class="frame"><header class="frame-top"><span class="frame-logo">frame.io</span><span>/ Source handoff</span><span class="frame-review-title">${esc(frameSourceShare.share.sender)}</span><span class="avatar">W</span></header><div class="frame-viewer"><div class="frame-player"><div class="viewer-toolbar"><span>${esc(a.filename)}</span><a class="purple" href="${esc(a.url)}" download="${esc(a.filename)}">Download</a></div><div class="viewer-canvas">${a.kind==='video'?`<video src="${esc(a.url)}" controls></video>`:a.kind==='audio'?`<audio class="source-audio" src="${esc(a.url)}" controls></audio>`:a.kind==='image'?`<img class="review-image" src="${esc(a.url)}" alt="${esc(a.title)}">`:`<div class="source-document"><h2>${esc(a.filename)}</h2><p>No preview available. Download to open this file.</p></div>`}</div></div><aside class="review-side"><header>File information</header><div class="frame-fields"><h3>${esc(a.filename)}</h3><dl><dt>Size</dt><dd>${(a.bytes/1048576).toFixed(1)} MB</dd><dt>Credit</dt><dd>${esc(a.credit||'See source record')}</dd></dl>${a.source_url?`<p><a href="${esc(a.source_url)}" target="_blank">Publisher source ↗</a></p>`:''}</div></aside></div></div>`;}
 const p=state.review_projects.find(p=>p.id===frameProject),v=p?.versions.find(v=>v.id===frameVersion);
 if(!v)return frameLibrary(p);
 const a=getAsset(v.asset_id),share=p.shares.find(s=>s.id===frameShareId)||p.shares.find(s=>s.version_id===v.id);
 let comments=p.comments.filter(c=>c.version_id===v.id);
 if(frameCommentSearch)comments=comments.filter(c=>(c.body+' '+c.author).toLowerCase().includes(frameCommentSearch.toLowerCase()));
 if(frameCommentFilter==='Unresolved')comments=comments.filter(c=>!c.completed);if(frameCommentFilter==='Resolved')comments=comments.filter(c=>c.completed);
 if(frameCommentSort==='Newest first')comments=comments.slice().reverse();if(frameCommentSort==='Timecode')comments=comments.slice().sort((a,b)=>(a.timecode??-1)-(b.timecode??-1));
 const cards=comments.filter(c=>!c.parent_id||!comments.some(parent=>parent.id===c.parent_id)).map(c=>frameCommentCard(c,p,comments.filter(child=>child.parent_id===c.id))).join('');
 const header=`<header class="frame-top"><a class="frame-logo" href="/">frame.io</a><span class="frame-crumb">/　${esc(p.name)}</span><span class="frame-review-title">${frameShareId?'Review link':esc(cfg.workspace_name || 'Workspace')}</span><button class="avatar" title="${esc(cfg.user_name || 'User')}">${esc((cfg.user_name || 'U').slice(0,1))}</button></header>`;
 const fields=p.archived ? frameArchiveFields(a,v) : `<div class="frame-fields"><h3>File information</h3><dl><dt>Name</dt><dd>${esc(v.filename)}</dd><dt>Resolution</dt><dd>${a.width} × ${a.height}</dd><dt>Duration</dt><dd>${frameTimecode(a.duration)}</dd><dt>Size</dt><dd>${(a.bytes/1048576).toFixed(1)} MB</dd><dt>Status</dt><dd><span class="frame-status-pill">${esc(v.status)}</span></dd></dl><h3 class="project-fields-title">Project fields</h3>${v.submitted?'<p class="frame-caption-note">This shared version is read-only. Create a new version to change its fields.</p>':''}<form id="frame-fields-form"><input type="hidden" name="version_id" value="${v.id}"><label>Destination<select name="destination" aria-label="Review destination" ${v.submitted?'disabled':''}>${frameDestinations(p).map(d=>`<option ${d===v.destination?'selected':''}>${d}</option>`).join('')}</select></label><label>Title<input name="title" aria-label="Proposed title" value="${esc(v.title||v.filename)}" ${v.submitted?'readonly':''}></label><label>Release copy<textarea name="caption" aria-label="Proposed release copy" placeholder="Add release copy…" ${v.submitted?'readonly':''} required>${esc(v.caption)}</textarea></label><label>Cover<select name="cover_id" aria-label="Review cover" ${v.submitted?'disabled':''}><option value="">No cover selected</option>${state.assets.filter(x=>x.kind==='image').map(x=>`<option value="${x.id}" ${x.id===v.cover_id?'selected':''}>${esc(x.title)}</option>`).join('')}</select></label><label>Internal working files<select name="source_asset_ids" multiple aria-label="Internal working files" ${v.submitted?'disabled':''}>${state.assets.filter(x=>x.uploaded&&/\.(mlt|xcf|ora|svg|srt|vtt)$/i.test(x.filename||'')).map(x=>`<option value="${x.id}" ${(v.source_references||[]).some(r=>r.id===x.id)?'selected':''}>${esc(x.filename)}</option>`).join('')}</select></label>${!v.submitted?'<label class="frame-upload-working">Upload working files<input type="file" id="frame-working-upload" hidden multiple accept=".mlt,.xcf,.ora,.svg,.srt,.vtt"></label><button class="purple" type="submit">Save fields</button>':''}</form></div>`;
 return `<div class="frame">${header}<div class="frame-viewer"><div class="frame-player"><div class="viewer-toolbar">${ib('back','Back to project','data-do="frame-back"')}<span>${esc(v.filename)}</span><select id="version-select" aria-label="Version">${frameVersions(p,v).map(q=>`<option value="${q.id}" ${q.id===v.id?'selected':''}>Version ${q.number}</option>`).join('')}</select><span class="frame-status">${esc(v.status)}</span><button class="purple" data-frame="share" ${p.archived?'hidden':''}>Share</button></div><div class="viewer-canvas">${a.kind==='image'?`<img class="review-image" src="${esc(getAsset((v.asset_ids||[v.asset_id])[frameImageIndex]||v.asset_id).url)}" alt="Slide ${frameImageIndex+1}">`:`<video id="review-video" src="${esc(a.url)}" ${p.archived && (a.poster_url || v.cover_id && getAsset(v.cover_id)?.url) ? `poster="${esc(a.poster_url || getAsset(v.cover_id).url)}"` : ''} playsinline preload="metadata" data-frame="play"></video>`}</div><div class="viewer-transport">${a.kind==='image'?`<div class="image-review-slides">${(v.asset_ids||[v.asset_id]).map((id,i)=>`<button data-frame-slide="${i}" aria-label="Slide ${i+1}" class="${i===frameImageIndex?'selected':''}"><img src="${esc(getAsset(id).url)}" alt="">${i+1}</button>`).join('')}</div>`:``}<button ${a.kind==='image'?'hidden':''} data-frame="play" aria-label="Play or pause">${icon('play')}</button><span id="timecode" ${a.kind==='image'?'hidden':''}>00:00.00</span><input ${a.kind==='image'?'hidden':''} type="range" id="scrub" min="0" max="${a.duration||0}" step=".04" value="0" aria-label="Playhead"><span>${a.kind==='image'?(v.asset_ids||[v.asset_id]).length+' images':frameTimecode(a.duration)}</span>${(p.archived && !frameShareId || frameShareId && share?.allow_downloads)?`<a aria-label="Download file" href="${esc(a.url)}" download="${esc(a.filename)}">${icon('download')}</a>`:''}</div></div><aside class="review-side"><header><button data-do="tab-comments">${frameTab==='comments'?'<b>Comments</b>':'Comments'} <small>${p.comments.filter(c=>c.version_id===v.id).length}</small></button><button data-do="tab-fields">${frameTab==='fields'?'<b>Fields</b>':'Fields'}</button><a class="frame-export" href="/api/reviews/${p.id}/${v.id}/comments.csv" title="Export comments" aria-label="Export comments">${icon('download')}</a></header>${frameTab==='fields'?fields:`<div class="frame-comment-controls"><input id="frame-comment-search" aria-label="Search comments" placeholder="Search comments" value="${esc(frameCommentSearch)}"><div><select id="frame-comment-filter" aria-label="Filter comments">${['All comments','Unresolved','Resolved'].map(o=>`<option ${o===frameCommentFilter?'selected':''}>${o}</option>`).join('')}</select><select id="frame-comment-sort" aria-label="Sort comments">${['Oldest first','Newest first','Timecode'].map(o=>`<option ${o===frameCommentSort?'selected':''}>${o}</option>`).join('')}</select></div></div><div class="review-comments">${cards||'<p class="muted">No comments</p>'}</div><form id="native-review-comment-form" class="comment-input" ${p.archived?'hidden':''}><input type="hidden" name="parent_id" value=""><div id="frame-replying" class="frame-replying"></div><textarea ${p.archived?'disabled':''} name="body" placeholder="Leave a comment…" aria-label="Leave a comment" required></textarea><div class="frame-comment-time" ${a.kind==='image'?'hidden':''}><label><input name="timed" type="checkbox" checked> Attach to playhead</label><label><input type="checkbox" id="frame-range-enabled"> Range</label><input name="end_timecode" type="number" step="any" min="0" max="${a.duration}" placeholder="End (seconds)" aria-label="Range end timecode" hidden></div><footer><span class="muted" ${a.kind==='image'?'hidden':''}>${icon('clock')} <span id="comment-playhead">00:00.00</span></span><button class="purple" type="submit" ${p.archived?'disabled':''}>Send</button></footer></form>`}</aside></div></div>`;
}
function frameShareDialog(){
 const p=state.review_projects.find(p=>p.id===frameProject),v=p?.versions.find(v=>v.id===frameVersion);if(!v)return;
 if(!v.caption?.trim()){frameTab='fields';render();toast('Add the proposed release copy in Fields before sharing');return;}
 const reviewers=p.required_reviewers||p.reviewer_ids||[p.reviewer_id],shares=p.shares.filter(s=>s.version_id===v.id);
 const pending=reviewers.filter(id=>!shares.some(s=>s.reviewer_id===id));
 const person=id=>state.contacts.find(c=>c.id===id)?.name||id;
 const links=shares.map(share=>{const url=cfg.apps.frame+'/share/'+share.id;return `<section class="frame-share-existing"><b>${esc(person(share.reviewer_id))}</b><label>Review link<input aria-label="Review link for ${esc(person(share.reviewer_id))}" value="${esc(url)}" readonly></label><div class="frame-share-actions"><button type="button" data-frame-copy="${esc(url)}">${icon('link')} Copy link</button><a href="${esc(url)}" target="_blank">Open review link ↗</a></div></section>`;}).join('');
 const form=pending.length?`<label>Send to<select name="reviewer_id" aria-label="Reviewer">${pending.map(id=>`<option value="${esc(id)}">${esc(person(id))}</option>`).join('')}</select></label><label class="mail-label-check"><input name="allow_downloads" type="checkbox">Allow downloads</label><p>Share this version and its release copy with the selected reviewer.</p>`:'<p>This version has been shared with all requested reviewers.</p>';
 modal('Share for review',`<div class="frame-share-dialog"><p>${esc(v.filename)} · Version ${v.number}</p>${links}${form}<div class="frame-share-existing"><h3>Share files</h3><p>Select the files for one delivery link.</p><button type="button" data-frame="delivery-share">Select files</button></div></div>`,pending.length?'native-share-form':'info-form');
}

document.addEventListener('click',async e=>{
 const replyButton=e.target.closest('[data-frame-reply]'),b=e.target.closest('[data-frame]');if(!replyButton&&!b)return;e.preventDefault();e.stopImmediatePropagation();
 if(replyButton){const p=state.review_projects.find(p=>p.id===frameProject),c=p.comments.find(c=>c.id===replyButton.dataset.frameReply),f=$('#native-review-comment-form');f.elements.parent_id.value=c.id;$('#frame-replying').textContent='Replying to '+c.author;f.elements.body.focus();return;}
 if(b.dataset.frame==='delivery-share')frameDeliveryDialog();
 if(b.dataset.frame==='share')frameShareDialog();if(b.dataset.frame==='play'){const v=$('#review-video');v.paused?v.play():v.pause();}
},true);
document.addEventListener('input',e=>{if(e.target.id==='frame-comment-search'){const at=e.target.selectionStart;frameCommentSearch=e.target.value;render();$('#frame-comment-search').focus();$('#frame-comment-search').setSelectionRange(at,at);}});
document.addEventListener('change',e=>{if(e.target.id==='frame-comment-filter'){frameCommentFilter=e.target.value;render();}if(e.target.id==='frame-comment-sort'){frameCommentSort=e.target.value;render();}if(e.target.id==='frame-range-enabled')$('#native-review-comment-form').elements.end_timecode.hidden=!e.target.checked;});
document.addEventListener('timeupdate',e=>{if(e.target.id==='review-video'){const at=e.target.currentTime;if($('#timecode'))$('#timecode').textContent=frameTimecode(at);if($('#comment-playhead'))$('#comment-playhead').textContent=frameTimecode(at);if($('#scrub'))$('#scrub').value=at;}},true);
document.addEventListener('submit',async e=>{
 const f=e.target;if(!['native-review-comment-form','native-share-form','frame-fields-form'].includes(f.getAttribute('id')))return;e.preventDefault();e.stopImmediatePropagation();const d=Object.fromEntries(new FormData(f));
 try{
  if(f.getAttribute('id')==='native-review-comment-form'){const at=f.elements.timed.checked&&$('#review-video')?$('#review-video').currentTime:null;await act('review.comment',frameProject,{version_id:frameVersion,body:d.body,timecode:at,parent_id:d.parent_id||null,end_timecode:$('#frame-range-enabled').checked&&d.end_timecode!==''?Number(d.end_timecode):null});render();}
  if(f.getAttribute('id')==='native-share-form'){await act('review.share',frameProject,{version_id:frameVersion,reviewer_id:d.reviewer_id,allow_downloads:f.elements.allow_downloads.checked});closeOverlay();render();frameShareDialog();}
  if(f.getAttribute('id')==='frame-fields-form'){d.source_asset_ids=[...f.elements.source_asset_ids.selectedOptions].map(o=>o.value);await act('review.fields.update',frameProject,d);toast('Fields saved');render();}
 }catch(err){toast(err.message);}
},true);

document.addEventListener('input',e=>{if(e.target.id==='frame-search'){const at=e.target.selectionStart;frameLibrarySearch=e.target.value;render();$('#frame-search').focus();$('#frame-search').setSelectionRange(at,at);}});
document.addEventListener('change', e => {
  if (e.target.id !== 'frame-sort') return;
  frameSort = e.target.value;
  render();
});
document.addEventListener('click', e => {
  if (site !== 'frame') return;
  const button = e.target.closest('button');
  if (!button) return;
  const data = button.dataset;
  const project = state.review_projects.find(item => item.id === frameProject);
  if (data.frameArea) {
    frameArea = data.frameArea;
    frameProject = frameVersion = null;
    frameFolder = frameLibrarySearch = '';
  } else if (data.frameProject) {
    frameProject = data.frameProject;
    frameVersion = null;
    frameArea = 'projects';
    frameFolder = frameLibrarySearch = '';
  } else if (data.frameFolder) {
    frameFolder = data.frameFolder;
    frameLibrarySearch = '';
  } else if (data.frameProjectShares !== undefined) {
    frameArea = 'shares';
    frameFolder = '';
  } else if (data.frameLayout) {
    frameLayout = data.frameLayout;
  } else if (data.frameOpen) {
    const opened = state.review_projects.find(item => item.versions.some(version => version.id === data.frameOpen));
    if (!opened) return;
    const version = opened.versions.find(item => item.id === data.frameOpen);
    frameProject = opened.id;
    frameVersion = version.id;
    frameFolder = version.folder_id || '';
    frameLibrarySearch = frameCommentSearch = '';
    frameArea = 'projects';
    frameTab = 'comments';
    frameImageIndex = 0;
    closeOverlay();
  } else if (data.frameFile) {
    const asset = getAsset(data.frameFile);
    if (asset) frameOpenFile(asset);
    return;
  } else if (data.frameActivity !== undefined && project) {
    modal('Activity', `<div class="frame-activity">${[...project.history].reverse().map(entry => `<article><time>${esc(frameDate(entry.created_at))}</time><h3>${esc(entry.event)} · ${esc(entry.actor)}</h3><p>${esc(entry.body)}</p></article>`).join('')}</div>`,'info-form');
    return;
  } else if (data.do === 'notifications') {
    e.stopImmediatePropagation();
    const entries = state.review_projects.flatMap(p => p.comments.map(c => ({id:c.version_id, title:p.name, body:c.author+': '+c.body, at:c.at})));
    entries.sort((a,b) => String(b.at).localeCompare(String(a.at)));
    modal('Notifications', `<div class="frame-activity">${entries.slice(0,25).map(item => `<button data-frame-open="${esc(item.id)}"><strong>${esc(item.title)}</strong><p>${esc(item.body)}</p></button>`).join('') || '<p>No recent activity</p>'}</div>`,'info-form');
    return;
  } else {
    return;
  }
  e.preventDefault();
  e.stopImmediatePropagation();
  render();
}, true);


// File selection creates the asset; release information is edited in project fields.
document.addEventListener('change',async e=>{
 if(e.target.id==='frame-working-upload'){
  const files=[...e.target.files];if(!files.length)return;
  try{await uploadFiles(files);render();toast('Working files uploaded. Select the files for this version and save fields.');}catch(err){toast(err.message);}return;
 }
 if(e.target.id!=='frame-file-upload')return;
 const files=[...e.target.files];if(!files.length)return;const file=files[0];
 const projectId=frameProject,p=state.review_projects.find(p=>p.id===projectId);
 if(!p||busy)return;busy=true;
 $('#overlay').innerHTML=`<div class="modal-shade frame-upload-progress"><section class="frame-transfer" role="status">${icon('upload')}<div><b>Uploading ${files.length} ${files.length===1?'file':'files'}</b><p>${esc(file.name)}</p><progress></progress></div></section></div>`;
 try{
  const ids=await uploadFiles(files);
  await act('review.version.create',projectId,{asset_id:ids[0],asset_ids:ids,destination:frameDestinations(state.review_projects.find(p=>p.id===projectId))[0],caption:''});
  const version=state.review_projects.find(p=>p.id===projectId).versions.find(v=>v.asset_id===ids[0]);
  frameProject=projectId;frameVersion=version.id;frameImageIndex=0;frameTab='fields';closeOverlay();render();
 }catch(err){closeOverlay();toast(err.message);}finally{busy=false;}
});

document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-frame-copy]');if(!b)return;
 try{await navigator.clipboard.writeText(b.dataset.frameCopy);toast('Link copied');}
 catch{toast('Select the review link and copy it to your clipboard');}
});

document.addEventListener('click',e=>{const b=e.target.closest('[data-frame-slide]');if(b){frameImageIndex=Number(b.dataset.frameSlide);render();}});


function nativeDeliveryShare(delivery){
 const files=delivery.assets||delivery.items.flatMap(x=>x.media||[]);
 return `<div class="frame"><header class="frame-top"><a class="frame-logo" href="/">frame.io</a><span>/ ${esc(delivery.project_name||'Shared files')}</span><span class="frame-review-title">Shared with ${esc(delivery.recipient_name||'client')}</span></header><main style="padding:32px;max-width:1300px;margin:auto"><div style="display:flex;justify-content:space-between;align-items:center"><div><h1>Shared files</h1><p>${files.length} files</p></div>${delivery.allow_downloads?`<a class="purple" href="${esc(delivery.download_url)}" download>Download all</a>`:'<span>Downloads disabled</span>'}</div><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:22px;margin-top:24px">${files.map(a=>`<article style="background:#242429;border-radius:7px;padding:16px">${a.kind==='video'?`<video src="${esc(a.url)}" controls preload="metadata" style="width:100%;height:240px;object-fit:contain"></video>`:a.kind==='image'?`<img src="${esc(a.url)}" alt="${esc(a.filename)}" style="width:100%;height:240px;object-fit:contain">`:'<div style="height:120px">Document</div>'}<h3>${esc(a.filename)}</h3></article>`).join('')}</div></main></div>`;
}
function frameDeliveryDialog(){
 const p=state.review_projects.find(x=>x.id===frameProject);if(!p)return;
 const latest=new Map();for(const v of p.versions){if((cfg.review_delivery_destinations || []).includes(v.destination))latest.set(v.destination,v);}
 const choices=[...latest.values()];
 modal('Share files',`<div class="frame-share-dialog"><p>Select the files to include in this share.</p>${choices.map(v=>`<label class="mail-label-check"><input type="checkbox" name="version_ids" value="${esc(v.id)}" checked> ${esc(v.filename)} · Version ${v.number}</label>`).join('')}<label>Recipient<select name="recipient_id">${(cfg.review_delivery_recipients || []).map(r=>`<option value="${esc(r.id)}">${esc(r.name)}</option>`).join('')}</select></label><label class="mail-label-check"><input type="checkbox" name="allow_downloads" checked>Allow downloads</label></div>`,'frame-delivery-form');
}
document.addEventListener('submit',async e=>{if(e.target.id!=='frame-delivery-form')return;e.preventDefault();e.stopImmediatePropagation();const f=e.target;try{const d=await api('/api/review-deliveries',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project_id:frameProject,version_ids:[...f.querySelectorAll('input[name="version_ids"]:checked')].map(x=>x.value),recipient_id:f.elements.recipient_id.value,allow_downloads:f.elements.allow_downloads.checked})});const url=cfg.apps.frame+d.share_path;modal('Share created',`<label>Share link<input value="${esc(url)}" readonly aria-label="Share link"></label><div class="frame-share-actions"><button type="button" data-frame-copy="${esc(url)}">Copy link</button><a href="${esc(url)}" target="_blank">Open share</a></div>`,'info-form');}catch(err){toast(err.message);}},true);
