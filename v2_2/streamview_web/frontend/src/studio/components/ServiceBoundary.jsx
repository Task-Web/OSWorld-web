import React,{useState} from 'react';
import {api} from '../../apiClient';
import {useData} from '../../context/DataContext';
const SOURCES={
 'Google Ads linking':['https://support.google.com/youtube/answer/3063482','Linking requires an authorized Google Ads account. Account linking is currently unavailable. You can save a draft request below.'],
 'Automatic dubbing':['https://support.google.com/youtube/answer/15569972','Automatic dubbing is currently unavailable for this channel. You can upload subtitle files in Subtitles.'],
 'Invite user':['https://support.google.com/youtube/answer/9481328','Channel invitations are currently unavailable. You can save an invitation draft. Access is granted only after an invitation is sent and accepted.'],
 'Channel verification':['https://support.google.com/youtube/answer/171664','Channel verification is currently unavailable. Saving a request does not verify this channel.'],
 'Promotions':['https://support.google.com/youtube/answer/12199105','Promotions are currently unavailable for this channel. A draft does not start a campaign or charge your ad account.'],
 'Collaborations':['https://support.google.com/youtube/answer/16554898','Collaborations are currently unavailable. You can save a draft. Collaborator attribution requires the other creator to accept an invitation.'],
 'Send feedback':['https://support.google.com/youtube/answer/4347644','Feedback submission is currently unavailable. You can save a draft to submit later.']
};
export default function ServiceBoundary({feature,onClose}){
 const {data,refreshState,showToast}=useData();const [draft,setDraft]=useState('');
 const [url,description]=SOURCES[feature] || ['https://support.google.com/youtube/','This service is currently unavailable. You can save a draft request below.'];
 const save=async()=>{try{await api.savePreferences({service_drafts:{...data.preferences?.service_drafts,[feature]:{text:draft,status:'local_draft'}}});await refreshState();showToast('Draft saved. No request has been sent.');onClose();}catch(e){showToast(e.message);}};
 return <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-[200]" role="dialog" aria-label={feature}><div className="bg-white rounded-lg p-6 shadow-xl w-[560px]"><h2 className="text-xl font-medium mb-4">{feature}</h2><p className="text-sm text-gray-600 leading-6">{description}</p><a href={url} target="_blank" rel="noreferrer" className="text-blue-700 text-sm block mt-3">Official documentation</a><label className="text-sm block mt-5">Draft<textarea aria-label="Service request draft" className="block border p-3 rounded w-full mt-2" rows={4} value={draft} onChange={e=>setDraft(e.target.value)}/></label><div className="flex justify-end gap-3 mt-5"><button className="px-4 py-2" onClick={onClose}>Close</button><button className="bg-blue-700 text-white rounded px-4 py-2" onClick={save}>Save draft</button></div></div></div>;
}
