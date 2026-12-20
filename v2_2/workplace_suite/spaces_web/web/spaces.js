let spaceView='rooms',spaceDate='',spaceStart='10:00',spaceEnd='11:00',mapFloor='1';
let availabilityQuery=0,roomAvailabilityResults={};
async function loadRoomAvailability(){
 const n=++availabilityQuery,date=spaceDate||S.clock.slice(0,10),start=date+'T'+spaceStart+':00Z',end=date+'T'+spaceEnd+':00Z';
 if(new Date(end)<=new Date(start)){roomAvailabilityResults={};return;}
 const rows=await Promise.all(S.rooms.map(async r=>{try{return await api('/api/spaces/availability?'+new URLSearchParams({room:r.id,start,end}))}catch(e){return {room:r.id,available:null}}}));
 if(n===availabilityQuery)roomAvailabilityResults=Object.fromEntries(rows.map(r=>[r.room,r.available]));
}
function roomAvailability(r){if(directEntry())return {label:'',state:'recorded'};if(S.information_policy){const ok=roomAvailabilityResults[r.id];return ok===true?{label:'Available',state:'free'}:ok===false?{label:'Unavailable for requested time',state:'closed'}:{label:'Select a time to check',state:'closed'}}const start=(spaceDate||S.clock.slice(0,10))+'T'+spaceStart+':00Z',end=(spaceDate||S.clock.slice(0,10))+'T'+spaceEnd+':00Z';if(spaceStart<'08:00'||spaceEnd>'18:00')return {label:'Outside booking hours',state:'closed'};if(!r.active)return {label:'Unavailable',state:'closed'};if(new Date(end)<=new Date(start))return {label:'Invalid time range',state:'closed'};const collision=S.bookings.find(b=>b.room===r.id&&['pending','confirmed'].includes(b.status)&&new Date(b.start)<new Date(end)&&new Date(b.end)>new Date(start));return collision?{label:collision.status==='pending'?'On hold':'Booked',state:collision.status,booking:collision}:{label:'Available',state:'free'}}
function wrapPlanTitle(text,maxChars){
 const words=String(text||'').trim().split(/\s+/),lines=[];
 let cur='';
 for(const w of words){
  if(!cur){cur=w;continue}
  if((cur+' '+w).length<=maxChars)cur+=' '+w;
  else{lines.push(cur);cur=w}
 }
 if(cur)lines.push(cur);
 return lines.slice(0,3);
}
function roomAccent(state){
 return {free:'#16a34a',confirmed:'#dc2626',pending:'#d97706',closed:'#94a3b8',recorded:'#5b4b8a'}[state]||'#64748b';
}
function roomDiagramGraphic(cap,x,top,w,h){
 if(h<30||w<80)return '';
 const padX=16,availW=w-padX*2,availH=h-10,cx=x+w/2,cy=top+availH/2;
 if(cap<=14){
  const tw=Math.min(availW*0.56,88),th=Math.min(availH*0.42,30),tx=cx-tw/2,ty=cy-th/2;
  const perSide=Math.max(2,Math.min(Math.ceil(cap/2),6)),gap=tw/perSide;
  let chairs='';
  for(let i=0;i<perSide;i++){
   const px=tx+gap*i+gap/2-5;
   chairs+=`<rect x="${px.toFixed(1)}" y="${(ty-10).toFixed(1)}" width="10" height="6" rx="2" class="plan-seat"/>`;
   if(i*2+1<cap)chairs+=`<rect x="${px.toFixed(1)}" y="${(ty+th+4).toFixed(1)}" width="10" height="6" rx="2" class="plan-seat"/>`;
  }
  return `<rect x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" width="${tw.toFixed(1)}" height="${th.toFixed(1)}" rx="6" class="plan-table"/>${chairs}`;
 }
 if(cap<=36){
  const rows=cap<=20?2:3,cols=Math.min(Math.ceil(cap/rows),8);
  const rowH=Math.min(20,(availH-6)/rows),cellW=Math.min(20,(availW-8)/cols),gridW=cols*cellW,gridH=rows*rowH;
  const sx=cx-gridW/2,sy=cy-gridH/2;
  let out='';
  for(let r=0;r<rows;r++){
   const ry=sy+r*rowH;
   out+=`<rect x="${sx.toFixed(1)}" y="${ry.toFixed(1)}" width="${(gridW-4).toFixed(1)}" height="5" rx="2" class="plan-table"/>`;
   for(let c=0;c<cols;c++)if(r*cols+c<cap)out+=`<rect x="${(sx+c*cellW+2).toFixed(1)}" y="${(ry+7).toFixed(1)}" width="${Math.max(6,cellW-6).toFixed(1)}" height="5" rx="1.5" class="plan-seat"/>`;
  }
  return out;
 }
 const stageW=Math.min(availW*0.52,108),stageH=8,stageY=top+2;
 const rows=4,cols=Math.min(10,Math.max(6,Math.floor(availW/16)));
 const seatAreaH=availH-stageH-10,rowStep=Math.min(14,seatAreaH/rows),colStep=Math.min(16,(availW-4)/cols);
 const gridW=cols*colStep,sx=cx-gridW/2,sy=stageY+stageH+8;
 let out=`<rect x="${(cx-stageW/2).toFixed(1)}" y="${stageY.toFixed(1)}" width="${stageW.toFixed(1)}" height="${stageH}" rx="3" class="plan-stage"/>`;
 for(let r=0;r<rows;r++){
  for(let c=0;c<cols;c++){
   out+=`<rect x="${(sx+c*colStep+1.5).toFixed(1)}" y="${(sy+r*rowStep).toFixed(1)}" width="${Math.max(6,colStep-4.5).toFixed(1)}" height="6" rx="1.5" class="plan-seat"/>`;
  }
 }
 return out;
}
function planRoomSvg(r,x,y,w,h,doorSide){
 const av=roomAvailability(r),sub=av.label?`${r.capacity} people · ${av.label}`:`${r.capacity} people`;
 const maxChars=Math.max(12,Math.floor((w-24)/9.6));
 const titleLines=wrapPlanTitle(r.name,maxChars);
 const titleSize=titleLines.length>1?16.5:18,lineStep=20;
 const titleStartY=y+28;
 const titleSvg=titleLines.map((ln,idx)=>`<text x="${(x+w/2).toFixed(1)}" y="${(titleStartY+idx*lineStep).toFixed(1)}" text-anchor="middle" class="plan-title" style="font-size:${titleSize}px">${esc(ln)}</text>`).join('');
 const subY=titleStartY+(titleLines.length-1)*lineStep+21;
 const graphicTop=subY+12;
 const graphicH=Math.max(0,(y+h-12)-graphicTop);
 const doorX=Math.round(x+w-46),doorW=28;
 const doorSvg=doorSide==='bottom'
  ?`<path d="M${doorX} ${y+h}h${doorW}" class="plan-door-gap"/><path d="M${doorX} ${y+h}v-22a22 22 0 0 1 22 22" class="plan-door-arc"/>`
  :doorSide==='top'
  ?`<path d="M${doorX} ${y}h${doorW}" class="plan-door-gap"/><path d="M${doorX} ${y}v22a22 22 0 0 0 22 -22" class="plan-door-arc"/>`
  :'';
 return `<g class="plan-room ${av.state}" data-action="room-details" data-id="${esc(r.id)}" tabindex="0" role="button" aria-label="${esc(r.name)}, ${esc(sub)}"><rect class="plan-room-box" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="6"/><rect class="plan-room-accent" x="${(x+2).toFixed(1)}" y="${(y+8).toFixed(1)}" width="4.5" height="${(h-16).toFixed(1)}" rx="2.2" style="fill:${roomAccent(av.state)}"/>${titleSvg}<text x="${(x+w/2).toFixed(1)}" y="${subY.toFixed(1)}" text-anchor="middle" class="plan-secondary">${esc(sub)}</text><g class="plan-furniture">${roomDiagramGraphic(r.capacity,x,graphicTop,w,graphicH)}</g>${doorSvg}</g>`;
}
function planCoreBlock(x,y,w,h,title,subtitle){
 const treads=Array.from({length:6},(_,i)=>`<line x1="${(x+18).toFixed(1)}" y1="${(y+h-62+i*8).toFixed(1)}" x2="${(x+w-18).toFixed(1)}" y2="${(y+h-62+i*8).toFixed(1)}" class="plan-stair-line"/>`).join('');
 return `<g class="plan-core"><rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="6" class="plan-core-box"/><text x="${(x+w/2).toFixed(1)}" y="${(y+34).toFixed(1)}" text-anchor="middle" class="plan-core-title">${esc(title)}</text>${subtitle?`<text x="${(x+w/2).toFixed(1)}" y="${(y+54).toFixed(1)}" text-anchor="middle" class="plan-core-sub">${esc(subtitle)}</text>`:''}${treads}</g>`;
}
function layoutWingRow(list,startX,y,availW,h,doorSide){
 const gap=10,weights=list.map(r=>r.capacity>=60?1.24:r.capacity>=20?1.04:0.94),sumW=weights.reduce((a,b)=>a+b,0);
 const netW=availW-gap*(list.length-1);
 let cx=startX;
 return list.map((r,idx)=>{
  const rw=idx===list.length-1?(startX+availW-cx):(netW*weights[idx]/sumW);
  const svg=planRoomSvg(r,cx,y,rw,h,doorSide);
  cx+=rw+gap;
  return svg;
 }).join('');
}
function floorPlan(){
 if(S.project)return activityFloorPlan();
 const floor=Number(mapFloor),layout=floor===1?[['cedar',32,32,235,186,'bottom'],['maple',281,32,295,186,'bottom'],['auditorium',32,292,544,196,'top']]:[['training-room',32,32,360,210,'bottom'],['studio',406,32,310,210,'bottom']];
 const present=layout.filter(([id])=>S.rooms.some(r=>r.id===id));
 if(!present.length)return activityFloorPlan();
 const H=floor===1?542:350,shellH=H-52;
 return `<svg class="office-floorplan" viewBox="0 0 920 ${H}" role="img" aria-label="${esc(campusName())} floor ${floor} room map"><rect x="14" y="14" width="892" height="${shellH}" rx="10" class="plan-shell"/>${floor===1?`<rect x="26" y="220" width="868" height="70" rx="4" class="plan-corridor"/><line x1="40" y1="255" x2="880" y2="255" class="plan-corridor-axis"/><text x="310" y="260" text-anchor="middle" class="plan-corridor-label">MAIN CORRIDOR · FLOOR 1</text>${planCoreBlock(592,32,298,186,'STAIRS & LIFT','Floor access')}${planCoreBlock(592,292,298,196,'RECEPTION','Main entrance')}`:`<rect x="26" y="244" width="868" height="54" rx="4" class="plan-corridor"/><text x="460" y="276" text-anchor="middle" class="plan-corridor-label">CENTRAL CORRIDOR · FLOOR 2</text>${planCoreBlock(730,32,160,210,'STAIRS','Break area')}`}${present.map(([id,x,y,w,h,door])=>planRoomSvg(S.rooms.find(r=>r.id===id),x,y,w,h,door)).join('')}<text x="20" y="${H-14}" class="plan-footer-text">${esc(campusName())} · Floor ${floor} · Click any room for details and schedule</text><text x="900" y="${H-14}" text-anchor="end" class="plan-footer-text">Room capacities in details</text></svg>`;
}
const bookingStatus=b=>directEntry()&&b.status==='confirmed'?'recorded':b.status;
function spacesPage(){const curDate=spaceDate||S.clock.slice(0,10);const filters=`<div class="space-searchbar"><span class="building-select">${esc(campusName())}</span><label>Date<input type="date" id="space-date" value="${curDate}"></label><label>From<input type="time" id="space-start" value="${spaceStart}"></label><label>To<input type="time" id="space-end" value="${spaceEnd}"></label><span class="help-text">UTC</span>${spaceView==='map'?`<label>Floor<select id="map-floor"><option ${mapFloor==='1'?'selected':''}>1</option><option ${mapFloor==='2'?'selected':''}>2</option></select></label>`:''}</div>`;
 const rooms=S.rooms.filter(r=>match(r)&&r.capacity>=roomFilter.capacity&&(!roomFilter.floor||String(r.floor)===roomFilter.floor)&&(!roomFilter.feature||r.features.includes(roomFilter.feature)));
 const dayBookings=S.bookings.filter(b=>b.owner===S.me.id&&b.start.slice(0,10)===curDate&&['pending','confirmed'].includes(b.status));
 return `<div class="pagehead"><h1>${spaceView==='map'?'Floor map':'Meeting spaces'}</h1>${btn(spaceView==='map'?'Meeting spaces':'Floor map',spaceView==='map'?'space-list':'map')}</div>${filters}${spaceView==='map'?`<div class="map-workspace"><div class="floorplan-canvas">${floorPlan()}${directEntry()?'':'<div class="map-legend"><span class="legend-free">Available</span><span class="legend-booked">Booked</span><span class="legend-held">On hold</span></div>'}</div><aside class="map-agenda"><h3>Your schedule</h3>${dayBookings.map(b=>`<article><small>${esc(b.start.slice(11,16))} – ${esc(b.end.slice(11,16))}</small><h4>${esc(b.title)}</h4><p>${esc(S.rooms.find(r=>r.id===b.room)?.name)}</p>${pill(bookingStatus(b))}${btn('View room','room-details',b.room)}</article>`).join('')||'<p class="help-text">No reservations on your schedule for this day.</p>'}</aside></div>`:`<div class="filters"><label>Minimum capacity <input type="number" min="0" id="capacity-filter" value="${roomFilter.capacity}"></label><label>Floor <select id="floor-filter"><option value="">All floors</option>${[1,2].map(f=>`<option ${String(f)===roomFilter.floor?'selected':''}>${f}</option>`).join('')}</select></label><label>Equipment <select id="feature-filter"><option value="">Any equipment</option>${[...new Set(S.rooms.flatMap(r=>r.features))].map(f=>`<option ${f===roomFilter.feature?'selected':''}>${esc(f)}</option>`).join('')}</select></label></div><div class="space-results">${rooms.map(r=>{let av=roomAvailability(r);return `<article class="space-result"><div class="room-diagram"><svg viewBox="0 0 150 100" aria-hidden="true"><rect x="16" y="14" width="118" height="72" rx="6" fill="#f8f7fc" stroke="#c7c2d6" stroke-width="2"/>${roomDiagramGraphic(r.capacity,16,21,118,68)}</svg></div><div class="room-description"><h2>${esc(r.name)}</h2><p>${esc(campusName())} · Floor ${r.floor} · ${r.capacity} people</p><p class="room-features">${esc(r.features.join(' · '))}</p>${r.approval_required&&!directEntry()?'<small>Request this space · Approval required</small>':''}</div><div class="room-book">${av.label?`<span class="room-state ${av.state}">${av.label}</span>`:''}${(directEntry()||av.state==='free')?btn(r.approval_required&&!directEntry()?'Create request':'Book','book',r.id):''}${btn('View schedule','room-details',r.id)}</div></article>`}).join('')}</div>`}<h2>Reservations</h2>${table(['Event','Room','Date / Time','Status','Actions'],S.bookings.filter(match).sort((a,b)=>a.start.localeCompare(b.start)).map(b=>`<tr><td><strong>${esc(b.title)}</strong><small class="cell-secondary">${esc(name(b.owner))}</small></td><td>${esc(S.rooms.find(r=>r.id===b.room)?.name)}</td><td>${esc(b.start.slice(0,10))}<small class="cell-secondary">${esc(b.start.slice(11,16))} – ${esc(b.end.slice(11,16))} UTC</small></td><td>${pill(bookingStatus(b))}</td><td>${b.owner===S.me.id&&b.status==='confirmed'?btn('Edit / add invitees','booking-edit',b.id):''}${b.owner===S.me.id&&['pending','confirmed'].includes(b.status)?btn('Cancel','booking-cancel',b.id):''}${S.me.roles.includes('facilities')&&b.status==='pending'?btn('Approve','booking-approve',b.id)+btn('Reject','booking-reject',b.id):''}</td></tr>`),'No matching reservations visible to you.')}<h2>Meeting services</h2>${table(['Service','Event','Status','Actions'],S.services.map(r=>`<tr><td>${esc(r.type)}</td><td>${esc(S.bookings.find(b=>b.id===r.booking_id)?.title)}</td><td>${pill(r.status)}</td><td>${S.me.roles.includes('facilities')&&['requested','accepted'].includes(r.status)?['accepted','completed','declined'].map(a=>btn(a,'service-'+a,r.id)).join(''):''}</td></tr>`),'No meeting service records visible to you.')}`;
}
document.addEventListener('change',async e=>{const setters={'space-date':v=>spaceDate=v,'space-start':v=>spaceStart=v,'space-end':v=>spaceEnd=v,'map-floor':v=>mapFloor=v};if(setters[e.target.id]){setters[e.target.id](e.target.value);if(S.information_policy&&!directEntry())await loadRoomAvailability();draw()}});
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('.plan-room'))e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}))});

function activityFloorPlan(){
 const floor=Number(mapFloor),rooms=S.rooms.filter(r=>r.floor===floor),W=940,pad=16,innerX=30,innerW=W-innerX*2;
 if(!rooms.length){
  return `<svg class="office-floorplan" viewBox="0 0 ${W} 240" role="img" aria-label="${esc(campusName())} floor ${floor} directory"><rect x="${pad}" y="14" width="${W-pad*2}" height="184" rx="10" class="plan-shell"/><text x="${W/2}" y="114" text-anchor="middle" class="plan-title">No bookable spaces listed on Floor ${floor}</text><text x="${pad+6}" y="224" class="plan-footer-text">${esc(campusName())} · Floor ${floor} · room directory · not to scale</text></svg>`;
 }
 if(rooms.length===1){
  const H=340,shellH=284;
  return `<svg class="office-floorplan" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(campusName())} floor ${floor} directory"><rect x="${pad}" y="14" width="${W-pad*2}" height="${shellH}" rx="10" class="plan-shell"/><rect x="26" y="222" width="${W-52}" height="62" rx="4" class="plan-corridor"/><line x1="42" y1="253" x2="${W-42}" y2="253" class="plan-corridor-axis"/><text x="${W/2}" y="258" text-anchor="middle" class="plan-corridor-label">CENTRAL CORRIDOR · FLOOR ${floor}</text>${planRoomSvg(rooms[0],innerX,30,570,190,'bottom')}${planCoreBlock(innerX+584,30,innerW-584,190,'STAIRS & LIFT','Service core')}<text x="${pad+6}" y="${H-14}" class="plan-footer-text">${esc(campusName())} · Floor ${floor} · Click any room for details and schedule</text><text x="${W-pad-6}" y="${H-14}" text-anchor="end" class="plan-footer-text">Room directory · not to scale</text></svg>`;
 }
 if(rooms.length<=3){
  const H=366,shellH=310;
  return `<svg class="office-floorplan" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(campusName())} floor ${floor} directory"><rect x="${pad}" y="14" width="${W-pad*2}" height="${shellH}" rx="10" class="plan-shell"/><rect x="26" y="232" width="${W-52}" height="78" rx="4" class="plan-corridor"/><line x1="42" y1="271" x2="${W-42}" y2="271" class="plan-corridor-axis"/><text x="48" y="276" class="plan-wing-tag">WEST ENTRY</text><text x="${W/2}" y="276" text-anchor="middle" class="plan-corridor-label">CENTRAL CORRIDOR · FLOOR ${floor}</text><text x="${W-48}" y="276" text-anchor="end" class="plan-wing-tag">STAIRS &amp; LIFT</text>${layoutWingRow(rooms,innerX,30,innerW,200,'bottom')}<text x="${pad+6}" y="${H-14}" class="plan-footer-text">${esc(campusName())} · Floor ${floor} · Click any room for details and schedule</text><text x="${W-pad-6}" y="${H-14}" text-anchor="end" class="plan-footer-text">Room directory · not to scale</text></svg>`;
 }
 if(rooms.length<=8){
  const split=Math.ceil(rooms.length/2),north=rooms.slice(0,split),south=rooms.slice(split);
  const hasCore=south.length<north.length,coreW=172,H=548,shellH=492;
  const southSvg=hasCore
   ?layoutWingRow(south,innerX,294,innerW-coreW-10,196,'top')+planCoreBlock(innerX+innerW-coreW,294,coreW,196,'LOBBY & STAIRS','Main access')
   :layoutWingRow(south,innerX,294,innerW,196,'top');
  return `<svg class="office-floorplan" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(campusName())} floor ${floor} directory"><rect x="${pad}" y="14" width="${W-pad*2}" height="${shellH}" rx="10" class="plan-shell"/><rect x="26" y="222" width="${W-52}" height="72" rx="4" class="plan-corridor"/><line x1="42" y1="258" x2="${W-42}" y2="258" class="plan-corridor-axis"/><text x="46" y="263" class="plan-wing-tag">NORTH / SOUTH WINGS</text><text x="${W/2}" y="263" text-anchor="middle" class="plan-corridor-label">CENTRAL CORRIDOR · FLOOR ${floor}</text><text x="${W-46}" y="263" text-anchor="end" class="plan-wing-tag">STAIRS &amp; ACCESS</text>${layoutWingRow(north,innerX,30,innerW,190,'bottom')}${southSvg}<text x="${pad+6}" y="${H-14}" class="plan-footer-text">${esc(campusName())} · Floor ${floor} · Click any room for details and schedule</text><text x="${W-pad-6}" y="${H-14}" text-anchor="end" class="plan-footer-text">Room directory · not to scale</text></svg>`;
 }
 const cols=4,rowH=186,rowGap=14,rowsCount=Math.ceil(rooms.length/cols),H=rowsCount*(rowH+rowGap)+74,shellH=H-52;
 const body=Array.from({length:rowsCount},(_,ri)=>layoutWingRow(rooms.slice(ri*cols,(ri+1)*cols),innerX,30+ri*(rowH+rowGap),innerW,rowH,'bottom')).join('');
 return `<svg class="office-floorplan" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(campusName())} floor ${floor} directory"><rect x="${pad}" y="14" width="${W-pad*2}" height="${shellH}" rx="10" class="plan-shell"/>${body}<text x="${pad+6}" y="${H-14}" class="plan-footer-text">${esc(campusName())} · Floor ${floor} · Click any room for details and schedule</text><text x="${W-pad-6}" y="${H-14}" text-anchor="end" class="plan-footer-text">Room directory · not to scale</text></svg>`;
}
