import {proofInvitationPath} from './folio-proof-links.mjs';
import {useConfirmDialog} from './ConfirmDialog';
import React, {useEffect, useMemo, useRef, useState, useId} from 'react';
import './folio.css';
import {productionExportAvailability,coverProductionExportAvailability} from './folioProduction';
import FolioCoverControls from './FolioCoverControls';
import {SpreadStyleControls,LayoutControls,FrameStyleControls,TextControls} from './FolioDesignControls';

const arr = value => Array.isArray(value) ? value : Object.values(value || {});
const copy = value => JSON.parse(JSON.stringify(value));
const clamp = (v,min,max) => Math.min(max,Math.max(min,v));
const num = (v,fallback=0) => Number.isFinite(Number(v)) ? Number(v) : fallback;
const folioHome = () => location.hash='/';
const label = value => String(value || '').replaceAll('_',' ');
const media = a => {
  const path = a?.path || a?.url || a?.file_path || '';
  if (/^(https?:|data:|\/media\/)/.test(path)) return path;
  return '/media/' + path.split('/').map(encodeURIComponent).join('/');
};
const thumbnail = a => media(a?.thumbnail||a?.thumbnail_path||a?.preview_path||a?.preview_url?{path:a.thumbnail||a.thumbnail_path||a.preview_path||a.preview_url}:a);
const productSize = album => {
  const s = album?.product?.size_mm || album?.size_mm || [304.8,304.8];
  return [num(s[0],304.8),num(s[1],304.8)];
};
const blankSpread = () => ({id:'spread-'+Date.now().toString(36),title:'',background:'#ffffff',frames:[]});
const normalizeDoc = album => {
  let d = album?.document || album?.layout;
  if (typeof d === 'string') {try {d=JSON.parse(d)} catch {d=null}}
  return d?.spreads?.length ? copy(d) : {spreads:[blankSpread()]};
};
function imageGeometry(frame,asset) {
  const angle=((num(frame.rotation)%360)+360)%360;
  const rotated=angle===90||angle===270;
  const iw=Math.max(1,num(asset?.width,1600)), ih=Math.max(1,num(asset?.height,1200));
  const fit=Math.max(frame.w/(rotated?ih:iw),frame.h/(rotated?iw:ih))*Math.max(1,num(frame.crop?.scale,1));
  const dw=iw*fit,dh=ih*fit,ew=rotated?dh:dw,eh=rotated?dw:dh;
  const cx=frame.x+(frame.w-ew)*num(frame.crop?.x,.5)+ew/2;
  const cy=frame.y+(frame.h-eh)*num(frame.crop?.y,.5)+eh/2;
  return {x:cx-dw/2,y:cy-dh/2,w:dw,h:dh,cx,cy,angle,ew,eh};
}
function SpreadCanvas({spread,album,assets,selected,onSelect,onChange,mode='move',editable=false,onDropAsset,small=false,showGuides=true,pins=[],onPinSelect}) {
  const ref=useRef(null),canvasId=useId().replace(/[^A-Za-z0-9_-]/g,'');
  const [pw,ph]=productSize(album), sw=pw*2;
  const frames=arr(spread?.frames);
  const safe=num(album?.product?.safe_mm,10),bleed=num(album?.product?.bleed_mm,3);
  const drag=(event,frame,kind) => {
    if(!editable || event.button!==0) return;
    event.preventDefault();event.stopPropagation();onSelect?.(frame.id);
    const svg=ref.current, rect=svg.getBoundingClientRect();
    const initial=copy(frame), sx=event.clientX,sy=event.clientY;
    const geometry=imageGeometry(initial,assets.find(a=>a.id===frame.asset_id));
    const move=e=>{
      const dx=(e.clientX-sx)*sw/rect.width,dy=(e.clientY-sy)*ph/rect.height;
      if(kind==='resize') onChange(frame.id,{w:Math.max(8,initial.w+dx),h:Math.max(8,initial.h+dy)});
      else if(mode==='crop') onChange(frame.id,{crop:{...initial.crop,
        x:clamp(num(initial.crop?.x,.5)+(geometry.ew-initial.w>1?-dx/(geometry.ew-initial.w):0),0,1),
        y:clamp(num(initial.crop?.y,.5)+(geometry.eh-initial.h>1?-dy/(geometry.eh-initial.h):0),0,1)}});
      else onChange(frame.id,{x:initial.x+dx,y:initial.y+dy});
    };
    const up=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up)};
    window.addEventListener('pointermove',move);window.addEventListener('pointerup',up);
  };
  return <svg ref={ref} className={'fw-spread'+(small?' fw-spread-small':'')} viewBox={`0 0 ${sw} ${ph}`}
    onPointerDown={()=>editable&&onSelect?.(null)}
    onDragOver={e=>{if(editable)e.preventDefault()}}
    onDrop={e=>{if(!editable)return;e.preventDefault();const id=e.dataTransfer.getData('application/x-folio-asset');if(id)onDropAsset?.(id)}}
    role="img" aria-label={spread?.title||'Album spread'}>
    <rect width={sw} height={ph} fill={spread?.background||'#ffffff'}/>
    {Object.entries(spread.page_backgrounds||{}).map(([side,color])=><rect key={side} x={side==='right'?pw:0} y="0" width={pw} height={ph} fill={color}/>)}
    {spread.background_image&&(()=>{const bg=spread.background_image,a=assets.find(a=>a.id===bg.asset_id),box={x:bg.side==='right'?pw:0,y:0,w:bg.side==='left'||bg.side==='right'?pw:sw,h:ph,crop:bg.crop},g=imageGeometry(box,a),id='fw-bg-'+canvasId;return a&&<g opacity={bg.opacity??1}><defs><clipPath id={id}><rect x={box.x} y="0" width={box.w} height={ph}/></clipPath></defs><image clipPath={`url(#${id})`} href={thumbnail(a)} x={g.x} y={g.y} width={g.w} height={g.h} preserveAspectRatio="none"/></g>})()}

    {frames.map(frame=>{
      const a=assets.find(a=>a.id===frame.asset_id),g=imageGeometry(frame,a);
      const id='fw-clip-'+canvasId+'-'+String(spread.id+'-'+frame.id).replace(/[^a-zA-Z0-9_-]/g,'');
      const active=selected===frame.id&&editable;
      return <g key={frame.id} onPointerDown={e=>drag(e,frame,'move')} className={editable?'fw-frame':''}
        onDragOver={e=>{if(editable)e.preventDefault()}}
        onDrop={e=>{if(!editable)return;e.preventDefault();e.stopPropagation();const assetId=e.dataTransfer.getData('application/x-folio-asset');if(assetId){onSelect?.(frame.id);onDropAsset?.(assetId,frame.id)}}}>
        <defs><clipPath id={id}><rect x={frame.x} y={frame.y} width={frame.w} height={frame.h}/></clipPath></defs>
        <g clipPath={`url(#${id})`}>
          <rect x={frame.x} y={frame.y} width={frame.w} height={frame.h} fill="#e2e5e3"/>
          {a?<image href={thumbnail(a)} x={g.x} y={g.y} width={g.w} height={g.h} preserveAspectRatio="none" transform={`rotate(${g.angle} ${g.cx} ${g.cy})`}/>
            :<text x={frame.x+frame.w/2} y={frame.y+frame.h/2} textAnchor="middle" fontSize="6" fill="#7d4c4c">{frame.asset_id?'Missing image':'Add photograph'}</text>}
        </g>
        {frame.border?.width_pt>0&&<rect x={frame.x+frame.border.width_pt*25.4/144} y={frame.y+frame.border.width_pt*25.4/144} width={Math.max(.1,frame.w-frame.border.width_pt*25.4/72)} height={Math.max(.1,frame.h-frame.border.width_pt*25.4/72)} fill="none" stroke={frame.border.color||'#ffffff'} strokeWidth={frame.border.width_pt*25.4/72}/>}
        {active&&<><rect x={frame.x} y={frame.y} width={frame.w} height={frame.h} fill="none" stroke="#527e74" strokeWidth="1" vectorEffect="non-scaling-stroke"/>
          <rect x={frame.x+frame.w-3} y={frame.y+frame.h-3} width="6" height="6" fill="#527e74" stroke="white" strokeWidth=".5" className="fw-resize" onPointerDown={e=>drag(e,frame,'resize')}/></>}
      </g>
    })}
    {(spread.text_boxes||[]).map(row=><foreignObject key={row.id} x={row.x} y={row.y} width={row.w} height={row.h} pointerEvents="none"><div xmlns="http://www.w3.org/1999/xhtml" style={{width:'100%',height:'100%',overflow:'hidden',whiteSpace:'pre-wrap',fontFamily:row.font==='Sans'?'FolioSans':'FolioSerif',fontSize:(row.font_size_pt||12)*25.4/72,lineHeight:1.35,color:row.color||'#333333',textAlign:row.align||'left'}}>{row.text}</div></foreignObject>)}
    {pins.map((pin,index)=>pin.position&&<g key={pin.id} className="fw-feedback-pin" role="button" tabIndex="0" aria-label={'Open feedback '+(index+1)} onClick={()=>onPinSelect?.(pin.id)} onKeyDown={e=>{if(e.key==='Enter')onPinSelect?.(pin.id)}}>
      <circle cx={clamp(num(pin.position.x,.5),0,1)*sw} cy={clamp(num(pin.position.y,.5),0,1)*ph} r="5.5" fill="#365e50" stroke="white" strokeWidth="1"/>
      <text x={clamp(num(pin.position.x,.5),0,1)*sw} y={clamp(num(pin.position.y,.5),0,1)*ph+1.5} fill="white" textAnchor="middle" fontSize="5" fontFamily="sans-serif">{index+1}</text>
    </g>)}
    {showGuides&&!small&&<g pointerEvents="none">
      <line x1={pw} y1="0" x2={pw} y2={ph} stroke="#353c3a" strokeOpacity=".2" strokeWidth=".5"/>
      <rect x={safe} y={safe} width={Math.max(0,sw-2*safe)} height={Math.max(0,ph-2*safe)} fill="none" stroke="#50786b" strokeOpacity=".3" strokeDasharray="2 2" strokeWidth=".5"/>
      <rect x={bleed} y={bleed} width={Math.max(0,sw-2*bleed)} height={Math.max(0,ph-2*bleed)} fill="none" stroke="#b97161" strokeOpacity=".3" strokeWidth=".4"/>
    </g>}
  </svg>
}

export function ClientProofInvitation({proof,workspace,origin,notify}){
 const path=proofInvitationPath(proof,workspace);
 return <div className="fw-share-proof"><strong>Client proof link</strong><input readOnly aria-label="Client proof invitation link" value={origin+path} onClick={e=>e.currentTarget.select()}/><button onClick={async()=>{try{await navigator.clipboard.writeText(origin+path);notify('Proof link copied.')}catch{notify('Select and copy the invitation link.')}}}>Copy link</button><a target="_blank" rel="noreferrer" href={path}>Open client view ↗</a></div>;
}

export default function Folio({albumId,onBack}) {
  const confirmation=useConfirmDialog();
  const [workspace,setWorkspace]=useState(null),[loadError,setLoadError]=useState('');
  const history=useRef({undo:[],redo:[]}),replacementInput=useRef(null);
  const [activeAlbumId,setActiveAlbumId]=useState(albumId||''),[doc,setDoc]=useState(null),[meta,setMeta]=useState({});
  const [spreadIndex,setSpreadIndex]=useState(0),[selected,setSelected]=useState(null),[tab,setTab]=useState('design');
  const [search,setSearch]=useState(''),[assetRole,setAssetRole]=useState('all'),[mode,setMode]=useState('move');
  const [dirty,setDirty]=useState(false),[metaDirty,setMetaDirty]=useState(false),[busy,setBusy]=useState(''),[toast,setToast]=useState(null);
  const [coverDraft,setCoverDraft]=useState(null),[coverDirty,setCoverDirty]=useState(false),[coverChecks,setCoverChecks]=useState(null);
  const [preflight,setPreflight]=useState(null),[showGuides,setShowGuides]=useState(true),[proofId,setProofId]=useState(''),[focusedComment,setFocusedComment]=useState('');
  const albums=arr(workspace?.albums),allAssets=arr(workspace?.assets),projects=arr(workspace?.projects);
  const album=albums.find(a=>a.id===activeAlbumId)||albums[0];
  const project=projects.find(p=>p.id===album?.project_id);
  const assets=allAssets.filter(a=>a.project_id===album?.project_id);
  const spreads=arr(doc?.spreads),spread=spreads[spreadIndex]||spreads[0];
  const frame=arr(spread?.frames).find(f=>f.id===selected),frameAsset=assets.find(a=>a.id===frame?.asset_id);
  const [pw,ph]=productSize(album);
  const notify=(text,error=false)=>setToast({text,error});
  const load=async()=>{
    const response=await fetch('/api/folio/workspace',{cache:'no-store'});
    if(!response.ok)throw new Error('Workspace could not be loaded ('+response.status+').');
    const data=await response.json();const state=[data,data.state?.data,data.state,data.workspace,data.data].find(value=>value&&Array.isArray(value.albums)&&Array.isArray(value.assets));if(!state)throw new Error('The workspace response does not contain album and photograph collections.');setWorkspace(state);return state;
  };
  useEffect(()=>{load().catch(e=>setLoadError(e.message))},[]);
  useEffect(()=>{if(albumId)setActiveAlbumId(albumId)},[albumId]);
  useEffect(()=>{
    if(!album)return;
    setDoc(normalizeDoc(album));setMeta(copy(album.metadata||{title:album.title||''}));setCoverDraft(copy(album.cover||album.cover_draft||{version:1,template_id:'',material:album.metadata?.cover_material||'linen',background:album.metadata?.cover_color||'#365e50',photo:null,texts:[]}));setCoverDirty(false);setCoverChecks(null);
    history.current={undo:[],redo:[]};setSpreadIndex(0);setSelected(null);setDirty(false);setMetaDirty(false);setPreflight(album.preflight||null);setProofId('');
  },[album?.id]);
  useEffect(()=>{if(toast){const timer=setTimeout(()=>setToast(null),7000);return()=>clearTimeout(timer)}},[toast]);
  const updateDoc=fn=>{setDoc(previous=>{history.current.undo.push(copy(previous));if(history.current.undo.length>50)history.current.undo.shift();history.current.redo=[];return fn(copy(previous))});setDirty(true);setPreflight(null)};
  const undo=()=>{const previous=history.current.undo.pop();if(!previous)return;history.current.redo.push(copy(doc));setDoc(previous);setDirty(true);setPreflight(null)};
  const redo=()=>{const next=history.current.redo.pop();if(!next)return;history.current.undo.push(copy(doc));setDoc(next);setDirty(true);setPreflight(null)};
  const changeFrame=(id,patch)=>updateDoc(d=>{const s=d.spreads.find(s=>s.id===spread.id);s.frames=s.frames.map(f=>f.id===id?{...f,...patch}:f);return d});
  const changeSpread=patch=>updateDoc(d=>{d.spreads=d.spreads.map(s=>s.id===spread.id?{...s,...patch}:s);return d});
  const request=async(type,payload={})=>{
    const response=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type,album_id:album.id,...payload})});
    let data;try{data=await response.json()}catch{throw new Error('The server returned an unreadable response.')}
    if(!response.ok||data.ok===false||data.error)throw new Error(typeof data.error==='string'?data.error:data.message||'This action could not be completed.');
    return data;
  };
  const persist=async()=>{
    if(dirty)await request('album_save',{document:doc});
    if(metaDirty)await request('album_update',{patch:meta});
    if(coverDirty){const result=await request('album_cover_save',{cover:coverDraft});setCoverDraft(result.cover);setCoverChecks(result.cover_preflight);setCoverDirty(false);}
    setDirty(false);setMetaDirty(false);
  };
  const saveCover=async value=>{setBusy('cover');try{if(dirty||metaDirty)await persist();const result=await request('album_cover_save',{cover:value});setCoverDraft(result.cover);setCoverChecks(result.cover_preflight);setCoverDirty(false);const state=await load();setMeta(copy(arr(state.albums).find(a=>a.id===album.id)?.metadata||meta));notify('Cover saved. The current design requires a new client proof.');}catch(e){notify(e.message,true)}finally{setBusy('')}};
  useEffect(()=>{if(!album?.id||tab!=='cover')return;fetch('/api/albums/'+encodeURIComponent(album.id)+'/cover/preflight').then(r=>r.json()).then(setCoverChecks).catch(()=>{});},[album?.id,tab]);
  const perform=async(type)=>{
    setBusy(type);
    try{
      await persist();
      if(type==='save'){await load();notify('Album project saved.');return}
      const result=await request(type);
      const state=await load();const current=arr(state.albums).find(a=>a.id===album.id);
      if(type==='album_preflight'){setPreflight(result.preflight||result.result||result.checks||current?.preflight||result);setTab('production');notify('Preflight completed. Review the checks below.');}
      if(type==='album_publish_proof'){setTab('proofs');setProofId('');notify('A new client proof was published. Client approval is pending.');}
      if(type==='album_submit_order')notify('Print order submitted.');
    }catch(e){notify(e.message,true)}finally{setBusy('')}
  };
  const switchAlbum=async id=>{
    if(id===album.id)return;
    if((dirty||metaDirty||coverDirty)&&!await confirmation.ask({title:'Switch album?',message:'Discard unsaved changes to this album?',confirmLabel:'Discard changes'}))return;
    setActiveAlbumId(id);setTab('design');
    if(location.hash.startsWith('#/albums/'))window.history.replaceState(null,'','#/albums/'+encodeURIComponent(id));
  };
  const placeAsset=(id,target)=>{
    if(!assets.some(a=>a.id===id))return;
    const targetId=target||selected;
    if(targetId){changeFrame(targetId,{asset_id:id});return}
    const newId='frame-'+Date.now().toString(36);
    updateDoc(d=>{const s=d.spreads.find(s=>s.id===spread.id);s.frames.push({id:newId,asset_id:id,x:20,y:20,w:pw-40,h:ph-40,crop:{x:.5,y:.5,scale:1},rotation:0});return d});setSelected(newId);
  };
  const removeFrame=()=>{if(!frame)return;updateDoc(d=>{d.spreads.find(s=>s.id===spread.id).frames=d.spreads.find(s=>s.id===spread.id).frames.filter(f=>f.id!==frame.id);return d});setSelected(null)};
  const moveSpread=direction=>{
    const next=spreadIndex+direction;if(next<0||next>=spreads.length)return;
    updateDoc(d=>{[d.spreads[spreadIndex],d.spreads[next]]=[d.spreads[next],d.spreads[spreadIndex]];return d});setSpreadIndex(next);
  };
  const resolveComment=async(comment)=>{
    setBusy('comment');try{await request('album_resolve_comment',{comment_id:comment.id,resolved:!(comment.resolved||comment.state==='resolved')});await load();notify('Comment status updated.')}catch(e){notify(e.message,true)}finally{setBusy('')}
  };
  const importPhotos=async event=>{const files=Array.from(event.target.files||[]);event.target.value='';if(!files.length)return;setBusy('import');try{for(let start=0;start<files.length;start+=12){const data=new FormData();data.append('project_id',album.project_id);files.slice(start,start+12).forEach(f=>data.append('files',f));const response=await fetch('/api/upload',{method:'POST',body:data});const result=await response.json();if(!response.ok)throw new Error(result.error||'Photographs could not be imported.')}await load();notify(files.length+' photographs imported into this project.')}catch(e){notify(e.message,true)}finally{setBusy('')}};
  const replacePhoto=async event=>{const file=event.target.files?.[0],target=frameAsset;event.target.value='';if(!file||!target)return;setBusy('replace');try{await persist();const data=new FormData();data.append('file',file);const response=await fetch('/api/assets/'+encodeURIComponent(target.id)+'/replace',{method:'POST',body:data}),result=await response.json();if(!response.ok)throw new Error(result.error||'The source photo could not be replaced.');await load();notify(result.unchanged?'The same file is already in the project.':'Photo replaced. All linked albums require a new proof.')}catch(e){notify(e.message,true)}finally{setBusy('')}};
  const filteredAssets=useMemo(()=>assets.filter(a=>(assetRole==='all'||a.role===assetRole)&&(!search||[a.filename,a.title,a.id,a.role].join(' ').toLowerCase().includes(search.toLowerCase()))),[assets,search,assetRole]);
  const proofs=arr(album?.proofs).slice().sort((a,b)=>num(b.version)-num(a.version));
  const currentProof=proofs.find(p=>p.id===proofId)||proofs[0];
  const allComments=[...arr(album?.comments),...proofs.flatMap(p=>arr(p.comments).map(c=>({...c,proof_id:c.proof_id||p.id})))];
  const comments=allComments.filter((c,i,items)=>items.findIndex(x=>x.id===c.id)===i).map(c=>({...c,position:c.position||((c.x!==undefined&&c.y!==undefined)?{x:c.x,y:c.y}:null)}));
  const liveProofDoc=currentProof?.document_snapshot||currentProof?.document||currentProof?.snapshot?.document;
  const proofDoc=typeof liveProofDoc==='string'?(()=>{try{return JSON.parse(liveProofDoc)}catch{return null}})():liveProofDoc;
  const proofSpreads=arr(proofDoc?.spreads);
  const frozenAssets=currentProof?.asset_revision_snapshot||currentProof?.snapshot?.assets||currentProof?.assets;
  const proofAssets=Array.isArray(frozenAssets)?frozenAssets:assets.map(a=>{const frozen=Array.isArray(frozenAssets)?frozenAssets.find(v=>v.id===a.id):frozenAssets?.[a.id];return frozen&&typeof frozen==='object'?{...a,...frozen}:a});
  if(loadError)return <div className="fw-empty"><h1>FolioWorks</h1><p>{loadError}</p><button onClick={()=>location.reload()}>Retry</button></div>;
  if(!workspace||!album||!doc)return <div className="fw-empty"><h1>FolioWorks</h1><p>{workspace?'No albums are linked to this workspace.':'Opening your album workspace…'}</p>{workspace&&<button onClick={onBack}>All projects</button>}</div>;
  const busyLabel=busy==='save'?'Saving…':busy==='album_publish_proof'?'Publishing…':busy==='album_preflight'?'Checking…':busy==='album_submit_order'?'Submitting…':'Working…';
  const projectAlbums=albums.filter(a=>a.project_id===album.project_id);
  const checkItems=arr(preflight?.checks||preflight?.items||preflight?.issues||(Array.isArray(preflight)?preflight:[]));
  const [pageWidth,pageHeight]=productSize(album);
  const productionExport=productionExportAvailability(album,{unsaved:dirty||metaDirty||coverDirty,preflight});
  const coverProductionExport=coverProductionExportAvailability(album,{unsaved:dirty||metaDirty||coverDirty,coverPreflight:coverChecks});
  const fullPpi=frame&&frameAsset?25.4/(imageGeometry(frame,frameAsset).w/Math.max(1,num(frameAsset.width,1))):null;
  return <div className="fw-app">{confirmation.dialog}
    <header className="fw-topbar">
      <div className="fw-brand"><span className="fw-brand-mark">F</span><div>FolioWorks<small>ALBUM DESIGN & PROOFING</small></div></div>
      <button className="fw-studio-link" onClick={async()=>{if((dirty||metaDirty||coverDirty)&&!await confirmation.ask({title:'Leave album?',message:'Leave without saving this album?',confirmLabel:'Leave without saving'}))return;onBack?onBack():folioHome()}}>← All projects</button>
      <div className="fw-project-crumb"><strong>{project?.title||project?.name||project?.client_name||album.project_id}</strong><span>{meta.title||album.title||'Wedding album'}</span></div>
      <div className="fw-top-actions"><span className={'fw-save-state'+((dirty||metaDirty||coverDirty)?' fw-unsaved':'')}>{dirty||metaDirty||coverDirty?'Unsaved changes':'Saved project'}</span><button disabled={!!busy} onClick={()=>perform('save')}>{busy==='save'?busyLabel:'Save project'}</button><button className="fw-button-primary" disabled={!!busy} onClick={()=>perform('album_publish_proof')}>{busy==='album_publish_proof'?busyLabel:'Send proof'}</button></div>
    </header>
    <div className="fw-productbar"><div className="fw-product-tabs">{projectAlbums.map(a=><button key={a.id} className={a.id===album.id?'fw-active':''} onClick={()=>switchAlbum(a.id)}>{a.metadata?.title||a.title||a.product?.name||a.id}<span>{arr(a.document?.spreads).length||a.product?.spread_count||'—'} spreads</span></button>)}</div><div className="fw-view-tabs">{[['design','Design'],['cover','Cover'],['proofs','Proofs & comments'],['production','Production']].map(([id,text])=><button key={id} className={tab===id?'fw-active':''} onClick={()=>setTab(id)}>{text}{id==='proofs'&&comments.some(c=>!c.resolved&&c.state!=='resolved')&&<i/>}</button>)}</div></div>
    {tab==='design'&&<div className="fw-editor">
      <aside className="fw-assets-panel">
        <div className="fw-panel-heading"><h2>Project photographs</h2><span>{assets.length}</span></div>
        <p className="fw-panel-caption">Drag a photo into a frame, or select a frame and click a photograph.</p>
        <input className="fw-search" aria-label="Search project photos" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search filename or label"/>
        <select className="fw-role-filter" aria-label="Filter asset type" value={assetRole} onChange={e=>setAssetRole(e.target.value)}><option value="all">All project photographs</option>{[...new Set(assets.map(a=>a.role).filter(Boolean))].map(role=><option key={role} value={role}>{label(role)}</option>)}</select>
        <div className="fw-asset-grid">{filteredAssets.map(a=><button key={a.id} className={'fw-asset'+(frame?.asset_id===a.id?' fw-asset-selected':'')} title={`${a.filename||a.id} · ${a.width} × ${a.height} · ${label(a.role)} · v${a.version||1}`} draggable onDragStart={e=>{e.dataTransfer.setData('application/x-folio-asset',a.id);e.dataTransfer.effectAllowed='copy'}} onClick={()=>placeAsset(a.id)}>
          <img src={thumbnail(a)} loading="lazy" alt={a.filename||'Project photograph'}/><span>{a.filename||a.title||a.id}</span><small>{label(a.role||'photo')} · v{a.version||1}</small>
        </button>)}</div>
        {!filteredAssets.length&&<p className="fw-panel-caption">No photographs match this filter.</p>}
        <div className="fw-assets-footer"><label className="fw-upload-button">{busy==='import'?'Importing…':'Upload photographs'}<input type="file" multiple accept="image/jpeg,image/png,image/tiff,image/webp" disabled={!!busy} onChange={importPhotos}/></label><p>Imported files are stored in this album project. Uploads do not change your original files.</p></div>
      </aside>
      <main className="fw-design-main">
        <div className="fw-canvas-toolbar"><button aria-label="Undo layout change" disabled={!history.current.undo.length} onClick={undo}>Undo</button><button aria-label="Redo layout change" disabled={!history.current.redo.length} onClick={redo}>Redo</button><div className="fw-segment"><button className={mode==='move'?'fw-active':''} onClick={()=>setMode('move')}>Move frame</button><button className={mode==='crop'?'fw-active':''} onClick={()=>setMode('crop')}>Crop photo</button></div><label><input type="checkbox" checked={showGuides} onChange={e=>setShowGuides(e.target.checked)}/> Guides</label><span>{Math.round(pageWidth/25.4)} × {Math.round(pageHeight/25.4)} in · {spreads.length} spreads</span></div>
        <div className="fw-canvas-scroll"><div className="fw-spread-label"><span>Spread {String(spreadIndex+1).padStart(2,'0')}</span><span>{spread.title||'Untitled spread'}</span></div><div className="fw-canvas-paper"><SpreadCanvas spread={spread} album={album} assets={assets} selected={selected} onSelect={setSelected} onChange={changeFrame} mode={mode} editable showGuides={showGuides} onDropAsset={placeAsset}/></div><div className="fw-guide-key">Dashed green: safe area <span>·</span> dashed red: trim guide <span>·</span> center line: fold</div><div className="fw-canvas-helper">{mode==='crop'?'Drag the photograph inside its frame. Use the zoom control for a tighter crop.':'Drag a frame to position it. Drag its lower-right handle to resize.'}</div></div>
        <div className="fw-filmstrip">{spreads.map((s,i)=><button key={s.id} className={i===spreadIndex?'fw-spread-thumb fw-active':'fw-spread-thumb'} onClick={()=>{setSpreadIndex(i);setSelected(null)}}><SpreadCanvas spread={s} album={album} assets={assets} small/><span>{String(i+1).padStart(2,'0')}</span></button>)}<button className="fw-add-spread" onClick={()=>{updateDoc(d=>{d.spreads.push(blankSpread());return d});setSpreadIndex(spreads.length);setSelected(null)}}>＋<span>Add spread</span></button></div>
      </main>
      <aside className="fw-inspector">
        <section><h2>Spread settings</h2><label>Title<input value={spread.title||''} onChange={e=>changeSpread({title:e.target.value})}/></label><div className="fw-inline-buttons"><button disabled={spreadIndex===0} onClick={()=>moveSpread(-1)}>← Earlier</button><button disabled={spreadIndex===spreads.length-1} onClick={()=>moveSpread(1)}>Later →</button></div><button className="fw-text-danger" disabled={spreads.length<2} onClick={async()=>{if(!await confirmation.ask({title:'Delete spread?',message:'Delete this spread and its image frames? You can undo this change before leaving the editor.',confirmLabel:'Delete spread'}))return;updateDoc(d=>{d.spreads=d.spreads.filter(s=>s.id!==spread.id);return d});setSpreadIndex(Math.max(0,spreadIndex-1));setSelected(null)}}>Delete spread</button></section>
        <SpreadStyleControls spread={spread} assets={assets} selectedPhoto={frame?.asset_id} onChange={changeSpread} onApplyAll={style=>updateDoc(d=>{d.spreads=d.spreads.map(s=>({...s,...copy(style)}));return d})}/>
        <LayoutControls spread={spread} pw={pw} ph={ph} onChange={changeSpread}/>
        <section><h2>{frame?'Selected frame':'Frame inspector'}</h2>{frame?<><div className="fw-selected-photo">{frameAsset&&<img src={thumbnail(frameAsset)} alt="Selected source"/>}<div><strong>{frameAsset?.filename||'Missing source'}</strong><small>{frameAsset?`${frameAsset.width} × ${frameAsset.height} px · v${frameAsset.version||1}`:'Replace this frame image'}</small></div></div><div className="fw-number-grid">{[['x','Left'],['y','Top'],['w','Width'],['h','Height']].map(([key,text])=><label key={key}>{text} <small>mm</small><input type="number" step="0.5" min={key==='w'||key==='h'?8:undefined} value={Number(num(frame[key]).toFixed(1))} onChange={e=>changeFrame(frame.id,{[key]:num(e.target.value)})}/></label>)}</div><label>Crop zoom <b>{num(frame.crop?.scale,1).toFixed(2)}×</b><input type="range" min="1" max="4" step="0.01" value={num(frame.crop?.scale,1)} onChange={e=>changeFrame(frame.id,{crop:{x:.5,y:.5,...frame.crop,scale:num(e.target.value,1)}})}/></label><div className="fw-number-grid">{[['x','Focus X'],['y','Focus Y']].map(([key,text])=><label key={key}>{text}<input type="number" min="0" max="1" step="0.01" value={Number(num(frame.crop?.[key],.5).toFixed(2))} onChange={e=>changeFrame(frame.id,{crop:{x:.5,y:.5,scale:1,...frame.crop,[key]:clamp(num(e.target.value,.5),0,1)}})}/></label>)}</div><div className="fw-inline-buttons"><button onClick={()=>changeFrame(frame.id,{rotation:(num(frame.rotation)+90)%360})}>Rotate 90°</button><button onClick={()=>changeFrame(frame.id,{crop:{x:.5,y:.5,scale:1}})}>Reset crop</button></div>{fullPpi!=null&&<p className={'fw-resolution '+(fullPpi<num(album.product?.min_ppi,240)?'fw-warning':'')}>Approx. {Math.round(fullPpi)} ppi at this crop</p>}<FrameStyleControls frame={frame} onChange={patch=>changeFrame(frame.id,patch)} onLayer={where=>updateDoc(d=>{const s=d.spreads.find(s=>s.id===spread.id),row=s.frames.find(f=>f.id===frame.id);s.frames=s.frames.filter(f=>f.id!==frame.id);where==='front'?s.frames.push(row):s.frames.unshift(row);return d})}/><label className="fw-upload-button">Replace source photo<input ref={replacementInput} type="file" accept="image/jpeg,image/png,image/tiff,image/webp" disabled={!!busy||!frameAsset} onChange={replacePhoto}/></label><p className="fw-panel-caption">Replacement updates every use of this photograph in the project. Published proofs retain their original version.</p><button className="fw-text-danger" onClick={removeFrame}>Remove frame</button></>:<p className="fw-panel-caption">Select a photograph on the spread to adjust its frame and crop. Drop a photograph on an empty spread to add a frame.</p>}</section>
        <TextControls spread={spread} pw={pw} ph={ph} onChange={changeSpread}/>
        <section><h2>Product</h2><label>Product title<input value={meta.title||''} onChange={e=>{setMeta({...meta,title:e.target.value});setMetaDirty(true)}}/></label><p>{label(coverDraft?.material||meta.cover_material||'linen')} cover</p><button onClick={()=>setTab('cover')}>Edit cover artwork</button><p className="fw-panel-caption">{pageWidth.toFixed(1)} × {pageHeight.toFixed(1)} mm per page. Product dimensions are set when the album is created.</p></section>
      </aside>
    </div>}
    {tab==='cover'&&<main className="fw-production"><FolioCoverControls album={album} assets={assets} cover={coverDraft} templates={arr(workspace.cover_templates)} preflight={coverChecks} exportAvailability={coverProductionExport} previewUrl={'/api/albums/'+encodeURIComponent(album.id)+'/cover.jpg?v='+encodeURIComponent(JSON.stringify(album.cover||{}))} onChange={value=>{setCoverDraft(value);setCoverDirty(true)}} onSave={saveCover} onExport={()=>location.assign('/api/albums/'+encodeURIComponent(album.id)+'/cover-production.jpg')} busy={!!busy}/></main>}
    {tab==='proofs'&&<div className="fw-proof-workspace"><main className="fw-proof-main"><div className="fw-proof-heading"><div><span className="fw-eyebrow">CLIENT PROOF</span><h1>{meta.title||album.title||'Album proof'}</h1><p></p></div><select aria-label="Proof version" value={currentProof?.id||''} onChange={e=>{setProofId(e.target.value);setSpreadIndex(0)}}>{proofs.length?proofs.map(p=><option key={p.id} value={p.id}>Version {p.version} · {label(p.status||p.approval||'pending_client')}</option>):<option>No published proof</option>}</select></div>
      {currentProof?<>{currentProof.access_token&&<ClientProofInvitation proof={currentProof} workspace={workspace.workspace_identity} origin={location.origin} notify={notify}/>}<div className="fw-proof-status"><span className={'fw-status fw-status-'+(currentProof.status||'pending_client')}>{label(currentProof.status||currentProof.approval||'pending_client')}</span><span>{currentProof.created_at||currentProof.published_at||''}</span><span>{proofSpreads.length} spreads</span><a href={'/api/albums/'+encodeURIComponent(album.id)+'/proof.pdf?proof='+encodeURIComponent(currentProof.id)} download>Download proof PDF</a></div>{currentProof.cover&&<details className="fw-card"><summary>Cover artwork in this proof</summary><img alt="Frozen cover artwork" style={{width:'100%'}} src={'/api/albums/'+encodeURIComponent(album.id)+'/cover.jpg?proof='+encodeURIComponent(currentProof.id)}/></details>}{proofSpreads.length?<><div className="fw-proof-page"><SpreadCanvas spread={proofSpreads[Math.min(spreadIndex,proofSpreads.length-1)]} album={album} assets={proofAssets} showGuides={false} pins={comments.filter(c=>(!c.proof_id||c.proof_id===currentProof.id)&&c.spread_id===proofSpreads[Math.min(spreadIndex,proofSpreads.length-1)]?.id)} onPinSelect={id=>{setFocusedComment(id);document.getElementById('fw-comment-'+id)?.scrollIntoView({behavior:'smooth',block:'nearest'})}}/></div><div className="fw-proof-pagination"><button disabled={spreadIndex<=0} onClick={()=>setSpreadIndex(i=>i-1)}>← Previous</button><span>Spread {Math.min(spreadIndex+1,proofSpreads.length)} of {proofSpreads.length} · <a target="_blank" rel="noreferrer" href={'/api/albums/'+encodeURIComponent(album.id)+'/spreads/'+encodeURIComponent(proofSpreads[Math.min(spreadIndex,proofSpreads.length-1)].id)+'.jpg?proof='+encodeURIComponent(currentProof.id)}>Rendered preview ↗</a></span><button disabled={spreadIndex>=proofSpreads.length-1} onClick={()=>setSpreadIndex(i=>i+1)}>Next →</button></div><div className="fw-filmstrip fw-proof-strip">{proofSpreads.map((s,i)=><button key={s.id} className={'fw-spread-thumb'+(i===spreadIndex?' fw-active':'')} onClick={()=>setSpreadIndex(i)}><SpreadCanvas spread={s} album={album} assets={proofAssets} small/><span>{i+1}</span></button>)}</div></>:<div className="fw-empty-proof">This proof has no renderable document snapshot. Return to Design, save the album, and publish a new proof.</div>}</>:<div className="fw-empty-proof"><h2>No client proof yet</h2><p>Complete the design and use Send proof to publish the first version.</p></div>}
      <div className="fw-proof-note"></div></main>
      <aside className="fw-proof-comments"><div className="fw-panel-heading"><h2>Client feedback</h2><span>{comments.length}</span></div>{comments.length?comments.map(comment=>{
        const ownerProof=proofs.find(p=>p.id===comment.proof_id),resolved=comment.resolved||comment.state==='resolved'||comment.status==='resolved';
        return <article key={comment.id} id={'fw-comment-'+comment.id} className={'fw-comment'+(resolved?' fw-comment-resolved':'')+(focusedComment===comment.id?' fw-comment-focused':'')}><div className="fw-comment-meta"><strong>{comment.author||comment.author_name||'Client'}</strong><span>{ownerProof?'v'+ownerProof.version:''}</span></div><p>{comment.text||comment.body}</p><small>{comment.created_at||comment.at||''}</small><div className="fw-comment-controls"><button onClick={()=>{if(comment.spread_id==='__cover__'){setTab('cover');return}const index=spreads.findIndex(s=>s.id===comment.spread_id);if(index>=0){setSpreadIndex(index);setTab('design');setSelected(null)}else notify('The original spread is no longer in the current design. Check the published proof history.',true)}}>{comment.spread_id==='__cover__'?'Open cover':comment.spread_number?'Spread '+comment.spread_number:'Open spread'}</button><button disabled={!!busy} className={resolved?'fw-resolved':''} onClick={()=>resolveComment(comment)}>{resolved?'✓ Resolved':'Mark resolved'}</button></div></article>
      }):<p className="fw-panel-caption">No client comments have been received for this album.</p>}<p className="fw-comment-help"></p></aside></div>}
    {tab==='production'&&<main className="fw-production"><div className="fw-section-heading"><div><span className="fw-eyebrow">PRODUCTION DESK</span><h1>Prepare this album for print</h1><p>Review the layout, image resolution and current client proof before exporting your album.</p></div><button disabled={!!busy} onClick={()=>perform('album_preflight')}>{busy==='album_preflight'?busyLabel:'Run preflight'}</button></div><div className="fw-production-grid"><section className="fw-card"><h2>Product specification</h2><dl><dt>Project</dt><dd>{project?.title||project?.name||album.project_id}</dd><dt>Product</dt><dd>{meta.title||album.title||album.id}</dd><dt>Page size</dt><dd>{pageWidth.toFixed(1)} × {pageHeight.toFixed(1)} mm</dd><dt>Spreads</dt><dd>{spreads.length} / {album.product?.spread_count||spreads.length} ordered</dd><dt>Bleed guide</dt><dd>{num(album.product?.bleed_mm,3)} mm</dd><dt>Safe margin</dt><dd>{num(album.product?.safe_mm,10)} mm</dd><dt>Minimum resolution</dt><dd>{num(album.product?.min_ppi,240)} ppi</dd><dt>Cover</dt><dd>{label(meta.cover_material||'linen')} · {meta.cover_title||'No title'}</dd></dl></section><section className="fw-card"><h2>Approval & order</h2><dl><dt>Latest proof</dt><dd>{proofs[0]?'Version '+proofs[0].version:'Not published'}</dd><dt>Client approval</dt><dd><span className="fw-status">{label(typeof album.approval==='object'?album.approval?.status:album.approval||proofs[0]?.status||'not submitted')}</span></dd><dt>Production order</dt><dd>{label(album.order_status||'not ordered')}</dd><dt>Saved design</dt><dd>{dirty||metaDirty||coverDirty?'Unsaved changes':'Up to date'}</dd></dl><p className="fw-panel-caption">Check the current proof and run preflight before exporting files for your print lab.</p>{productionExport.allowed&&!busy?<a className="fw-button-primary fw-export-link" href={'/api/albums/'+encodeURIComponent(album.id)+'/spreads.zip?mode=production'} download>Export print spreads</a>:<button className="fw-button-primary fw-export-link" disabled>Export print spreads</button>}{!productionExport.allowed&&<p className="fw-production-export-reason" role="status">{productionExport.reason}</p>}<a className="fw-export-link" href={'/api/albums/'+encodeURIComponent(album.id)+'/spreads.zip?mode=proof'} download>Download proof spreads (JPEG)</a><a className="fw-export-link" href={'/api/albums/'+encodeURIComponent(album.id)+'/proof.pdf'} download>Download saved design PDF</a></section></div><section className="fw-card fw-preflight-card"><div className="fw-panel-heading"><h2>Preflight results</h2>{preflight&&<span>{preflight.passed===true||preflight.ok===true?'Passed':preflight.passed===false||preflight.ok===false?'Needs attention':'Checked'}</span>}</div>{!preflight?<p className="fw-panel-caption">Run preflight after saving your final changes. This checks the actual image references and layout geometry.</p>:checkItems.length?<div className="fw-checks">{checkItems.map((check,i)=>{
        const c=typeof check==='string'?{message:check}:check;const status=c.status||(c.passed===true?'pass':c.passed===false?'fail':c.severity||'info');
        return <div key={c.id||i} className={'fw-check fw-check-'+status}><span className="fw-check-icon">{status==='pass'?'✓':status==='fail'||status==='error'?'!':'•'}</span><div><strong>{c.title||c.name||label(c.code)||'Layout check'}</strong><p>{c.message||c.detail||c.description||JSON.stringify(c)}</p>{c.spread_id&&<button onClick={()=>{const index=spreads.findIndex(s=>s.id===c.spread_id);if(index>=0){setSpreadIndex(index);setTab('design')}}}>Open affected spread →</button>}</div></div>
      })}</div>:<p className="fw-panel-caption">{preflight.message||(preflight.ok===true?'No blocking technical issues found.':'Preflight returned no individual checks.')}</p>}<p className="fw-preflight-note">Technical checks cannot decide whether a face or hand has been cropped, or whether a retouch looks natural. Review the full spreads before asking the client to approve.</p></section>{arr(album.exports).length>0&&<section className="fw-card"><h2>Saved outputs</h2>{arr(album.exports).map((item,i)=><a className="fw-output-link" key={item.id||i} href={media(item)} download>{item.filename||item.name||item.path}</a>)}</section>}</main>}
    {busy&&<div className="fw-busy" role="status"><span/>{busyLabel}</div>}
    {toast&&<div role={toast.error?'alert':'status'} className={'fw-toast'+(toast.error?' fw-toast-error':'')}><span>{toast.error?'!':'✓'}</span><p>{toast.text}</p><button onClick={()=>setToast(null)} aria-label="Dismiss notification">×</button></div>}
  </div>
}
