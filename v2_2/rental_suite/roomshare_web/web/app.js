'use strict';
const $=id=>document.getElementById(id), esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const FALLBACK_PHOTO='/static/neutral-plan.svg';
let state,photo=0,sort='date',page=1,galleryKeyHandler=null;
const pageSize=24;
const filters={q:'',min:'',max:'',available:'',rental_type:'',property_type:[],verified:false};
const date=x=>x?new Intl.DateTimeFormat('en-AU',{day:'2-digit',month:'short',year:'numeric'}).format(new Date(x)):'Not specified';
const person=id=>state?.people?.find(p=>p.id===id)?.name||'Advertiser';

function cardSnippet(body){
 const cleaned=String(body||'').replace(/Contact\s+[^.\n]+\([^)]+@postbox\.rental\.test\)[^.\n]*\.?\s*/gi,'').trim();
 return cleaned||String(body||'');
}

function sortAds(ads,mode){
 return ads.slice().sort((a,b)=>{
  if(mode==='price')return Number(a.rent_week)-Number(b.rent_week);
  return String(b.updated_at||b.posted_at||'').localeCompare(String(a.updated_at||a.posted_at||''));
 });
}

function results(){
 if(!state||!Array.isArray(state.ads))return [];
 return sortAds(state.ads.filter(a=>{
  const text=[a.title,a.address_text,a.body].join(' ').toLowerCase();
  return (!filters.q||text.includes(filters.q.toLowerCase()))&&(!filters.min||Number(a.rent_week)>=Number(filters.min))&&(!filters.max||Number(a.rent_week)<=Number(filters.max))&&(!filters.available||!a.available_from||a.available_from<=filters.available)&&(!filters.rental_type||a.rental_type===filters.rental_type)&&(!filters.property_type.length||filters.property_type.includes(a.property_type))&&(!filters.verified||a.identity_verified===true);
 }),sort);
}

function adPhotos(a){
 return Array.isArray(a?.photos)?a.photos.filter(Boolean):[];
}

function primaryPhoto(a){
 const raw=adPhotos(a);
 return raw.length?raw[0]:FALLBACK_PHOTO;
}

function galleryPhotos(a){
 const raw=adPhotos(a);
 return raw.length?raw:[FALLBACK_PHOTO];
}

function clearGalleryKeys(){
 if(galleryKeyHandler){
  window.removeEventListener('keydown',galleryKeyHandler);
  galleryKeyHandler=null;
 }
}

function closeFilters(){
 const dlg=$('filters');
 if(dlg&&dlg.open)dlg.close();
 const btn=$('filter-button');
 if(btn)btn.setAttribute('aria-expanded','false');
}

function openFilters(){
 const dlg=$('filters');
 if(!dlg)return;
 count();
 if(!dlg.open)dlg.showModal();
 const btn=$('filter-button');
 if(btn)btn.setAttribute('aria-expanded','true');
}

function navigate(path){
 closeFilters();
 history.pushState({},'',path);
 photo=0;
 render();
 window.scrollTo(0,0);
}

function bindLinks(){
 document.querySelectorAll('a[data-local]').forEach(a=>{
  a.onclick=e=>{
   if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||e.button!==0)return;
   e.preventDefault();
   navigate(a.getAttribute('href'));
  };
 });
}

function render(){
 clearGalleryKeys();
 if(!state)return;
 const path=location.pathname;
 if(path.startsWith('/listing/')){
  const id=decodeURIComponent(path.slice('/listing/'.length));
  const ad=state.ads.find(a=>a.id===id);
  if(!ad){
   $('main').innerHTML='<div class="page empty"><h1>Listing unavailable</h1><a href="/" data-local>Browse available rooms</a></div>';
   bindLinks();
   return;
  }
  detail(ad);
  return;
 }
 if(path==='/user/login'){
  login();
  return;
 }
 browse();
}

function browse(){
 const rows=results();
 const visible=rows.slice(0,page*pageSize);
 $('main').innerHTML='<div class="page browse"><div class="suburb-banner"><span>🇦🇺 Sydney Inner West &amp; Surrounds</span><small>Rooms, studios &amp; private rentals</small></div><div class="eyebrow">Available listings · '+rows.length+'</div><h1>Available rooms &amp; private rentals</h1><div class="sort"><span>SORT</span><button type="button" id="sort-date" class="'+(sort==='date'?'active':'')+'">Date updated ↓</button><button type="button" id="sort-price" class="'+(sort==='price'?'active':'')+'">Price</button></div><div class="cards">'+visible.map(a=>'<a data-local class="card" href="/listing/'+encodeURIComponent(a.id)+'"><div class="card-media"><img src="'+esc(primaryPhoto(a))+'" alt="'+esc(a.title)+'">'+(a.available_from?'<span class="card-badge">Avail '+esc(date(a.available_from))+'</span>':'')+'</div><div class="copy"><div class="eyebrow">'+(a.property_type?esc(a.property_type)+' · ':'Room available · ')+'Listed '+esc(date(a.posted_at))+'</div><h2>'+esc(a.title)+'</h2><div class="addr-line">'+esc(a.address_text)+'</div><p class="excerpt">'+esc(cardSnippet(a.body))+'</p><div class="card-foot"><div class="price">$'+esc(a.rent_week)+' <small>/wk</small></div>'+(a.identity_verified===true?'<span class="verified-pill">✓ Verified</span>':'')+'</div></div></a>').join('')+'</div>'+(rows.length?'':'<p class="empty">No matching listings. Try changing your filters.</p>')+(rows.length>page*pageSize?'<button type="button" id="more-listings">Show more · '+Math.min(page*pageSize,rows.length)+' of '+rows.length+'</button>':'')+'</div>';
 $('sort-date').onclick=()=>{sort='date';browse();};
 $('sort-price').onclick=()=>{sort='price';browse();};
 if($('more-listings'))$('more-listings').onclick=()=>{page++;browse();};
 bindLinks();
}

function detail(a){
 const seller=person(a.contact), rawPhotos=adPhotos(a), photos=galleryPhotos(a), fields=a.details||{};
 if(photo>=photos.length)photo=0;
 $('main').innerHTML='<article class="page">' +
  '<nav class="breadcrumb" aria-label="Breadcrumb"><a data-local href="/">Back to listings</a></nav>' +
  '<div class="eyebrow">Room available · '+esc(a.address_text)+' · Listed by '+esc(seller)+'</div><h1>'+esc(a.title)+'</h1><div class="detail-columns"><div><div class="gallery"><img id="large-photo" src="'+esc(photos[photo])+'" alt="'+esc(a.title)+' — photo '+(photo+1)+'">'+(photos.length>1?'<button type="button" class="prev" aria-label="Previous" title="Previous">‹</button><button type="button" class="next" aria-label="Next" title="Next">›</button>':'')+'<span class="count" id="photo-count">'+(photo+1)+' / '+photos.length+'</span></div><div class="thumbnails">'+rawPhotos.map((p,i)=>'<button type="button" class="'+(i===photo?'active':'')+'" aria-label="Show image '+(i+1)+'" aria-current="'+(i===photo?'true':'false')+'" data-photo="'+i+'"><img src="'+esc(p)+'" alt=""></button>').join('')+'</div><div class="tags">'+(a.facilities||[]).map(t=>'<span class="tag">'+esc(t)+'</span>').join('')+'</div><section class="panel"><h2>About this property</h2><div class="description">'+esc(a.body)+'</div></section>'+(Object.keys(fields).length?'<section class="panel"><h2>Property details</h2><dl class="details-grid">'+Object.entries(fields).map(([k,v])=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(Array.isArray(v)?v.join(', '):v)+'</dd></div>').join('')+'</dl></section>':'')+'</div><aside><section class="panel"><div class="rent">$'+esc(a.rent_week)+' <small>/wk</small></div><dl class="dates"><div><dt>AVAILABLE</dt><dd>'+esc(date(a.available_from))+'</dd></div><div><dt>PUBLISHED</dt><dd>'+esc(date(a.posted_at))+'</dd></div></dl><button type="button" class="orange contact">Contact '+esc(seller)+'</button></section><section class="panel seller"><span class="avatar">'+esc(seller.slice(0,1))+'</span><div><small>LISTED BY</small><strong>'+esc(seller)+'</strong></div></section>'+(a.identity_verified===true?'<div class="verified-box">🛡️ <strong>ID Verified</strong> — '+esc(seller)+' has verified their identity with Roomshare.</div>':'')+'<section id="contact-gate" class="panel contact-gate" hidden><h3>Message '+esc(seller)+'</h3><p>Sign in to use Roomshare in-app chat, or email the advertiser directly using the contact details in <strong>About this property</strong>.</p><a data-local href="/user/login?destination='+encodeURIComponent(a.id)+'">Sign in to Roomshare →</a></section></aside></div></article>';
 const show=i=>{
  photo=(i+photos.length)%photos.length;
  $('large-photo').src=photos[photo];
  $('large-photo').alt=a.title+' — photo '+(photo+1);
  $('photo-count').textContent=(photo+1)+' / '+photos.length;
  document.querySelectorAll('[data-photo]').forEach(b=>{
   const isActive=Number(b.dataset.photo)===photo;
   b.classList.toggle('active',isActive);
   b.setAttribute('aria-current',isActive?'true':'false');
  });
 };
 document.querySelectorAll('[data-photo]').forEach(b=>{b.onclick=()=>show(Number(b.dataset.photo));});
 const prev=document.querySelector('.prev'), next=document.querySelector('.next');
 if(prev)prev.onclick=()=>show(photo-1);
 if(next)next.onclick=()=>show(photo+1);
 if(photos.length>1){
  galleryKeyHandler=e=>{
   const tag=e.target&&e.target.tagName;
   if(tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT'||($('filters')&&$('filters').open))return;
   if(e.key==='ArrowRight'){e.preventDefault();show(photo+1);}
   else if(e.key==='ArrowLeft'){e.preventDefault();show(photo-1);}
  };
  window.addEventListener('keydown',galleryKeyHandler);
 }
 document.querySelector('.contact').onclick=()=>{$('contact-gate').hidden=false;$('contact-gate').scrollIntoView({behavior:'smooth',block:'nearest'});};
 bindLinks();
}

function login(){
 $('main').innerHTML='<section class="page"><form id="login-form" class="login-panel" action="/api/login"><h1>Sign in to Roomshare</h1><label>Email<input type="email" name="email" required autocomplete="username"></label><label>Password<input type="password" name="password" required autocomplete="current-password"></label><button class="orange" type="submit">Sign in</button><p id="login-status" role="status"></p></form></section>';
 $('login-form').onsubmit=async e=>{
  e.preventDefault();
  const f=new FormData(e.target);
  const statusEl=$('login-status');
  statusEl.textContent='Checking account...';
  try{
   const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:String(f.get('email')||''),password:String(f.get('password')||'')})});
   const d=await r.json();
   statusEl.textContent=d.detail||'Sign-in unavailable.';
  }catch(err){
   statusEl.textContent='Unable to reach sign-in service.';
  }
 };
 bindLinks();
}

function count(){
 const n=results().length;
 $('show-results').textContent='Show results '+n;
 $('show-results').setAttribute('aria-label','Show results '+n+' matching listings');
 const activeCount=Object.entries(filters).filter(([k,v])=>k!=='q'&&(Array.isArray(v)?v.length:!!v)).length;
 $('filter-count').textContent=activeCount?' · '+activeCount:'';
}

function readFilters(){
 const f=new FormData($('filter-form'));
 for(const k of ['min','max','available','rental_type'])filters[k]=f.get(k)||'';
 filters.verified=f.has('verified');
 filters.property_type=f.getAll('property_type');
 $('min-range').value=filters.min||0;
 $('max-range').value=filters.max||1500;
 count();
 if(location.pathname==='/')browse();
}

$('property-types').innerHTML=['Backpacker','Dormitory','Flat / Apartment / Unit','House','Farmstay','Caravan','Granny Flat'].map(t=>'<label><input type="checkbox" name="property_type" value="'+esc(t)+'">'+esc(t)+'</label>').join('');
$('min-range').oninput=e=>{$('filter-form').elements.min.value=e.target.value;};
$('max-range').oninput=e=>{$('filter-form').elements.max.value=e.target.value;};
$('filter-button').onclick=openFilters;
document.querySelector('#filters .close').onclick=closeFilters;
$('filters').addEventListener('close',()=>{$('filter-button').setAttribute('aria-expanded','false');});
$('filters').addEventListener('click',e=>{if(e.target===$('filters'))closeFilters();});
$('filter-form').oninput=readFilters;
$('filter-form').onchange=readFilters;
$('filter-form').onreset=()=>setTimeout(readFilters,0);
$('filter-form').onsubmit=e=>{e.preventDefault();readFilters();closeFilters();page=1;navigate('/');};
$('search').onsubmit=e=>{e.preventDefault();filters.q=$('locality').value.trim();page=1;navigate('/');};
window.onpopstate=()=>{closeFilters();photo=0;render();};
bindLinks();

(async()=>{
 try{
  const r=await fetch('/api/state');
  if(!r.ok)throw Error('Listings are temporarily unavailable.');
  state=await r.json();
  render();
  count();
 }catch(e){
  $('status').textContent=e.message;
 }
})();
