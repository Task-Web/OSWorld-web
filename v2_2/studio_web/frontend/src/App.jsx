import { appRoute, folioAlbumUrl, ownerWorkspaceTitle } from './appRouting.js';
import React,{useEffect,useState} from 'react';
import Studio from './Studio';
import ClientGallery from './ClientGallery';
import ClientDocument from './ClientDocument';
import ClientBooking from './ClientBooking';
import ClientContactForm from './ClientContactForm';
class WorkspaceBoundary extends React.Component {
 constructor(props){super(props);this.state={error:null}}
 static getDerivedStateFromError(error){return {error}}
 componentDidCatch(error,info){console.error('Workspace rendering error',error,info)}
 render(){if(this.state.error)return <main style={{padding:60,fontFamily:'system-ui',maxWidth:650,margin:'auto',lineHeight:1.7}}><h1>The workspace could not be displayed</h1><p>Your last saved work remains in the project. Reload the workspace to continue.</p><pre style={{whiteSpace:'pre-wrap',fontSize:12,color:'#765d50'}}>{this.state.error.message}</pre><button onClick={()=>location.reload()}>Reload workspace</button></main>;return this.props.children}
}
function route(){ return appRoute(location); }
export default function App(){
 const [current,setCurrent]=useState(route);
 const publicContact=location.pathname.match(/^\/contact\/([A-Za-z0-9_-]{20,100})\/?$/)?.[1];
 const [routingError,setRoutingError]=useState('');
 async function folio(id){
  const response=await fetch('/api/studio/workspace',{credentials:'include'});
  if(!response.ok)throw new Error('The workspace could not be loaded. Reload to try again.');
  const result=await response.json();
  const workspace=[result,result.data,result.workspace,result.state?.data,result.state].find(value=>value?.workspace_identity&&Array.isArray(value.projects));
  return folioAlbumUrl(location.href,workspace,id);
 }
 useEffect(()=>{const changed=()=>setCurrent(route());window.addEventListener('hashchange',changed);window.addEventListener('popstate',changed);return()=>{window.removeEventListener('hashchange',changed);window.removeEventListener('popstate',changed)}},[]);
 useEffect(()=>{if(current.type==='album'){folio(current.id).then(url=>location.replace(url)).catch(error=>setRoutingError(error.message));return}document.title=['gallery','client'].includes(current.type)?'Client Gallery · Photography':current.type==='documents'?'Studio · Client Document':current.type==='invoices'?'Studio · Invoice':current.type==='booking'?'Studio · Appointments':ownerWorkspaceTitle(location.hash)},[current.type]);
 if(current.type==='album')return <main style={{padding:60,fontFamily:'system-ui'}}><h1>{routingError?'The album could not be opened':'Opening album design…'}</h1>{routingError&&<p role="alert">{routingError}</p>}</main>;
 return <WorkspaceBoundary>{location.pathname.startsWith('/contact/')&&!publicContact?<main style={{padding:60,fontFamily:'system-ui'}}><h1>This contact form is unavailable</h1></main>:publicContact?<ClientContactForm formId={publicContact}/>:current.type==='gallery'?<ClientGallery galleryId={current.id}/>:current.type==='documents'?<ClientDocument documentId={current.id}/>:current.type==='invoices'?<ClientDocument invoiceId={current.id}/>:current.type==='booking'?<ClientBooking sessionId={current.id}/>:<Studio onOpenAlbum={id=>{folio(id).then(url=>{location.href=url}).catch(error=>setRoutingError(error.message))}}/>}</WorkspaceBoundary>
}
