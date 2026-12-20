import {clientProofRequestUrl} from './folio-proof-links.mjs';
import React,{useEffect,useRef,useState} from 'react';
import {useConfirmDialog} from './ConfirmDialog';
import {proofPage,imageStatus,acceptImageResult,canAnnotateProof,canRespondToProof} from './folio-proof-readiness.mjs';

const json=async response=>{let data;try{data=await response.json()}catch{throw Error('The server could not complete this request.')}if(!response.ok)throw Error(data.error||'Please try again.');return data};

export function ClientProofContent({proof,page,src,status,error='',body='',point={x:.5,y:.5},busy=false,onNavigate,onPoint,onBody,onComment,onResponse,onImageResult,onRetry,confirmation}){
 const ready=status==='ready',canInteract=canAnnotateProof(proof,status,busy),canRespond=canRespondToProof(proof,status,busy),count=Array.isArray(proof.spreads)?proof.spreads.length:0;
 return <div className="fw-client-proof">{confirmation}<header><span className="fw-eyebrow">FOLIOWORKS · ALBUM PROOF</span><h1>{proof.album_title}</h1><p>Version {proof.version} · {proof.status?.replaceAll('_',' ')}</p>{!proof.is_current&&<p className="fw-library-error">This is an earlier design. Ask your photographer for the current proof. Comments refer to this version; approval is unavailable.</p>}</header>{error&&<p className="fw-library-error" role="alert">{error}</p>}<main>{page?<>
  <div className={'fw-client-image'+(!ready?' fw-client-image-pending':'')} aria-busy={status==='loading'} onClick={canInteract?onPoint:undefined}>
   <img key={src} src={src} style={{visibility:ready?'visible':'hidden'}} alt={page.index<0?'Album cover':'Spread '+(page.index+1)} onLoad={e=>onImageResult('ready',e.currentTarget.naturalWidth,e.currentTarget.naturalHeight)} onError={()=>onImageResult('error')}/>
   {status==='loading'&&<div className="fw-client-image-message" role="status">Loading {page.index<0?'cover':'spread '+(page.index+1)}…</div>}
   {status==='error'&&<div className="fw-client-image-message"><p role="alert">This proof image could not be loaded. Comments and approval are unavailable until it loads.</p><button onClick={onRetry}>Retry image</button></div>}
   {ready&&<span style={{left:(point.x*100)+'%',top:(point.y*100)+'%'}}>+</span>}
  </div>
  <div className="fw-client-pager">{proof.has_cover&&<button disabled={busy} onClick={()=>onNavigate(-1)}>Cover</button>}<button disabled={busy||page.index<=(proof.has_cover?-1:0)} onClick={()=>onNavigate(page.index-1)}>← Previous</button><span>{page.label}</span><button disabled={busy||page.index>=count-1} onClick={()=>onNavigate(page.index+1)}>Next →</button></div>
  <section><h2>Your comments</h2><p>Click the loaded design to place your comment, then write your feedback. Comments stay with this proof version.</p>{(proof.comments||[]).filter(c=>c.spread_id===page.id).map(c=><article className="fw-client-comment" key={c.id}><strong>{c.author}</strong><p>{c.body}</p><small>{c.resolved?'Resolved':'Open'}</small></article>)}<form onSubmit={e=>{e.preventDefault();if(canInteract)onComment()}}><textarea required disabled={!canInteract} value={body} onChange={e=>onBody(e.target.value)} placeholder="Your feedback on this spread"/><button disabled={!canInteract}>Add comment</button></form></section>
  {proof.is_current&&<section className="fw-client-response"><h2>Review your album</h2><p>Check the cover and all spreads before confirming the design.</p><button disabled={!canRespond} onClick={()=>onResponse('changes_requested')}>Request changes</button><button className="fw-button-primary" disabled={!canRespond} onClick={()=>onResponse('approved')}>Approve this design</button></section>}
 </>:<p className="fw-library-error" role="alert">This proof has no viewable pages. Ask your photographer for a new proof.</p>}</main></div>;
}

export default function ClientProof({id}){
 const confirmation=useConfirmDialog(),params=new URLSearchParams(location.search),token=params.get('token')||'',namespaces=params.getAll('workspace');
 const namespaceQuery=namespaces.map(value=>'workspace='+encodeURIComponent(value)).join('&');
 const [proof,setProof]=useState(null),[index,setIndex]=useState(0),[error,setError]=useState(''),[drafts,setDrafts]=useState({}),[busy,setBusy]=useState(false),[image,setImage]=useState(null),[attempt,setAttempt]=useState(0);
 const requestUrl=suffix=>clientProofRequestUrl(id,location.search,proof,suffix);
 const page=proofPage(proof,index),src=page?requestUrl(page.index<0?'/cover.jpg':'/spreads/'+encodeURIComponent(page.id)+'.jpg')+(attempt?'&retry='+attempt:''):'',currentImage=useRef(src);currentImage.current=src;
 const status=imageStatus(image,src),draft=drafts[page?.id]||{body:'',point:{x:.5,y:.5}};
 const load=async()=>setProof(await json(await fetch(requestUrl(''),{cache:'no-store'})));
 useEffect(()=>{let active=true;setProof(null);setError('');fetch(requestUrl(''),{cache:'no-store'}).then(json).then(value=>{if(active)setProof(value)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[id,token,namespaceQuery]);
 const updateDraft=change=>setDrafts(previous=>({...previous,[page.id]:{...draft,...change}}));
 const send=async payload=>{if(!(payload.type==='respond'?canRespondToProof(proof,status,busy):canAnnotateProof(proof,status,busy)))return;setBusy(true);setError('');try{await json(await fetch(requestUrl('/response'),{method:'POST',headers:{'Content-Type':'application/json','X-Proof-Token':token},body:JSON.stringify(payload)}));if(payload.type==='comment')setDrafts(previous=>({...previous,[payload.spread_id]:{...(previous[payload.spread_id]||{}),body:''}}));await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 if(!proof)return <div className="fw-empty"><h1>Album proof</h1><p>{error||'Opening your design…'}</p></div>;
 return <ClientProofContent proof={proof} page={page} src={src} status={status} error={error} body={draft.body} point={draft.point} busy={busy} confirmation={confirmation.dialog}
  onNavigate={next=>{setIndex(next);setAttempt(0)}}
  onImageResult={(result,width,height)=>setImage(previous=>acceptImageResult(previous,currentImage.current,src,result,width,height))}
  onRetry={()=>setAttempt(previous=>previous+1)} onBody={body=>updateDraft({body})}
  onPoint={e=>{const r=e.currentTarget.getBoundingClientRect();if(r.width>0&&r.height>0)updateDraft({point:{x:(e.clientX-r.left)/r.width,y:(e.clientY-r.top)/r.height}})}}
  onComment={()=>send({type:'comment',spread_id:page.id,...draft.point,body:draft.body})}
  onResponse={async status=>{if(status==='approved'&&!await confirmation.ask({title:'Approve album design?',message:'Approve this complete album design for production?',confirmLabel:'Approve this design'}))return;send({type:'respond',status})}}/>;
}
