const catalogIconPaths = {
  mail: '<rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="m3.5 6 8.5 7 8.5-7"/>',
  spaces: '<path d="M3 21h18M5 21V4l12-2v19M17 10h3v11M8 7h1m3-1h1M8 11h1m3-1h1M8 15h1m3-1h1"/>',
  visitors: '<rect x="3" y="6" width="18" height="15" rx="2"/><path d="M10 4h4v4h-4zM6 18c0-4 7-4 7 0m2-6h3m-3 4h3"/><circle cx="9.5" cy="12" r="2"/>',
  expenses: '<path d="M5 3l2 1.5L9 3l3 1.5L15 3l2 1.5L19 3v18l-2-1.5-2 1.5-3-1.5L9 21l-2-1.5L5 21zM8 8h8m-8 4h8m-5 4h5"/>'
};

function catalogAppIcon(id) {
  const path = catalogIconPaths[id];
  if (!path) return railIcon('apps');
  return `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
}

function appsPage(){return `<section class="org-apps"><h2>Apps</h2><p class="subtle">Built for your org</p><div class="org-app-grid">${S.app_catalog.map(app=>{const installed=S.app_installs.find(i=>i.app===app.id);return `<article><div class="org-app-icon">${catalogAppIcon(app.id)}</div><h3>${esc(app.name)}</h3><p>${esc(app.id==='mail'?app.description.replace('company mail','organization mail'):app.description)}</p>${installed?`<button data-org-app-open="${app.id}">Open</button><button data-org-app-action="pin" data-id="${app.id}">${installed.pinned?'Unpin':'Pin'}</button><button data-org-app-action="remove" data-id="${app.id}">Remove</button>`:`<button data-org-app-action="install" data-id="${app.id}">Add</button>`}</article>`}).join('')}</div></section>`}
function embeddedAppPage(id){if(!S.app_installs.some(i=>i.app===id))return '<div class="empty-state">This app is not installed.</div>';return `<iframe class="org-app-frame" title="${esc(names[id])}" src="/${encodeURIComponent(id)}?embedded=1"></iframe>`}
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;try{if(b.dataset.orgAppOpen){teamsView='app-'+b.dataset.orgAppOpen;draw()}if(b.dataset.orgAppAction){const app=b.dataset.id,kind=b.dataset.orgAppAction,installed=S.app_installs.find(i=>i.app===app);await act('apps/'+kind,{app,...(kind==='pin'?{pinned:!installed?.pinned}:{})})}}catch(e){toast(e.message)}});
