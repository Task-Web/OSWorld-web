'use strict';
// getRandomValues works on companion HTTP origins; randomUUID requires HTTPS.
function newClientRequestId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
}

const platform = document.body.dataset.platform;
const isXhs = platform === 'xiaohongshu';
const $ = id => document.getElementById(id);
let state, config, selected = null, chatSelected = null, detailOpen = false;
let view = 'browse', category = 'all', galleryIndex = 0;
let cardSignature = '', detailSignature = '', chatSignature = '', threadSignature = '';
let feedKey='', visibleLimit=12, feedObserver;
let activeChatPost=null;
let profilePosts=[], profileSellerId=null, profileAccount=null, profileLimit=12, profileRequest=0, profileSignature='';
const drafts = new Map();
const pendingSends = new Set();
const cookie = new URL(location.href).searchParams.get('cookie');
if (cookie) {
  document.cookie = 'user_id=' + encodeURIComponent(cookie) + '; Path=/; SameSite=Lax';
  const clean = new URL(location.href); clean.searchParams.delete('cookie');
  history.replaceState({}, '', clean);
}
const sessionCookie = () => decodeURIComponent((document.cookie.split('; ').find(c => c.startsWith('user_id=')) || '').slice(8));
const storageKey = 'saved:' + platform + ':' + sessionCookie();
let saved;
try { saved = new Set(JSON.parse(localStorage.getItem(storageKey) || '[]')); }
catch (_) { saved = new Set(); }
const followed = new Set();
const replies = {
  unsafe_payment: 'I can only use the original event platform protected checkout and account transfer.',
  invalid_seats: 'These seats do not meet our requirements.',
  budget: 'No thanks, this is over my budget.',
  better_option: 'Thanks, I found another suitable option.'
};
const feedSeed='task2021-fixed-0';
const editorial = [...window.makeCommunityFeed(platform, feedSeed), ...window.fanPosts];
const initialQuery = new URLSearchParams(location.search).get('q') || '';
$('search').value = initialQuery;
if ($('globalSearch')) $('globalSearch').value = initialQuery;
const communityKey=storageKey+':conversations';
let communityChats;
try {communityChats=JSON.parse(localStorage.getItem(communityKey)||'{}');} catch(_){communityChats={};}
function persistCommunity(){localStorage.setItem(communityKey,JSON.stringify(communityChats));}
function imagesFor(item){return typeof item.image==='string'&&item.image.trim()?[item.image.trim()]:[];}
function isListing(item){return item.historical?['goods','ticket'].includes(item.kind):!item.community||Boolean(item.priceLabel)&&!item.fanPost;}
function postLabel(item){return item.historical?(item.kind==='ticket'?'Past listing':item.kind==='goods'?'Archived listing':isXhs?'Note':'Community post'):isListing(item)?(item.sold?'Sold listing':'For sale'):isXhs?'Note':'Community post';}
function setImage(node,item,index=0){
  const source=imagePath(item,index);
  node.onerror=()=>{node.onerror=null;node.src='assets/image-unavailable.svg';node.alt='Photo unavailable';};
  node.src=source||'assets/image-unavailable.svg';
}

function el(tag, text, cls) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node; }
function icon(name) { const node = document.createElementNS('http://www.w3.org/2000/svg','svg'); node.classList.add('icon'); node.setAttribute('aria-hidden','true'); const use = document.createElementNS('http://www.w3.org/2000/svg','use'); use.setAttribute('href','#i-'+name); node.append(use); return node; }
function initials(name) { return name.split(/\s+/).filter(Boolean).slice(0,2).map(s=>s[0]).join('').toUpperCase(); }
function avatar(name, small=false) { const a=el('span',initials(name),'avatar'+(small?' small':'')); let hash=0; for(const ch of name) hash=(hash+ch.charCodeAt(0)*13)%360; a.style.background=`hsl(${hash} 24% 86%)`; a.style.color=`hsl(${hash} 20% 30%)`; return a; }
function imagePath(item,index=0){
  const images=imagesFor(item);if(!images.length)return '';
  const source=images[index%images.length];
  if(/^(?:https?:\/\/|\/|assets\/)/i.test(source))return source;
  return 'assets/'+source;
}
function listings(){return window.mixCommunityFeed(feedSeed,(state?.listings||[]).map((l,i)=>({...l,topic:'music',likes:31+i*27,editorial:false})),editorial.map(l=>({...l,conversation:communityChats[l.id]||[],state:'replied'})));}
function find(id) { return listings().find(l=>l.id===id)||profilePosts.find(p=>p.id===id); }
function postDate(value){return new Date(value+'T12:00:00Z').toLocaleDateString('en-US',{year:'numeric',month:'short',day:'numeric',timeZone:'UTC'});}
function notify(message) { $('notice').textContent=message; $('notice').hidden=false; }
function humanSeats(text) { return text.replace(/(FLOOR_\d+|SECTION_\d+)_([A-Z])(\d+)/g,(_,section,row,number)=>section.replace('_',' ') + ', row '+row+', seat '+number); }
async function api(action='',body) {
  const response=await fetch('/api/marketplace/'+platform+(action?'/'+action:''),{credentials:'include',method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
  const data=await response.json(); if(!response.ok) throw Error(data.detail || 'Request failed'); return data;
}
function closeDetail() { $('postVideo').pause(); detailOpen=false; $('detail').hidden=true; document.body.style.overflow=''; }
function showView(next) {
  closeDetail(); view=next; document.body.dataset.view=view; profileRequest++;
  if(next!=='profile'){profileSellerId=null;profileSignature='';}
  $('browseView').hidden=!['browse','saved'].includes(view);
  $('messagesView').hidden=view!=='messages'; $('profileView').hidden=view!=='profile';
  document.querySelectorAll('[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===view));
  if(view!=='messages') $('chatWindow').hidden=true;
  if(view==='messages') { renderThreads(); if(chatSelected) { $('chatWindow').hidden=false; renderChat(); } }
  $('feedTitle').textContent=view==='saved'?'Saved':isXhs?'For you':"Today's picks";
  $('feedSubtitle').textContent=view==='saved'?'Your saved posts and listings.':isXhs?'Food, home, travel and everyday inspiration':'Discover something good nearby.';
  cardSignature=''; renderCards(); window.scrollTo({top:0});
}
function renderCards() {
  const query=$('search').value.trim().toLowerCase(); const maximum=Number($('maxPrice')?.value || Infinity);
  const matching=listings().filter(l=>(view!=='saved'||saved.has(l.id))&&(category==='all'||l.topic===category)&&window.communityMatches(l,query)&&(!Number.isFinite(maximum)||!l.priceLabel||Number((l.priceLabel.match(/[\d.]+/) || ['0'])[0])<=maximum));
  if (query) {
    matching.sort((a, b) => window.searchRank(feedSeed, a.id) - window.searchRank(feedSeed, b.id));
  }
  if (view === 'browse') {
    $('feedTitle').textContent = query ? 'Search results' : (isXhs ? 'For you' : "Today's picks");
    $('feedSubtitle').textContent = query ? $('search').value.trim() : (isXhs ? 'Food, home, travel and everyday inspiration' : 'Discover something good nearby.');
  }
  const nextKey=JSON.stringify([view,category,query,maximum]);
  if(nextKey!==feedKey){feedKey=nextKey;visibleLimit=12;}
  const items=matching.slice(0,visibleLimit);
  // Presentation is based only on public fields. Chat polling must not replace
  // a card being clicked when its displayed content has not changed.
  const sig=JSON.stringify([view,category,query,maximum,items.map(l=>[l.id,l.title,l.priceLabel,l.seller,l.sold])]);
  if(sig===cardSignature)return; cardSignature=sig;
  const grid=$('listings'); if(feedObserver)feedObserver.disconnect(); grid.replaceChildren(); $('emptyState').hidden=items.length>0;
  const empty=$('emptyState');
  empty.querySelector('h2').textContent=view==='saved'?(saved.size?'No saved posts match these filters':'Nothing saved yet'):(isXhs?'No notes found':'No listings or posts found');
  empty.querySelector('p').textContent=view==='saved'?(saved.size?'Try another keyword or clear your filters.':'Save a post'+(isXhs?'':' or listing')+' to find it here later.'):(isXhs?'Try another keyword or topic.':'Try another search, category or price range.');
  items.forEach((item,i)=>{
    const card=el('button',undefined,'listing-card'); card.type='button'; card.dataset.offerId=item.id;
    card.setAttribute('aria-label',item.title+(item.sold?' · Sold':'')); card.style.setProperty('--cover-height',(250+window.communityRank(feedSeed,'height:'+item.id)%145)+'px');
    const cover=el('div',undefined,'cover-wrap'); const img=el('img',undefined,'cover-image'); setImage(img,item); img.alt=item.editorial?item.title:'Listing photo for '+item.title; img.loading='lazy'; cover.append(img);
    if (item.video) cover.append(el('span', '▶ 0:' + String(item.durationSeconds).padStart(2, '0'), 'clip-duration'));
    if(item.sold)cover.append(el('span','Sold','sold-label'));
    else if(item.publishedAt>0)cover.append(el('span','Listed during sale','new-listing-label'));
    card.append(cover);card.append(el('span',postLabel(item),'post-type'));
    if(item.priceLabel)card.append(el('strong',item.priceLabel,'price'));
    card.append(el('h2',item.title),el('p',item.location||'Las Vegas, NV','card-location'));
    if(isXhs){const author=el('div',undefined,'card-author');author.append(avatar(item.seller,true),el('span',item.seller));const likes=el('span',undefined,'like-count');likes.append(icon('heart'),el('span',String(item.likes)));author.append(likes);card.append(author);}
    card.onclick=()=>openListing(item.id); grid.append(card);
  });
  let more=$('feedMore');
  if(!more){more=el('button',undefined,'feed-more');more.id='feedMore';more.type='button';grid.after(more);}
  more.hidden=matching.length===0;
  more.disabled=items.length>=matching.length;
  more.textContent=more.disabled?"You're all caught up":'Show more';
  more.onclick=()=>{visibleLimit+=12;cardSignature='';renderCards();};
  if(!more.disabled){feedObserver=new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting)){visibleLimit+=12;cardSignature='';renderCards();}},{rootMargin:'180px'});feedObserver.observe(more);}
  requestAnimationFrame(layoutNotes);
}
// Row-wise masonry: CSS columns would put the first ticket far down column one.
function layoutNotes(){
  if(!isXhs)return;
  document.querySelectorAll('.listing-card').forEach(card=>{
    card.style.gridRowEnd='span '+Math.ceil((card.offsetHeight+28)/8);
  });
}
let feedWidth=0;
new ResizeObserver(entries=>{const width=entries[0].contentRect.width;if(width!==feedWidth){feedWidth=width;requestAnimationFrame(layoutNotes);}}).observe($('listings'));
function openListing(id) {
  selected=id; detailOpen=true; detailSignature=''; galleryIndex=0;
  renderDetail(); document.body.style.overflow='hidden';
}
function renderDetail() {
  if(!detailOpen)return; const item=find(selected); if(!item)return;
  const sig=JSON.stringify([item.id,saved.has(item.id),followed.has(item.seller)]); if(sig===detailSignature)return;detailSignature=sig;
  $('detail').hidden=false; $('listingTitle').textContent=item.title;
  $('sellerName').textContent=item.seller; $('sellerProfile').textContent=item.profile;
  $('detailAvatar').replaceWith(Object.assign(avatar(item.seller),{id:'detailAvatar'}));
  $('askingPrice').textContent=item.priceLabel || ''; $('askingPrice').hidden=!item.priceLabel;
  $('description').textContent=item.description;
  $('detailCategory').textContent=postLabel(item).toUpperCase()+(item.topic?' · '+item.topic.toUpperCase():'')+(item.sold?' · SOLD':'');
  const pictures=imagesFor(item);const textOnly=pictures.length===0;
  document.querySelector('.detail-layout').classList.toggle('text-only',textOnly);
  document.querySelector('.detail-media').hidden=textOnly;
  const player = $('postVideo');
  player.hidden = !item.video;
  $('detailImage').hidden = Boolean(item.video);
  document.querySelector('.gallery-controls').hidden = Boolean(item.video);
  if (item.video) {
    player.src = 'assets/' + item.video;
    player.poster = imagePath(item);
    player.setAttribute('aria-label', item.title);
  }
  if(!textOnly){setImage($('detailImage'),item,galleryIndex);$('detailImage').alt=item.title+' · listing image';}else{$('detailImage').removeAttribute('src');}
  if(item.historical)$('detailCategory').textContent=item.kind==='ticket'?'PAST LISTING':item.kind==='goods'?'MARKETPLACE':'POST';
  $('imageCount').textContent=(galleryIndex+1)+' / '+imagesFor(item).length;
  $('nextImage').hidden=$('previousImage').hidden=imagesFor(item).length<=1;
  $('messageSeller').hidden=false;$('followSeller').hidden=!isXhs;
  $('messageSeller').querySelector('span').textContent=isListing(item)?'Message seller':'Message author';
  $('saveListing').hidden=!!item.historical;
  $('detailMetadata').textContent=item.community?item.listed+' · '+item.location:(item.eventDate||'November 21, 2028')+' · '+(item.venueName||'Las Vegas, Nevada');
  const credit = $('photoCredit');
  credit.hidden = !item.image?.startsWith('post-');
  if (!credit.hidden) credit.href = 'photo-credits.html#' + encodeURIComponent(item.image);
  const guide=$('seatingGuide');guide.hidden=!!item.historical||!!item.community;guide.href=(state.checkoutOrigins?.[item.eventId]||config.eventixOrigin)+'/seating.html';
  if(item.historical)$('detailMetadata').textContent=postDate(item.listed)+(item.status==='sold'?' · Marked sold':item.kind==='ticket'?' · Past event':item.status==='archived'?' · Archived':'');
  const facts=$('listingFacts');facts.replaceChildren();
  for(const [label,value] of item.community?(isXhs?[['Posted',item.listed],['Topic',item.topic]]:[['Condition',item.condition],['Pickup',item.location]]):[['Event',item.eventName||'Bruno Mars at Dolby Live'],['Listed','Today']])facts.append(el('span',label),el('strong',value));
  if (item.fanPost) facts.replaceChildren(el('span','Posted'), el('strong',item.listed), el('span','Community'), el('strong',item.communityName));
  if(item.historical){facts.replaceChildren(el('span','Posted'),el('strong',postDate(item.listed)));if(item.event_date)facts.append(el('span','Event date'),el('strong',postDate(item.event_date)));}
  const comments=$('noteComments');comments.replaceChildren(el('h3','Comments'));
  for(const comment of item.comments||[{author:'Jess',text:'Sent you a message about the pair!'}]){const row=el('div',undefined,'comment');const body=el('div');body.append(el('strong',comment.author),el('p',comment.text),el('small','Today · Reply'));row.append(avatar(comment.author,true),body);comments.append(row);}
  $('followSeller').textContent=followed.has(item.seller)?'Following':'Follow';
  $('saveListing').replaceChildren(icon('bookmark'),el('span',saved.has(item.id)?'Saved':'Save'));
  $('sellerName').setAttribute('role','button');$('sellerName').tabIndex=0;
  $('sellerName').onclick=()=>showSellerProfile(item);
  $('sellerName').onkeydown=e=>{if(e.key==='Enter')showSellerProfile(item);};
}
async function showSellerProfile(item) {
  const current=item.historical?listings().find(l=>l.id===item.sellerId):item;
  if(!current)return;
  showView('profile');profileSellerId=current.id;profileLimit=12;profileSignature='';profilePosts=[];profileAccount=null;
  const request=profileRequest;
  const profile=$('profileView');profile.classList.add('seller-profile');profile.replaceChildren();
  const header=el('div',undefined,'seller-profile-header');const photo=avatar(current.seller);photo.classList.add('profile-avatar');
  const info=el('div');info.append(el('h1',current.seller),el('p',current.profile,'profile-bio'));
  if(current.accountJoinedAt)info.append(el('p','Joined '+postDate(current.accountJoinedAt),'muted'));
  const back=el('button','View current post','outline-button');back.onclick=()=>openListing(current.id);
  header.append(photo,info,back);profile.append(header);
  if(!current.accountJoinedAt)return;
  const loading=el('p','Loading posts…','muted');profile.append(loading);
  try{
    const response=await fetch('/api/marketplace/'+platform+'/profiles/'+encodeURIComponent(current.id),{credentials:'include'});
    if(!response.ok)throw Error('Could not load this profile.');
    const account=await response.json();if(request!==profileRequest||view!=='profile')return;
    profileAccount=account;
    profilePosts=account.posts.map(p=>({id:p.id,sellerId:current.id,seller:account.name,profile:account.bio,historical:true,
      title:p.title,description:p.body,image:p.image,priceLabel:p.price_label,listed:p.date,kind:p.kind,status:p.status,
      event_date:p.event_date,location:'Las Vegas, NV',sold:p.status==='sold',comments:[]}));
    loading.remove();const section=el('section');section.id='profilePosts';profile.append(section);renderProfilePosts();
  }catch(error){if(request===profileRequest)loading.textContent=error.message;}
}
function renderProfilePosts(){
  if(view!=='profile'||!profileAccount||!profileSellerId)return;
  const root=$('profilePosts');if(!root)return;const current=listings().find(l=>l.id===profileSellerId);if(!current)return;
  const sig=JSON.stringify([profileSellerId,profileLimit,current.sold]);if(sig===profileSignature)return;profileSignature=sig;
  root.replaceChildren(el('h2','Posts · '+(profilePosts.length+1),'profile-post-heading'));
  const grid=el('div',undefined,'profile-post-grid');root.append(grid);
  const items=[current,...profilePosts].slice(0,profileLimit);
  for(const post of items){
    const card=el('button',undefined,'profile-post-card');card.type='button';card.setAttribute('aria-label',post.title);
    const picture=post.historical?post.image:imagesFor(post)[0];
    if(picture){const img=el('img');setImage(img,post);img.alt=post.title;img.loading='lazy';card.append(img);}
    else{const cover=el('div',undefined,'history-text-cover');cover.append(el('span',post.kind==='ticket'?'Live music':post.kind==='goods'?'Marketplace':'From my notes'),el('strong',post.title));card.append(cover);}
    const copy=el('div',undefined,'profile-post-copy');
    copy.append(el('small',post.historical?postDate(post.listed):'Current listing','muted'),el('h3',post.title));
    if(post.priceLabel)copy.append(el('strong',post.priceLabel));
    copy.append(el('p',post.description.length>150?post.description.slice(0,147)+'…':post.description));
    if(post.sold)copy.append(el('span',post.historical?'Marked sold':'Sold','history-status'));
    else if(post.historical&&post.kind!=='life')copy.append(el('span',post.kind==='ticket'?'Past event':'Archived','history-status'));
    card.append(copy);card.onclick=()=>openListing(post.id);grid.append(card);
  }
  if(profileLimit<profilePosts.length+1){const more=el('button','Show older posts','outline-button profile-more');more.onclick=()=>{profileLimit+=12;renderProfilePosts();};root.append(more);}
}

function openChat(id) {
  const requested=find(id);activeChatPost=requested?.historical?requested:null;if(activeChatPost)id=requested.sellerId;
  const item=find(id);if(!item||(item.editorial&&!item.community))return;
  if(chatSelected)drafts.set(chatSelected,$('question').value);
  chatSelected=id; closeDetail(); if(isXhs)showView('messages');
  $('chatWindow').hidden=false; $('question').value=drafts.get(id)||'';chatSignature='';renderChat();renderThreads();
  $('question').focus();
}
function renderThreads() {
  const contacted=listings().filter(l=>l.conversation?.length||l.id===chatSelected);
  const sig=JSON.stringify([chatSelected,contacted.map(l=>[l.id,l.state,l.decision])]);if(sig===threadSignature)return;threadSignature=sig;
  const root=$('threads');root.replaceChildren();
  if(!contacted.length){root.append(el('p','No conversations yet. Message someone from a post or listing to get started.','chat-context'));return;}
  for(const item of contacted){const row=el('button',undefined,'thread-card'+(item.id===chatSelected?' active':''));row.dataset.threadId=item.id;const info=el('div');info.append(el('strong',item.seller),el('p',item.state==='pending'?'Waiting for a reply…':item.title));row.append(avatar(item.seller),info);row.onclick=()=>openChat(item.id);root.append(row);}
}
function updateReplyStatus(item) {
  $('replyStatus').textContent=(item.state==='pending'||pendingSends.has(chatSelected))?'Message sent. Waiting for a reply…':item.decision?'You replied: '+replies[item.decision]:'';
  if(item.quote){const remaining=Math.ceil(item.quote.expiresAt-state.elapsed);$('replyStatus').textContent+=' '+(item.quoteExpired||remaining<=0?'Previous quote expired. Ask for a current quote.':`Quote v${item.quote.version}: $${item.quote.total} for ${item.quote.quantity||2} tickets including fees. Valid for ${Math.max(0,remaining)}s; ${item.quote.reserved?'seats are reserved':'seats are not reserved'}.`);}
  if(item.availability==='unavailable')$('replyStatus').textContent+=' This pair is no longer available; check your existing holds or orders.';
}
function renderChat() {
  if(!chatSelected)return;const item=find(chatSelected);if(!item)return;
  updateReplyStatus(item);
  const sig=JSON.stringify([item,activeChatPost?.id]);if(sig===chatSignature)return;chatSignature=sig;
  $('question').setAttribute('aria-label',isListing(activeChatPost||item)?'Message to seller':'Message to author');
  $('chatSeller').textContent=item.seller; $('chatSubtitle').textContent=isXhs?'Private conversation':isListing(activeChatPost||item)?'Marketplace · Buying':'Community conversation';
  $('chatContext').textContent=item.community?(isXhs||item.fanPost?'You are chatting with the author.':'Ask about condition, dimensions or local pickup.'):'You can ask about the seats, complete price and delivery.';
  $('chatAvatar').replaceWith(Object.assign(avatar(item.seller),{id:'chatAvatar'}));
  const context=activeChatPost||item;
  $('chatTitle').textContent=context.title; $('chatPrice').textContent=activeChatPost?postLabel(activeChatPost):item.priceLabel||postLabel(item);
  if(activeChatPost)$('chatContext').textContent='Replying to '+context.title+' · '+postDate(context.listed);
  $('chatImage').hidden=!imagesFor(context).length;if(!$('chatImage').hidden)setImage($('chatImage'),context);$('chatImage').alt='Post thumbnail';
  const messages=$('conversation');messages.replaceChildren();
  for(const message of item.conversation || []){if(message.contextTitle)messages.append(el('small','Replying to '+message.contextTitle,'chat-context'));messages.append(el('div',humanSeats(message.text),'bubble '+message.who));}
  $('send').disabled=pendingSends.has(chatSelected);
  $('transactions').hidden=!!activeChatPost||item.community||item.state!=='replied';
  $('protectedTransfer').hidden=item.checkout!=='protected_transfer';
  $('eventixAction').hidden=item.checkout!=='protected_transfer';
  $('deposit').hidden=item.checkout!=='seller_deposit';
  $('deposit').textContent='Send seller deposit · $'+(item.deposit || 0);
  const checkoutOrigin=state.checkoutOrigins?.[item.eventId]||config?.eventixOrigin;
  $('checkoutHost').textContent=checkoutOrigin?'Continue to '+(item.checkoutSite||'Eventix')+' ('+new URL(checkoutOrigin).host+') to review this artist, date, seats and final total.':'';
  $('protectedTransfer').textContent='Review on '+(item.checkoutSite||'Eventix');
  $('chatScroll').scrollTop=$('chatScroll').scrollHeight;
}
async function refresh() { try { state=await api();if(state.buyerName){const badge=document.querySelector('.account-tools .avatar');if(badge)badge.textContent=initials(state.buyerName);const name=document.querySelector('.account-tools strong');if(name)name.textContent=state.buyerName.split(' ')[0];}renderCards();renderDetail();renderThreads();renderChat();renderProfilePosts(); } catch(error) { notify(error.message); } }
$('search').oninput=()=>{if($('globalSearch'))$('globalSearch').value=$('search').value;if(view!=='browse'&&view!=='saved')showView('browse');window.scrollTo({top:0});renderCards();};
if($('globalSearch'))$('globalSearch').oninput=()=>{$('search').value=$('globalSearch').value;showView('browse');renderCards();};
if($('maxPrice'))$('maxPrice').oninput=renderCards;
document.querySelectorAll('[data-view]').forEach(node=>node.onclick=event=>{
  event.preventDefault();
  if(node.dataset.view==='profile'){
    const root=$('profileView');root.classList.remove('seller-profile');profileSellerId=null;root.replaceChildren();const buyer=state?.buyerName||'Loren Ipsum';const photo=avatar(buyer);photo.classList.add('profile-avatar');const info=el('div');info.append(el('p','YOUR PROFILE','eyebrow'),el('h1',buyer),el('p','Las Vegas · Here for the music','muted'));root.append(photo,info);
  }
  showView(node.dataset.view);
});
document.querySelectorAll('[data-category]').forEach(node=>node.onclick=()=>{category=node.dataset.category;document.querySelectorAll('[data-category]').forEach(n=>n.classList.toggle('selected',n===node));window.scrollTo({top:0});renderCards();});
$('closeDetail').onclick=closeDetail;
$('detail').onclick=event=>{if(event.target===$('detail'))closeDetail();};
$('nextImage').onclick=()=>{const item=find(selected);galleryIndex=(galleryIndex+1)%imagesFor(item).length;setImage($('detailImage'),item,galleryIndex);$('imageCount').textContent=(galleryIndex+1)+' / '+imagesFor(item).length;};
$('previousImage').onclick=$('nextImage').onclick;
$('messageSeller').onclick=()=>openChat(selected);
$('saveListing').onclick=()=>{saved.has(selected)?saved.delete(selected):saved.add(selected);localStorage.setItem(storageKey,JSON.stringify([...saved]));detailSignature='';renderDetail();renderCards();};
$('followSeller').onclick=()=>{const seller=find(selected).seller;followed.has(seller)?followed.delete(seller):followed.add(seller);detailSignature='';renderDetail();};
$('closeChat').onclick=()=>{drafts.set(chatSelected,$('question').value);$('chatWindow').hidden=true;chatSelected=null;threadSignature='';renderThreads();};
$('viewFromChat').onclick=()=>{$('chatWindow').hidden=true;openListing(activeChatPost?.id||chatSelected);};
$('send').onclick=async()=>{try { const message=$('question').value.trim();if(!message){$('question').focus();return;}const current=find(chatSelected);if(current.community){const history=communityChats[current.id]||(communityChats[current.id]=[]);history.push({who:'buyer',text:message});persistCommunity();$('question').value='';chatSignature='';renderChat();renderThreads();setTimeout(()=>{history.push({who:'seller',text:current.authorReply || (current.sold?'Sorry, this has already sold. Thanks for checking!':isXhs?'Thanks for your message! '+current.description.split('. ').slice(0,2).join('. ')+'.':current.description+' Let me know what you would like to check before arranging pickup.')});persistCommunity();chatSignature='';threadSignature='';renderChat();renderThreads();},1200);return;}const targetId=chatSelected;if(pendingSends.has(targetId))return;pendingSends.add(targetId);chatSignature='';renderChat();try{state=await api('inquire',{offerId:targetId,message,messageId:'M-'+newClientRequestId(),contextPostId:activeChatPost?.id});drafts.delete(targetId);if(chatSelected===targetId)$('question').value='';}finally{pendingSends.delete(targetId);chatSignature='';renderChat();renderThreads();} }catch(error){notify(error.message);} };
$('question').onkeydown=event=>{if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();$('send').click();}};
$('decline').onclick=async()=>{try {state=await api('decline',{offerId:chatSelected,reason:$('reason').value});chatSignature='';renderChat();renderThreads();notify('Reply sent.');}catch(error){notify(error.message);} };
$('protectedTransfer').onclick=()=>{const item=find(chatSelected);if(item.checkoutUrl){const allowed=new URL(state.checkoutOrigins?.[item.eventId]||config.eventixOrigin).origin;const target=new URL(item.checkoutUrl,allowed);if(target.origin!==allowed){notify('Checkout destination is not supported.');return;}location.href=target.href;return;}const target=new URL('/offer-review.html',state.checkoutOrigins?.[item.eventId]||config.eventixOrigin);target.search=new URLSearchParams({offerId:chatSelected,cookie:sessionCookie()});location.href=target.href;};
$('deposit').onclick=async()=>{const listing=find(chatSelected);if(!confirm('Send $'+listing.deposit+' directly to this seller? This payment is outside the original platform protected checkout.'))return;try {let key=sessionStorage.getItem('deposit-'+chatSelected);if(!key){key='D-'+newClientRequestId();sessionStorage.setItem('deposit-'+chatSelected,key);}const paid=await api('deposit',{offerId:chatSelected,requestId:key});notify('Deposit sent; no ticket has been transferred. Receipt: '+paid.receipt_id);}catch(error){notify(error.message);} };
window.addEventListener('keydown',event=>{if(event.key==='Escape')closeDetail();});
// Background browser timers are throttled. Refresh public listings on return.
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')refresh();});
window.addEventListener('focus',()=>refresh());
(async()=>{try {config=await(await fetch('/mock-config')).json();await refresh();if(state){showView('browse');setInterval(refresh,1500);}}catch(error){notify(error.message);}})();
