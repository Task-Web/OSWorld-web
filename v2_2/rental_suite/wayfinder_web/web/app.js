'use strict';
const $=id=>document.getElementById(id), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let state,origin='',destination='',mode='transit',timeMode='now',at='',selecting='',current=null,expanded=false,queryNumber=0,draftMode='now',dialogDirty=false,mapCtrl=null;

const fmt=(value,options)=>new Intl.DateTimeFormat('en-AU',{timeZone:'Australia/Sydney',...options}).format(new Date(value));
const hm=value=>fmt(value,{hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
function dayISO(value){
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Australia/Sydney',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(value));
  return ['year','month','day'].map(k=>parts.find(p=>p.type===k).value).join('-');
}
function localISO(day,hour,minute){
  const probe=new Date(day+'T12:00:00Z');
  const zone=new Intl.DateTimeFormat('en-AU',{timeZone:'Australia/Sydney',timeZoneName:'shortOffset'}).formatToParts(probe).find(p=>p.type==='timeZoneName').value;
  const match=zone.match(/GMT([+-])(\d+)(?::(\d+))?/);
  if(!match)throw Error('Timezone unavailable');
  return day+'T'+hour+':'+minute+':00'+match[1]+match[2].padStart(2,'0')+':'+(match[3]||'00');
}
function serverClock(){
  const candidate=state?.clock||at;
  return candidate&&!Number.isNaN(new Date(candidate).getTime())?candidate:'';
}
const place=id=>state?.journey_locations?.find(p=>p.id===id);

function lineBadge(leg){
  if(leg.mode==='walk')return '<span class="t-badge t-walk">🚶 Walk</span>';
  const ln=String(leg.line||'').trim();
  if(/^T\d/.test(ln))return '<span class="t-badge t-'+esc(ln)+'"><span class="t-circle">T</span>'+esc(ln)+'</span>';
  if(/^M/.test(ln))return '<span class="t-badge t-M"><span class="t-circle">M</span>'+esc(ln)+'</span>';
  if(leg.mode==='bus'||/^\d/.test(ln))return '<span class="t-badge t-bus"><span class="t-circle">B</span>'+esc(ln||'Bus')+'</span>';
  return '<span class="t-badge t-T2"><span class="t-circle">T</span>'+esc(ln||leg.mode)+'</span>';
}

function syncMap(){
  if(!mapCtrl)return;
  mapCtrl.update({
    locations:state?.journey_locations||[],
    originId:origin,
    destinationId:destination,
    current,
    mode,
  });
}

function paintFields(){
  for(const id of ['origin','destination']){
    const p=place(id==='origin'?origin:destination),label=id==='origin'?'Origin':'Destination';
    $(id).lastElementChild.textContent=p?.name||label;
    $(id).setAttribute('aria-label',label+': '+(p?.name||'No location selected'));
  }
  const activeAt=at||serverClock();
  const text=timeMode==='now'||!activeAt?'Leaving now':(timeMode==='arrive'?'Arr ':'Dep ')+hm(activeAt)+', '+fmt(activeAt,{day:'2-digit',month:'short',weekday:'short'});
  $('time').textContent=text+' ⌄';
  $('time').setAttribute('aria-label','Selected time: '+text);
  $('transit').setAttribute('aria-selected',String(mode==='transit'));
  $('walk').setAttribute('aria-selected',String(mode==='walk'));
}

function intro(){
  return '<div class="intro"><h2>Plan your Sydney trip</h2><p>Select an origin and destination to check scheduled Sydney Trains, Metro, bus and walking connections.</p><div class="corridor-pills"><span class="t-badge t-T1"><span class="t-circle">T</span>T1</span><span class="t-badge t-T2"><span class="t-circle">T</span>T2</span><span class="t-badge t-T3"><span class="t-circle">T</span>T3</span><span class="t-badge t-T9"><span class="t-circle">T</span>T9</span><span class="t-badge t-M"><span class="t-circle">M</span>M1</span><span class="t-badge t-bus"><span class="t-circle">B</span>Bus</span></div><p class="intro-tip">Tip: Click any station on the transit diagram or use the search fields above to choose a station or street address.</p></div>';
}

function renderWalkDirections(leg){
  const raw=String(leg.directions||'').trim();
  if(!raw)return '';
  const steps=raw.split(/\n+/).map(s=>s.trim()).filter(Boolean);
  if(!steps.length)return '';
  return '<details class="walk-dirs"><summary>Street directions ('+steps.length+' steps)</summary><ul>'+steps.map(s=>'<li>'+esc(s)+'</li>').join('')+'</ul></details>';
}

function paintResults(){
  const box=$('results');
  $('back').lastElementChild.textContent=expanded?'Back':'Start Over';
  syncMap();
  if(!current){box.innerHTML=intro();return;}
  if(!current.result){box.innerHTML='<div class="no-results"><strong>No matching services found</strong><p>No scheduled connection arrives within your selected window and walking limit. Try adjusting the date, time or mode.</p></div>';return;}
  const r=current.result;
  if(expanded){
    box.innerHTML='<div class="journey-heading"><span>'+esc(fmt(r.depart,{weekday:'short',day:'numeric',month:'short'}))+' · '+hm(r.depart)+' – '+hm(r.arrive)+'</span></div>'+
      r.legs.map(leg=>{
        const ln=String(leg.line||'').trim();
        const cls=leg.mode==='walk'?'leg-walk':(/^T\d/.test(ln)?'leg-'+ln:(/^M/.test(ln)?'leg-M':'leg-bus'));
        const dist=leg.mode==='walk'&&leg.metres?' · '+esc(leg.metres)+' m':'';
        const modeLabel=leg.mode==='walk'?'':(leg.mode==='bus'&&!ln?'':leg.mode.replace('_',' ').replace(/\b\w/g,c=>c.toUpperCase()));
        return '<article class="leg '+esc(cls)+'"><h3>'+lineBadge(leg)+(modeLabel?' <span>'+esc(modeLabel)+'</span>':'')+'</h3>'+
          '<p>Depart <strong>'+esc(leg.from)+'</strong> at <b>'+hm(leg.depart)+'</b></p>'+
          '<p>Arrive <strong>'+esc(leg.to)+'</strong> at <b>'+hm(leg.arrive)+'</b></p>'+
          '<small>'+esc(leg.minutes)+' min'+dist+'</small>'+renderWalkDirections(leg)+'</article>';
      }).join('');
    return;
  }
  const vehicle=r.legs.filter(leg=>leg.mode!=='walk');
  const badges=vehicle.length?vehicle.filter((l,i,a)=>a.findIndex(x=>x.line===l.line&&x.mode===l.mode)===i).map(lineBadge).join(''):'<span class="t-badge t-walk">🚶 Walk</span>';
  box.innerHTML='<div class="updated"><span>Scheduled timetable</span><span>Updated '+hm(current.queried_at)+'</span></div>'+
    '<button type="button" class="result-card" id="open-trip"><span class="daybox">'+esc(fmt(r.depart,{weekday:'short'}))+'<br><small>'+esc(fmt(r.depart,{day:'numeric',month:'short'}))+'</small></span>'+
    '<span class="route-main"><div class="badge-row"><span class="mode-badges">'+badges+'</span></div>'+
    '<div class="route-name">'+esc(r.destination)+'</div>'+
    '<div class="times"><span>'+hm(r.depart)+'</span><span class="duration">'+esc(r.minutes)+' min</span><span>'+hm(r.arrive)+'</span></div>'+
    '<div class="subline">'+esc(r.walking_minutes)+' min walk · '+esc(r.waiting_minutes)+' min wait · '+esc(r.transfers)+' transfer'+(r.transfers===1?'':'s')+'</div></span></button>';
  $('open-trip').onclick=()=>{expanded=true;paintResults();};
}

async function search(){
  paintFields();
  expanded=false;
  if(!origin||!destination){current=null;$('status').textContent='';paintResults();return;}
  if(origin===destination){
    queryNumber++;
    current=null;
    $('status').textContent='Choose a different destination to plan a route.';
    paintResults();
    return;
  }
  const ticket=++queryNumber;
  $('status').textContent='Searching timetable…';
  try{
    if(timeMode==='now'||!serverClock()){
      const clock=await fetch('/api/clock').then(r=>r.json());
      if(clock?.clock){
        if(state)state.clock=clock.clock;
        if(timeMode==='now'||!at)at=clock.clock;
      }
    }
    const queryAt=at||serverClock();
    if(!queryAt)throw Error('Network clock unavailable');
    const body={origin,destination,at:queryAt,arrive_by:timeMode==='arrive',mode};
    const fingerprint=JSON.stringify(body),stored=JSON.parse(sessionStorage.getItem('journey-request')||'null');
    const key=stored?.fingerprint===fingerprint?stored.key:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
    sessionStorage.setItem('journey-request',JSON.stringify({fingerprint,key}));
    const response=await fetch('/api/action/journey',{method:'POST',headers:{'Content-Type':'application/json','idempotency-key':key},body:JSON.stringify(body)});
    const result=await response.json();
    if(!response.ok)throw Error(result.detail||'Unable to find trips');
    if(ticket!==queryNumber)return;
    current=result;
    $('status').textContent='';
    const params=new URLSearchParams({from:origin,to:destination,at:body.at,arriveBy:String(timeMode==='arrive'),mode});
    history.replaceState({},'','/trip-planner/plan?'+params);
    paintResults();
  }catch(error){
    if(ticket!==queryNumber)return;
    $('status').textContent=error.message;
    current=null;
    paintResults();
  }
}

function suggestions(){
  const q=$('location-search').value.trim().toLowerCase();
  const locs=state?.journey_locations||[];
  const list=locs.filter(p=>!q||p.name.toLowerCase().includes(q));
  $('suggestions').innerHTML='<div class="suggestions-heading">'+list.length+' location'+(list.length===1?'':'s')+(q?' matching "'+esc(q)+'"':'')+'</div>'+
    list.map(p=>'<button type="button" class="suggestion" data-place="'+esc(p.id)+'">'+esc(p.name)+'<small>'+((p.type==='stop'||p.type==='station')?'🚉 Station / Stop':'📍 Street Address')+'</small></button>').join('');
  $('suggestions').querySelectorAll('[data-place]').forEach(b=>b.onclick=()=>{
    if(selecting==='origin')origin=b.dataset.place;
    else destination=b.dataset.place;
    $('search').hidden=true;$('planner').hidden=false;$('results').hidden=false;
    selecting='';
    search();
  });
}

for(const id of ['origin','destination']){
  $(id).onclick=()=>{
    selecting=id;
    $('planner').hidden=true;$('results').hidden=true;$('search').hidden=false;
    $('location-search').value='';
    suggestions();
    $('location-search').focus();
  };
}
$('location-search').oninput=suggestions;
$('clear-search').onclick=()=>{$('location-search').value='';suggestions();};
$('close-search').onclick=()=>{$('search').hidden=true;$('planner').hidden=false;$('results').hidden=false;};
$('reverse').onclick=()=>{[origin,destination]=[destination,origin];search();};
for(const value of ['transit','walk'])$(value).onclick=()=>{mode=value;search();};

function reset(){
  queryNumber++;origin='';destination='';current=null;expanded=false;timeMode='now';
  if(state?.clock)at=state.clock;
  $('status').textContent='';$('search').hidden=true;$('planner').hidden=false;$('results').hidden=false;
  history.replaceState({},'','/trip-planner/plan');
  paintFields();paintResults();
  mapCtrl?.resetView();
}
$('clear').onclick=reset;
$('back').onclick=()=>{if(expanded){expanded=false;paintResults();}else reset();};

function populateDateOptions(referenceISO){
  if(!referenceISO||Number.isNaN(new Date(referenceISO).getTime()))return;
  const today=dayISO(referenceISO),base=new Date(today+'T12:00:00Z');
  $('day').innerHTML=Array.from({length:15},(_,i)=>{
    const date=new Date(base);date.setUTCDate(date.getUTCDate()+i);
    const value=dayISO(date);
    return '<option value="'+value+'">'+esc(i===0?'Today ('+fmt(date,{weekday:'short'})+')':i===1?'Tomorrow ('+fmt(date,{weekday:'short'})+')':fmt(date,{day:'2-digit',month:'short',weekday:'short'}))+'</option>';
  }).join('');
}

function setTimeSelects(iso){
  const target=iso&&!Number.isNaN(new Date(iso).getTime())?iso:serverClock();
  if(!target)return;
  $('day').value=dayISO(target);
  if(!$('day').value&&$('day').options.length)$('day').selectedIndex=0;
  const hhmm=hm(target);
  $('hour').value=hhmm.slice(0,2);
  $('minute').value=String(Math.floor(Number(hhmm.slice(3))/5)*5).padStart(2,'0');
}

function draftButtons(){
  document.querySelectorAll('[data-time]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.time===draftMode)));
  document.querySelectorAll('.selects select').forEach(el=>{el.disabled=draftMode==='now';});
  const selectsWrap=document.querySelector('.selects');
  if(selectsWrap)selectsWrap.classList.toggle('is-now',draftMode==='now');
  const hint=$('time-hint');
  if(hint){
    hint.textContent=draftMode==='now'
      ?'Leaving at the current network time. Choose Leave at or Arrive by to schedule a trip.'
      :(draftMode==='arrive'?'Find trips arriving on or before the selected time.':'Find trips departing on or after the selected time.');
  }
}

document.querySelectorAll('[data-time]').forEach(b=>b.onclick=()=>{
  draftMode=b.dataset.time;
  dialogDirty=true;
  draftButtons();
});

for(const id of ['day','hour','minute']){
  $(id).onchange=()=>{
    dialogDirty=true;
  };
}

$('hour').innerHTML=Array.from({length:24},(_,i)=>'<option>'+String(i).padStart(2,'0')+'</option>').join('');
$('minute').innerHTML=Array.from({length:12},(_,i)=>'<option>'+String(i*5).padStart(2,'0')+'</option>').join('');

$('time').onclick=async()=>{
  const dlg=$('date-time');
  dialogDirty=false;
  draftMode=timeMode;
  let baseClock=serverClock();
  if(baseClock){
    populateDateOptions(baseClock);
    setTimeSelects(timeMode==='now'?baseClock:(at||baseClock));
    draftButtons();
    if(!dlg.open)dlg.showModal();
    // Refresh network clock in background without blocking modal open
    fetch('/api/clock').then(r=>r.ok?r.json():null).then(clock=>{
      if(!clock?.clock)return;
      if(state)state.clock=clock.clock;
      if(dlg.open&&!dialogDirty){
        populateDateOptions(clock.clock);
        setTimeSelects(timeMode==='now'?clock.clock:(at||clock.clock));
      }
    }).catch(()=>{});
    return;
  }
  try{
    const clock=await fetch('/api/clock').then(r=>r.ok?r.json():null);
    if(clock?.clock){
      baseClock=clock.clock;
      if(state)state.clock=clock.clock;
      if(!at)at=clock.clock;
    }
  }catch(_){}
  if(baseClock){
    populateDateOptions(baseClock);
    setTimeSelects(timeMode==='now'?baseClock:(at||baseClock));
  }
  draftButtons();
  if(!dlg.open)dlg.showModal();
};

$('close-time').onclick=()=>{if($('date-time').open)$('date-time').close();};
$('date-time').addEventListener('click',e=>{
  if(e.target!==$('date-time'))return;
  const r=$('date-time').getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('date-time').close();
});

$('apply-time').onclick=()=>{
  timeMode=draftMode;
  if(timeMode==='now'){
    const clk=serverClock();
    if(clk)at=clk;
  }else if($('day').value&&$('hour').value&&$('minute').value){
    at=localISO($('day').value,$('hour').value,$('minute').value);
  }
  if($('date-time').open)$('date-time').close();
  search();
};

// Mount interactive Sydney schematic diagram immediately so #map-pane is never blank
if(window.WayfinderMap&&$('map-pane')){
  mapCtrl=window.WayfinderMap.init($('map-pane'),{
    onSelectLocation(placeId,role){
      if(role==='origin')origin=placeId;
      else destination=placeId;
      $('search').hidden=true;$('planner').hidden=false;$('results').hidden=false;
      search();
    },
  });
}

(async()=>{
  try{
    const response=await fetch('/api/state');
    if(!response.ok)throw Error('Trip planner unavailable');
    state=await response.json();
    const params=new URLSearchParams(location.search);
    origin=place(params.get('from'))?params.get('from'):'';
    destination=place(params.get('to'))?params.get('to'):'';
    at=params.get('at')||state.clock;
    mode=params.get('mode')==='walk'?'walk':'transit';
    timeMode=params.get('at')?(params.get('arriveBy')==='true'?'arrive':'leave'):'now';
    populateDateOptions(state.clock);
    setTimeSelects(timeMode==='now'?state.clock:at);
    paintFields();
    paintResults();
    if(origin&&destination)search();
  }catch(error){
    $('status').textContent=error.message;
  }
})();
