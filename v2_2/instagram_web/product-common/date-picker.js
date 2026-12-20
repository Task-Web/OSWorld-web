'use strict';
// English product calendar, independent of the operator browser's OS language.
(()=>{
 let target=null,month,year,popup;
 const css=document.createElement('style');css.textContent='.english-date-picker{position:fixed;z-index:1000;width:280px;padding:16px;background:white;color:#303134;border:1px solid #dadce0;border-radius:12px;box-shadow:0 4px 20px #0003;font:13px Arial,sans-serif}.english-date-picker header{display:flex;justify-content:space-between;align-items:center;padding:0 0 12px}.english-date-picker button{border:0;background:none;color:#303134;font:13px Arial,sans-serif;cursor:pointer;border-radius:50%;height:30px}.english-date-picker button:hover{background:#e8f0fe}.english-date-picker header button{width:30px;font-size:19px}.english-date-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:3px;text-align:center}.english-date-grid span{font-size:11px;color:#777;padding:8px 0}.english-date-grid .other-month{color:#aaa}.english-date-grid .selected{background:#1a73e8;color:white}.english-date-picker footer{display:flex;justify-content:space-between;padding-top:12px;border-top:1px solid #eee;margin-top:10px}.english-date-picker footer button{color:#1967d2;padding:0 12px;border-radius:4px}';document.head.append(css);
 const iso=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
 function today(){
  const {studioNow,studioTimezone}=target.dataset;
  if(!studioNow||!studioTimezone)return iso(new Date());
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone:studioTimezone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(studioNow));
  const {year,month,day}=Object.fromEntries(parts.map(part=>[part.type,part.value]));
  return year+'-'+month+'-'+day;
 }
 function close(){popup?.remove();popup=null;target=null;}
 function commit(value){const input=target;close();if(!input)return;Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,value);input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));input.focus();}
 function draw(){
  popup.replaceChildren();const header=document.createElement('header'),label=new Date(year,month,1).toLocaleDateString('en-US',{year:'numeric',month:'long'});header.innerHTML='<button type="button" aria-label="Previous month">‹</button><strong>'+label+'</strong><button type="button" aria-label="Next month">›</button>';header.firstElementChild.onclick=()=>{month--;if(month<0){month=11;year--;}draw();};header.lastElementChild.onclick=()=>{month++;if(month>11){month=0;year++;}draw();};popup.append(header);
  const grid=document.createElement('div');grid.className='english-date-grid';for(const day of ['S','M','T','W','T','F','S']){const span=document.createElement('span');span.textContent=day;grid.append(span);}const first=new Date(year,month,1),offset=first.getDay();for(let i=0;i<42;i++){const date=new Date(year,month,i-offset+1),value=iso(date),button=document.createElement('button');button.type='button';button.textContent=date.getDate();button.setAttribute('aria-label',date.toLocaleDateString('en-US',{year:'numeric',month:'long',day:'numeric'}));button.className=(date.getMonth()!==month?'other-month ':'')+(target.value===value?'selected':'');button.onclick=()=>commit(value);grid.append(button);}popup.append(grid);
  const footer=document.createElement('footer');footer.innerHTML='<button type="button">Clear</button><button type="button">Today</button>';footer.firstElementChild.onclick=()=>commit('');footer.lastElementChild.onclick=()=>commit(today());popup.append(footer);
 }
 document.addEventListener('click',e=>{
  const input=e.target.closest('input[data-english-date="date"]');if(input){if(target===input&&popup)return;close();target=input;const date=/^\d{4}-\d{2}-\d{2}$/.test(input.value)?input.value:today();[year,month]=date.split('-').map(Number);month--;popup=document.createElement('div');popup.className='english-date-picker';popup.setAttribute('role','dialog');popup.setAttribute('aria-label','Choose date');document.body.append(popup);const r=input.getBoundingClientRect();popup.style.left=Math.max(8,Math.min(r.left,innerWidth-295))+'px';popup.style.top=Math.max(8,Math.min(r.bottom+5,innerHeight-355))+'px';draw();return;}
  if(popup&&!e.target.closest('.english-date-picker'))close();
 });
 document.addEventListener('keydown',e=>{if(e.key==='Escape')close();});
})();
