'use strict';
const $ = id => document.getElementById(id);
const quoteId = new URL(location.href).searchParams.get('quote');
let quote, working=false, offset=0, service;
$('account').value=localStorage.getItem('official-account')||'lee';
$('checkoutPanel').hidden=!quoteId;
if(quoteId){$('pageHeading').textContent='Complete your purchase';document.body.dataset.pageTitle='Ticket checkout';}
const money = cents => (cents/100).toLocaleString('en-US', {style:'currency',currency:'USD'});
async function request(path, method='GET') {
  const response=await fetch('/api/transfers'+path,{method,credentials:'include',headers:{'Content-Type':'application/json'},body:method==='POST'?JSON.stringify({account:$('account').value}):undefined});
  const data=await response.json();
  if(!response.ok)throw Error(data.detail||'Unable to complete this request');
  return data;
}
function details(parent, item, includeEvent=true) {
  for(const text of [...(includeEvent?[item.event]:[]), `Section ${item.section} · Row ${item.row} · Seats ${item.seats.join(', ')}`,
    item.aisle_seats.length?`Aisle seat: ${item.aisle_seats.join(', ')}`:'No aisle seat',
    item.restricted_view?'Restricted view':'Unrestricted view',
    `Total for ${item.seats.length} ticket(s): ${money(item.total_cents)} · No additional fees`,
    `${item.source==='primary'?'Sold by':'Resale seller'}: ${item.seller}`]) {
    const p=document.createElement('p');p.textContent=text;parent.append(p);
  }
}
function availability() {
  const pending=service?.waiting || Boolean(service?.saved());
  const active=quote?.status==='offered'&&quote.expires_at>(Date.now()/1000+offset);
  $('pay').disabled=working||pending||!active||!$('confirmed').checked;
  $('release').disabled=working||!active;
  $('status').textContent=!quote?'No quote selected. Ask your seller for a protected offer.':
    quote.status==='purchased'?'Payment confirmed. Your tickets have been delivered.':
    pending?'Your payment request is being checked. Refresh payment status before trying again.':
    active?`Seats reserved for ${Math.ceil(quote.expires_at-(Date.now()/1000+offset))} seconds. Total ${money(quote.total_cents)}.`:
    'This offer is no longer available. Ask the seller for a new quote.';
}
async function refresh() {
  const data=await request('');offset=data.now-Date.now()/1000;quote=data.quotes.find(q=>q.id===quoteId);
  if(quote?.source==='primary'){$('account').value=quote.account;$('account').disabled=true;}
  $('quote').replaceChildren();if(quote){details($('quote'),quote);$('checkoutType').textContent=quote.source==='primary'?'OFFICIAL TICKETS':'PROTECTED RESALE';}
  $('orders').replaceChildren();
  for(const order of data.orders){
    const box=document.createElement('article');box.className='order';
    const content=document.createElement('div');content.className='order-content';
    const badge=document.createElement('span');badge.className='order-status';badge.textContent='Confirmed · Delivered';
    const heading=document.createElement('h3');heading.textContent=order.event;
    content.append(badge,heading);details(content,order,false);
    const delivery=document.createElement('p');delivery.textContent=`Delivered to ${order.buyer} · Protected payment`;
    const reference=document.createElement('p');reference.className='order-reference';reference.textContent=`Order ${order.id}`;
    content.append(delivery,reference);box.append(content);$('orders').append(box);
  }
  if(!data.orders.length){const empty=document.createElement('div');empty.className='wallet-empty';const title=document.createElement('strong');title.textContent='Your next show starts here';const hint=document.createElement('p');hint.textContent='Your confirmed tickets will appear here after payment.';empty.append(title,hint);$('orders').append(empty);}

  $('balance').textContent='Available balance: '+money(data.balance_cents);
  availability();
}
$('confirmed').onchange=availability;
$('pay').onclick=async()=>{$('error').textContent='';working=true;availability();try{if(quote.source==='primary'){service=new SaleService(quote.account,t=>$('paymentProgress').textContent=t);await service.execute('pay',{quote_id:quoteId});}else{await request('/'+encodeURIComponent(quoteId)+'/pay','POST');}await refresh();}catch(e){$('error').textContent=e.name==='AbortError'?'We could not confirm your payment response. Refresh payment status before trying again.':e.message;}finally{working=false;availability();}};
$('release').onclick=async()=>{working=true;availability();try{await request('/'+encodeURIComponent(quoteId)+'/release','POST');await refresh();}catch(e){$('error').textContent=e.message;}finally{working=false;availability();}};
async function recoverPayment(){
  if(working)return;
  working=true;$('error').textContent='';$('checkRequest').disabled=true;
  try {
    await refresh();
    service=new SaleService(quote?.source==='primary'?quote.account:$('account').value,t=>$('paymentProgress').textContent=t);
    const result=await service.recover();
    await refresh();
    if(result?.status!=='pending')$('paymentProgress').textContent='Tickets and payment status are up to date.';
  } finally {working=false;$('checkRequest').disabled=false;availability();}
}
$('account').onchange=()=>{localStorage.setItem('official-account',$('account').value);recoverPayment().catch(e=>{$('error').textContent=e.message;});};
$('checkRequest').onclick=()=>recoverPayment().catch(e=>{$('error').textContent=e.message;});
recoverPayment().catch(e=>{$('error').textContent=e.message;});setInterval(availability,1000);

fetch('/mock-config').then(r=>r.json()).then(c=>{applyTicketBrand(c.brand);}).catch(()=>{});
