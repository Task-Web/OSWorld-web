import React,{useEffect,useRef,useState} from 'react';

// Visible, keyboard-accessible confirmation keeps the action in the product UI.
export function useConfirmDialog(){
 const [prompt,setPrompt]=useState(null),pending=useRef(null),cancelButton=useRef(null),restoreFocus=useRef(null);
 const answer=value=>{const next=pending.current;pending.current=null;setPrompt(null);next?.(value);restoreFocus.current?.focus?.()};
 const ask=options=>new Promise(resolve=>{pending.current?.(false);restoreFocus.current=document.activeElement;pending.current=resolve;setPrompt(typeof options==='string'?{message:options}:options)});
 useEffect(()=>()=>{pending.current?.(false);pending.current=null},[]);
 useEffect(()=>{if(!prompt)return;cancelButton.current?.focus();const escape=e=>{if(e.key==='Escape'){e.preventDefault();answer(false)}};window.addEventListener('keydown',escape);return()=>window.removeEventListener('keydown',escape)},[Boolean(prompt)]);
 const dialog=prompt?<div className="fw-modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)answer(false)}}><section className="fw-modal" role="dialog" aria-modal="true" aria-label={prompt.title||'Confirm change'}><h2>{prompt.title||'Confirm change'}</h2><p>{prompt.message}</p><div className="fw-modal-actions"><button ref={cancelButton} type="button" onClick={()=>answer(false)}>Cancel</button><button type="button" className="fw-button-primary" onClick={()=>answer(true)}>{prompt.confirmLabel||'Continue'}</button></div></section></div>:null;
 return {ask,dialog};
}
