import {proofRequestUrl} from './folio-proof-links.mjs';
/** A comment must target the exact proof page whose bitmap is ready. */
export function proofPage(proof,index=0){
 const spreads=Array.isArray(proof?.spreads)?proof.spreads:[];
 if((index<0||!spreads.length)&&proof?.has_cover)return {id:'__cover__',index:-1,label:'Cover'};
 if(!spreads.length)return null;
 const at=Math.max(0,Math.min(Number.isInteger(index)?index:0,spreads.length-1));
 return spreads[at]?.id?{...spreads[at],index:at,label:`Spread ${at+1} / ${spreads.length}`}:null;
}
export function proofImageUrl(id,token,page,attempt=0,workspace=''){
 if(!page)return '';
 const suffix=page.index<0?'/cover.jpg':'/spreads/'+encodeURIComponent(page.id)+'.jpg';
 return proofRequestUrl(id,token,workspace,suffix)+(attempt?'&retry='+attempt:'');
}
export function imageStatus(state,key){return state?.key===key?state.status:'loading'}
export function acceptImageResult(previous,currentKey,eventKey,status,width=0,height=0){
 if(eventKey!==currentKey||!['ready','error'].includes(status))return previous;
 return {key:eventKey,status:status==='ready'&&!(width>0&&height>0)?'error':status};
}
export function canAnnotateProof(proof,status,busy=false){return Boolean(proof)&&status==='ready'&&!busy}
export function canRespondToProof(proof,status,busy=false){return proof?.is_current===true&&canAnnotateProof(proof,status,busy)}
