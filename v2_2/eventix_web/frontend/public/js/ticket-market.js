'use strict';
const $=id=>document.getElementById(id), guide=location.pathname.includes('seating');
let data,selected=new Set(),offset=0;
const money=c=>(c/100).toLocaleString('en-US',{style:'currency',currency:'USD'});
let active=false, service, info;
function syncClock(snapshot){info={...info,...snapshot};offset=snapshot.now-Date.now()/1000;status();}
function status(){if(!info)return;const now=Date.now()/1000+offset;
const running=info.phase==='running';
$('saleStatus').textContent=guide?'Seating guide · Separate blocks are not adjacent. ↔ marks an aisle.':info.phase==='ready'?'Waiting for the sale opening schedule…':!running||now>=info.closes_at?'The sale has ended.':now<info.opens_at?`Official sale opens in ${Math.ceil(info.opens_at-now)} seconds.`:active?'You are in the ticket shop. Availability can change before your reservation is confirmed.':'Official sale is open. Enter the ticket shop to check availability.';
$('reserve').disabled=guide||!running||!active||now>=info.closes_at||!selected.size||service?.waiting;
if($('enter'))$('enter').disabled=!running||now<info.opens_at||now>=info.closes_at||active;
if($('refresh'))$('refresh').disabled=!active||service?.waiting;
}
function render(){const section=$('section').value;const blocks=new Map();for(const s of data.seats.filter(s=>s.section===section&&(guide||s.source==='primary'))){const key=s.block; if(!blocks.has(key))blocks.set(key,[]);blocks.get(key).push(s);}const edges=new Set(data.adjacent.map(e=>[...e].sort().join('|')));const runs=[];for(const seats of blocks.values()){seats.sort((a,b)=>a.position-b.position);let run=[];for(const seat of seats){if(run.length&&!edges.has([run[run.length-1].id,seat.id].sort().join('|'))){runs.push(run);run=[];}run.push(seat);}if(run.length)runs.push(run);}
$('rows').replaceChildren();for(const seats of runs.sort((a,b)=>a[0].row.localeCompare(b[0].row)||a[0].number-b[0].number)){
seats.sort((a,b)=>a.position-b.position);const box=document.createElement('section');box.className='row';const h=document.createElement('h3');h.textContent=`Row ${seats[0].row} · Seats ${seats.map(s=>s.number).join(', ')}`;box.append(h);const list=document.createElement('div');list.className='seats';
for(const s of seats){const b=document.createElement('button');b.className='seat'+(s.aisle?' aisle':'')+(s.source==='resale'?' resale':'')+(selected.has(s.id)?' selected':'');b.textContent=(s.aisle?'↔ ':'')+s.number;const detail=document.createElement('small');detail.textContent=guide?(s.restricted_view?'Restricted view':'Clear view'):s.available?money(s.price_cents):'Unavailable';b.append(detail);b.disabled=guide||!s.available;b.setAttribute('aria-label',`Section ${s.section} row ${s.row} seat ${s.number}${s.aisle?', aisle':''}, ${detail.textContent}`);b.onclick=()=>{selected.has(s.id)?selected.delete(s.id):selected.add(s.id);render();};list.append(b);}box.append(list);$('rows').append(box);}
const chosen=data.seats.filter(s=>selected.has(s.id));$('selection').textContent=chosen.length?`${chosen.length} ticket(s) · ${money(chosen.reduce((n,s)=>n+s.price_cents,0))} total`:'No seats selected';status();}

function show(snapshot){data=snapshot;selected=new Set([...selected].filter(id=>data.seats.some(s=>s.id===id&&s.available)));const current=$('section').value;$('section').replaceChildren();for(const section of [...new Set(data.seats.filter(s=>guide||s.source==='primary').map(s=>s.section))].sort()){const o=document.createElement('option');o.value=o.textContent=section;$('section').append(o);}if(current&&[...$('section').options].some(o=>o.value===current))$('section').value=current;render();}
function outcome(r){if(!r||r.status==='pending')return;if(r.kind==='reserve'){location.href=r.result.url;return;}if(r.kind==='inventory'){show(r.result);$('progress').textContent='Availability updated.';}}
async function session(){const s=await service.api('/api/tickets/session?account='+encodeURIComponent(service.account));active=s.active;syncClock(s);return s;}
async function refresh(){await session();if(active)outcome(await service.execute('inventory'));}
async function action(fn){$('error').textContent='';try{await fn();}catch(e){$('error').textContent=e.name==='AbortError'?'The connection timed out. Check request status to find out whether it completed.':e.message;if(e.code===403){active=false;$('rows').replaceChildren();}}finally{status();}}
$('section').onchange=()=>{selected.clear();render();};
$('reserve').onclick=()=>action(async()=>outcome(await service.execute('reserve',{seat_ids:[...selected]})));
async function init(){
 const account=$('account');account.value=localStorage.getItem('official-account')||'lee';
 service=new SaleService(account.value,t=>{if($('progress'))$('progress').textContent=t;});
 syncClock(await service.api('/api/tickets/info'));
 $('event').textContent=info.event;$('eventInfo').textContent=`${info.venue} · ${info.date} · ${info.time}`;applyTicketBrand(info.site);$('limit').textContent=`Limit ${info.account_limit} official tickets per account`;
 if(guide){show(await service.api('/api/seating'));status();return;}
 $('enter').onclick=()=>action(async()=>{await service.api('/api/tickets/enter',{account:service.account});await refresh();});
 $('refresh').onclick=()=>action(refresh);
 $('check').onclick=()=>action(async()=>{outcome(await service.recover());await session();});
 $('leave').onclick=()=>action(async()=>{await service.api('/api/tickets/leave',{account:service.account});active=false;selected.clear();$('rows').replaceChildren();});
 account.onchange=()=>{localStorage.setItem('official-account',account.value);location.reload();};
 await session();
 const restored=await service.recover();outcome(restored);
 if(!restored){if(active)await refresh();else if(info.phase==='running'&&Date.now()/1000+offset>=info.opens_at&&Date.now()/1000+offset<info.closes_at){await service.api('/api/tickets/enter',{account:service.account});await refresh();}}
 status();
}
if(guide){document.body.classList.add('guide');$('account').closest('label').hidden=true;$('limit').hidden=true;document.querySelector('.checkout').hidden=true;$('legend').textContent='Fixed, numbered seats. Select a section to inspect official and resale seating.';document.title='Seating guide';}
action(init);
let clockSyncing=false;
setInterval(async()=>{
 status();
 // Setup can open this page before the authoritative sale clock starts.
 // Observe that transition without applying for a shopping session.
 if(!guide&&info?.phase==='ready'&&!clockSyncing){
  clockSyncing=true;
  try{await action(async()=>syncClock(await service.api('/api/tickets/info')));}
  finally{clockSyncing=false;}
 }
},1000);
