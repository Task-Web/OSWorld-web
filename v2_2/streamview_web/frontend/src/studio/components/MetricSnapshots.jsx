import React, {useMemo, useState} from 'react';
import {useData} from '../../context/DataContext';
export default function MetricSnapshots({videos=[], window: selectedWindow='all', onSelectVideo}) {
  const {data}=useData();
  const [selected,setSelected]=useState('views');
  const ids=new Set(videos.map(v=>v.id || v.videoId));
  const metrics=(data.operations?.metrics || []).filter(m=>ids.has(m.post_id) && (selectedWindow==='all' || m.window===selectedWindow));
  const ready=metrics.filter(m=>m.ready);
  const latest=useMemo(()=>Object.values(Object.fromEntries(ready.map(m=>[m.post_id,m]))),[JSON.stringify(ready)]);
  const total=latest.reduce((n,m)=>n+(m.views || 0),0);
  const impressions=latest.reduce((n,m)=>n+(m.impressions || 0),0);
  const numeric=v=>v===null || v===undefined ? '—' : Number(v).toLocaleString();
  return <div className="space-y-6">
    <div className="bg-white border border-[#e5e5e5] rounded-md overflow-hidden">
      <div className="grid grid-cols-3">{[{id:'views',label:'Views',value:total},{id:'impressions',label:'Impressions',value:impressions},{id:'snapshots',label:'Available reporting periods',value:ready.length}].map(m=><button key={m.id} className={`p-6 border-r text-left ${selected===m.id?'border-t-4 border-t-blue-600 bg-gray-50':'border-t-4 border-t-transparent'}`} onClick={()=>setSelected(m.id)}><span className="text-sm text-gray-600">{m.label}</span><strong className="block text-3xl mt-2">{numeric(m.value)}</strong></button>)}</div>
      <div className="px-6 py-10 border-t text-center text-sm text-gray-600">Daily trend data is unavailable for this selection. Totals use each video’s latest available report. The table shows each reporting period separately.</div>
    </div>
    <div className="bg-white border border-[#e5e5e5] rounded-md p-6 overflow-x-auto"><h2 className="text-lg font-medium mb-2">Content performance</h2><p className="text-xs text-gray-600 mb-4">Compare performance over the same reporting period. Click-through rate uses registered impressions. Average percentage viewed measures how much of the video viewers watched. Data that is still processing is shown as —.</p><table className="w-full text-sm text-left"><thead><tr className="border-b text-gray-600">{['Content','Window','Views','Impressions','CTR','Average viewed','Shares','Comments','Status'].map(h=><th className="p-2 font-medium" key={h}>{h}</th>)}</tr></thead><tbody>{metrics.map(m=><tr key={m.id} className="border-b"><td className="p-2"><button className="text-blue-700 text-left hover:underline" onClick={()=>onSelectVideo?.(m.post_id,'analytics')}>{videos.find(v=>(v.id || v.videoId)===m.post_id)?.title || m.post_id}</button><small className="block text-gray-500">{m.id}</small></td><td className="p-2">{m.window}</td>{['views','impressions','ctr','average_view_percentage','shares','comments'].map(k=><td className="p-2" key={k}>{m.ready ? numeric(m[k]) + (m[k]!=null && (k==='ctr' || k==='average_view_percentage')?'%':'') : '—'}</td>)}<td className="p-2">{m.ready?'Ready':'Processing'}</td></tr>)}</tbody></table>{!metrics.length && <p className="p-6 text-gray-500">No processed reports for this channel yet.</p>}<details className="mt-4 text-xs text-gray-600"><summary>Measurement definitions</summary>{metrics.map(m=><p key={m.id} className="mt-2">{m.id}: {m.definition}{m.available_at ? ` Available: ${m.available_at}` : ''}</p>)}</details></div>
  </div>;
}
