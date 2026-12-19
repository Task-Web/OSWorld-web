export function orderedPhotos(assets){
 const rows=[...assets];const ranked=rows.some(a=>Number.isInteger(a.sort_order));
 return rows.sort((a,b)=>ranked?((Number.isInteger(a.sort_order)?a.sort_order:Infinity)-(Number.isInteger(b.sort_order)?b.sort_order:Infinity))||String(a.filename||'').localeCompare(String(b.filename||''),undefined,{numeric:true}):String(a.filename||'').localeCompare(String(b.filename||''),undefined,{numeric:true}));
}
export function presetPhotoOrder(assets,mode){
 const rows=[...assets],names=(a,b)=>String(a.filename||'').localeCompare(String(b.filename||''),undefined,{numeric:true});
 if(mode==='random'){for(let i=rows.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[rows[i],rows[j]]=[rows[j],rows[i]];}return rows;}
 const field=mode.startsWith('taken')?'capture_date':'uploaded_at',desc=mode.endsWith('_desc');
 rows.sort((a,b)=>{if(mode.startsWith('filename'))return(desc?-1:1)*names(a,b);const av=a[field]||a.date_taken||'',bv=b[field]||b.date_taken||'';if(!av||!bv)return av?-1:bv?1:names(a,b);return(desc?-1:1)*String(av).localeCompare(String(bv))||names(a,b)});return rows;
}
export function movePhotoGroup(assets,ids,targetId,setId){
 const rows=orderedPhotos(assets),group=rows.filter(a=>ids.includes(a.id));const target=rows.find(a=>a.id===targetId);
 if(!setId||setId==='all'||!target||target.set_id!==setId||!group.length||group.some(a=>a.set_id!==setId)||ids.includes(targetId))return rows;
 const remaining=rows.filter(a=>!ids.includes(a.id)),at=remaining.findIndex(a=>a.id===targetId);remaining.splice(at,0,...group);return remaining;
}
