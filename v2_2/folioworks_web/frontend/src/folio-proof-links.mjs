/** Namespace selects a mock workspace; the invitation token still authorizes access. */
export function proofInvitationPath(proof,workspace){
 if(!/^[A-Za-z0-9_-]{1,64}$/.test(workspace||''))throw Error('The proof workspace could not be verified.');
 return '/proof/'+encodeURIComponent(proof.id)+'?token='+encodeURIComponent(proof.access_token)+'&workspace='+encodeURIComponent(workspace);
}
export function proofRequestUrl(id,token,workspace='',suffix=''){
 return '/api/client/proofs/'+encodeURIComponent(id)+suffix+'?token='+encodeURIComponent(token)+(workspace?'&workspace='+encodeURIComponent(workspace):'');
}
export function clientProofRequestUrl(id,search,proof,suffix=''){
 const params=new URLSearchParams(search),namespaces=params.getAll('workspace');
 const token=params.get('token')||'';
 let url=proofRequestUrl(id,token,'',suffix);
 // Keep explicit namespaces, even malformed/duplicate values, for the server
 // to reject. A unique legacy invitation learns its namespace from its read.
 if(namespaces.length)for(const workspace of namespaces)url+='&workspace='+encodeURIComponent(workspace);
 else if(proof?.workspace_identity)url+='&workspace='+encodeURIComponent(proof.workspace_identity);
 return url;
}
