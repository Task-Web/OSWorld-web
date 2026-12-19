import React, { useEffect,useLayoutEffect,useRef,useState } from 'react';
import {api} from '../../apiClient';
import {useData} from '../../context/DataContext';
import {localScheduleToISO} from './VideoEdit';
import {SUBTITLE_LANGUAGES,subtitleLanguageName} from '../../subtitleLanguages';

export default function UploadModal({ onClose, onUpload, onNotImplemented }) {
  const {data,uploadVideo,refreshState,showToast}=useData();
  const defaults=data.viewer?.settings || {};
  const [draftId,setDraftId]=useState(null),[coverId,setCoverId]=useState(null),[madeForKids,setMadeForKids]=useState(null),[promotion,setPromotion]=useState(false),[subtitleFile,setSubtitleFile]=useState(null),[subtitleLanguage,setSubtitleLanguage]=useState('en'),[schedule,setSchedule]=useState(false),[scheduleDate,setScheduleDate]=useState(''),[scheduleTime,setScheduleTime]=useState(''),[scheduleZone,setScheduleZone]=useState(defaults.timezone || data.operations?.timezone || 'America/Los_Angeles'),[endScreen,setEndScreen]=useState([]);
  const [importOpen,setImportOpen]=useState(false),[showMore,setShowMore]=useState(false);
  const activeDraft=data.videos.find(v=>v.id===draftId);
  const copyrightCheck=activeDraft?.checks?.copyright;
  const [step, setStep] = useState(0); // 0: Select, 1: Details, 2: Elements, 3: Checks, 4: Visibility
  const [file, setFile] = useState(null);
  const [visibility, setVisibility] = useState("private");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState("");
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [uploadError, setUploadError] = useState("");

  const handleFileSelect = async (e) => {
    if (e.target.files && e.target.files[0]) {
      const nextFile = e.target.files[0];
      setFile(nextFile);
      setTitle(defaults.defaultTitle || nextFile.name);
      setDescription(defaults.defaultDescription || "");
      setTags(defaults.defaultTags || "");
      setMadeForKids(defaults.madeForKids==='yes'?true:defaults.madeForKids==='no'?false:null);
      setVisibility(defaults.defaultVisibility || "private");
      setUploadProgress(null);
      setUploadError("");
      setIsUploading(false);
      setStep(1);
      setIsUploading(true);
      try{const result=await uploadVideo({file:nextFile,title:nextFile.name,visibility:'private'},{onProgress:setUploadProgress});const created=result.created_video_id || result.state.data.videos.at(-1)?.id;setDraftId(created);await refreshState();}catch(err){setUploadError(err.message);}finally{setIsUploading(false);}
    }
  };
  const pendingSave = useRef(Promise.resolve()), pendingCover = useRef(Promise.resolve());
  const latestDraft = useRef(null);
  useLayoutEffect(()=>{latestDraft.current={id:draftId,fields:{title,description,tags:tags.split(',').map(t=>t.trim()).filter(Boolean),made_for_kids:madeForKids,promotion_disclosed:promotion,cover_id:coverId}};},[draftId,title,description,tags,madeForKids,promotion,coverId]);
  const saveDraft = () => {
    const draft=latestDraft.current;
    if(!draft.id)return Promise.resolve();
    // Serialize an older autosave before the final close flush.
    const saved=pendingSave.current.catch(()=>{}).then(()=>api.updateVideo(draft.id,draft.fields));
    pendingSave.current=saved;
    return saved;
  };
  useEffect(()=>{if(!draftId || isUploading)return;const timer=setTimeout(()=>{saveDraft().catch(e=>setUploadError(e.message));},600);return()=>clearTimeout(timer);},[draftId,title,description,tags,madeForKids,promotion,coverId,isUploading]);
  const handleClose = async () => {
    if(isUploading)return;
    setIsUploading(true);setUploadError('');
    try{
      await pendingCover.current;
      await saveDraft();
      await refreshState();
      onClose?.();
    }catch(e){setUploadError(e.message);}
    finally{setIsUploading(false);}
  };

  const handlePublish = async () => {
    if(!draftId || isUploading)return;
    setIsUploading(true);setUploadError('');
    try{
      await pendingCover.current;
      await pendingSave.current.catch(()=>{});
      const scheduledAt=schedule?localScheduleToISO(scheduleDate,scheduleTime,scheduleZone):null;
      await api.updateVideo(draftId,{title,description,tags:tags.split(',').map(t=>t.trim()).filter(Boolean),made_for_kids:madeForKids,promotion_disclosed:promotion,cover_id:latestDraft.current.fields.cover_id,visibility:schedule?'private':visibility,end_screen:endScreen,category:defaults.category || 'People & Blogs',language:defaults.videoLanguage || 'en',license:defaults.license || 'Standard YouTube License',comments_enabled:defaults.commentsEnabled!=='Off',comments_mode:String(defaults.commentModeration || 'basic').toLowerCase(),automatic_chapters:defaults.automaticChapters ?? true});
      if(subtitleFile){const text=await subtitleFile.text();const uploaded=await api.uploadFiles([subtitleFile]);await api.saveSubtitles(draftId,{language:subtitleLanguage,name:subtitleLanguageName(subtitleLanguage),asset_id:uploaded.files[0].id,content:text,format:subtitleFile.name.toLowerCase().endsWith('.vtt')?'vtt':'srt',status:'published'});}
      if(schedule)await api.perform('post.schedule',draftId,{scheduled_at:scheduledAt,timezone:scheduleZone});
      else if(visibility!=='private')await api.publishVideo(draftId);
      await refreshState();showToast(schedule?'Video scheduled':visibility==='private'?'Private draft saved':'Video published');onClose?.();window.location.assign('/studio/content');
    }catch(e){setUploadError(e.message);}finally{setIsUploading(false);}
  };
  const chooseCover=()=>{const input=document.createElement('input');input.type='file';input.accept='image/png,image/jpeg,image/webp';input.onchange=async e=>{const f=e.target.files?.[0];if(f){try{const upload=api.uploadFiles([f]);pendingCover.current=upload;const r=await upload;latestDraft.current.fields.cover_id=r.files[0].id;setCoverId(r.files[0].id);await refreshState();}catch(err){setUploadError(err.message);}}};input.click();};
  const chooseSubtitles=()=>{const input=document.createElement('input');input.type='file';input.accept='.srt,.vtt';input.onchange=e=>{if(e.target.files?.[0])setSubtitleFile(e.target.files[0]);};input.click();};

  const steps = [
    { label: "Details", index: 1 },
    { label: "Video elements", index: 2 },
    { label: "Checks", index: 3 },
    { label: "Visibility", index: 4 },
  ];

  const handleNotImplemented = (feature) => {
    if (typeof onNotImplemented === "function") {
      onNotImplemented(feature);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 z-[100] flex items-center justify-center">
      <div className="bg-white w-[960px] h-[90vh] rounded-xl flex flex-col shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-[#e5e5e5]">
          <h2 className="text-xl font-medium text-[#0d0d0d]">
            {step === 0 ? "Upload videos" : file?.name || "Video details"}
          </h2>
          <div className="flex items-center gap-4">
            <button
              className="p-2 hover:bg-[#f2f2f2] rounded-full"
              onClick={()=>window.open('https://support.google.com/youtube/answer/57407','_blank','noopener')}
            >
              <svg viewBox="0 0 24 24" className="w-6 h-6 fill-[#606060]">
                <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"></path>
              </svg>
            </button>
            <button aria-label="Close upload" disabled={isUploading} onClick={handleClose} className="p-2 hover:bg-[#f2f2f2] rounded-full">
              <svg viewBox="0 0 24 24" className="w-6 h-6 fill-[#606060]">
                <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"></path>
              </svg>
            </button>
          </div>
        </div>

        {/* Stepper (only visible after step 0) */}
        {step > 0 && (
          <div className="px-6 py-4 border-b border-[#e5e5e5] bg-white">
            <div className="flex items-center justify-between max-w-3xl mx-auto">
              {steps.map((s, i) => (
                <div key={s.index} className="flex items-center">
                  <div className={`flex flex-col items-center gap-1 ${step >= s.index ? 'text-[#065fd4]' : 'text-[#606060]'}`}>
                    <div className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold border-2 ${step >= s.index ? 'border-[#065fd4] bg-[#065fd4]/10' : 'border-[#606060]'}`}>
                      {step > s.index ? (
                        <svg viewBox="0 0 24 24" className="w-4 h-4 fill-current">
                          <path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"></path>
                        </svg>
                      ) : (
                        s.label === "Checks" && step === s.index ? <span className="animate-spin">C</span> : // Placeholder for loading check
                        i + 1
                      )}
                    </div>
                    <span className="text-xs font-medium uppercase tracking-wider">{s.label}</span>
                  </div>
                  {i < steps.length - 1 && (
                    <div className={`h-[1px] w-24 mx-2 ${step > s.index ? 'bg-[#065fd4]' : 'bg-[#e5e5e5]'}`}></div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {importOpen && <div className="absolute inset-0 z-[120] bg-black/40 flex items-center justify-center"><div role="dialog" aria-label="Import end screen" className="bg-white rounded p-6 w-[560px] max-h-[70vh] overflow-y-auto"><h3 className="text-lg mb-4">Import from video</h3>{data.videos.filter(v=>v.id!==draftId).map(v=><button className="block w-full text-left p-3 hover:bg-gray-50 border-b" key={v.id} onClick={()=>{setEndScreen(v.end_screen || []);setImportOpen(false);showToast((v.end_screen || []).length?'End screen imported':'This video has no end screen elements');}}>{v.title} <span className="text-xs text-gray-500">({(v.end_screen || []).length} elements)</span></button>)}<button className="mt-4 text-blue-700" onClick={()=>setImportOpen(false)}>Cancel</button></div></div>}
        {/* Content */}
        <div className="flex-1 overflow-y-auto p-8">
          {step === 0 && (
            <div className="h-full flex flex-col items-center justify-center text-center" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const file=e.dataTransfer.files?.[0];if(file)handleFileSelect({target:{files:[file]}});}}>
              <div className="w-32 h-32 bg-[#f9f9f9] rounded-full flex items-center justify-center mb-6">
                <svg viewBox="0 0 24 24" className="w-16 h-16 fill-[#909090]">
                  <path d="M19.35 10.04C18.67 6.59 15.64 4 12 4 9.11 4 6.6 5.64 5.35 8.04 2.34 8.36 0 10.91 0 14c0 3.31 2.69 6 6 6h13c2.76 0 5-2.24 5-5 0-2.64-2.05-4.78-4.65-4.96zM14 13v4h-4v-4H7l5-5 5 5h-3z"></path>
                </svg>
              </div>
              <h3 className="text-[#0d0d0d] text-lg font-medium mb-2">Drag and drop video files to upload</h3>
              <p className="text-[#606060] text-sm mb-8">Your videos will be private until you publish them.</p>
              <label className="bg-[#065fd4] text-white px-4 py-2 rounded-sm font-medium cursor-pointer hover:bg-[#0056b3]">
                SELECT FILES
                <input type="file" className="hidden" onChange={handleFileSelect} accept="video/*" />
              </label>
            </div>
          )}

          {step === 1 && (
            <div className="grid grid-cols-3 gap-8">
              <div className="col-span-2 space-y-6">
                <div className="space-y-2">
                  <div className="flex justify-between">
                    <label className="text-sm text-[#606060]">Title (required)</label>
                    <span className="text-xs text-[#606060]">{title.length}/100</span>
                  </div>
                  <div className="border border-[#cccccc] rounded p-2 focus-within:border-[#065fd4]">
                    <input
                      type="text"
                      className="w-full bg-transparent text-[#0d0d0d] outline-none"
                      value={title}
                      maxLength={100}
                      onChange={(event) => setTitle(event.target.value)}
                    />
                  </div>
                </div>
                <div className="space-y-2">
                  <div className="flex justify-between">
                    <label className="text-sm text-[#606060]">Description</label>
                    <span className="text-xs text-[#606060]">{description.length}/5000</span>
                  </div>
                  <div className="border border-[#cccccc] rounded p-2 focus-within:border-[#065fd4] h-32">
                    <textarea
                      className="w-full h-full bg-transparent text-[#0d0d0d] outline-none resize-none"
                      placeholder="Tell viewers about your video"
                      value={description}
                      maxLength={5000}
                      onChange={(event) => setDescription(event.target.value)}
                    ></textarea>
                  </div>
                </div>

                <div className="space-y-2">
                  <label className="text-sm text-[#606060]">Thumbnail</label>
                  <p className="text-xs text-[#606060] mb-2">Select or upload a picture that shows what's in your video.</p>
                  <div className="flex gap-4">
                    <button type="button" onClick={chooseCover} className="w-32 h-20 border border-dashed border-[#cccccc] flex flex-col items-center justify-center text-[#606060] text-xs cursor-pointer hover:bg-[#f2f2f2]">
                      <svg viewBox="0 0 24 24" className="w-6 h-6 mb-1 fill-current"><path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm0 16H5V5h14v14zm-5.04-6.71l-2.75 3.54-1.96-2.36L6.5 17h11l-3.54-4.71z"></path></svg>
                      Upload file
                    </button>
                    {coverId && <img className="w-32 h-20 object-cover border" src={data.operations?.assets?.find(a=>a.id===coverId)?.url} alt="Selected upload thumbnail"/>}

                  </div>
                </div>
                <div className="space-y-2"><h4 className="text-sm font-medium">Audience</h4><label className="block text-sm"><input type="radio" name="upload-audience" checked={madeForKids===false} onChange={()=>setMadeForKids(false)}/> No, it's not made for kids</label><label className="block text-sm"><input type="radio" name="upload-audience" checked={madeForKids===true} onChange={()=>setMadeForKids(true)}/> Yes, it's made for kids</label></div><button type="button" className="text-sm font-medium uppercase text-[#065fd4]" onClick={()=>setShowMore(v=>!v)}>{showMore?'Show less':'Show more'}</button>
                {showMore && <div className="space-y-5">
                <div className="space-y-2">
                  <label className="text-sm text-[#606060]">Tags</label>
                  <p className="text-xs text-[#606060] mb-2">Separate tags with commas (e.g. pudding, cream_soup, egypt).</p>
                  <div className="border border-[#cccccc] rounded p-2 focus-within:border-[#065fd4]">
                    <input
                      type="text"
                      className="w-full bg-transparent text-[#0d0d0d] outline-none"
                      placeholder="tag1, tag2, tag3"
                      value={tags}
                      onChange={(event) => setTags(event.target.value)}
                    />
                  </div>
                </div>

                <label className="flex gap-2 text-sm"><input type="checkbox" checked={promotion} onChange={e=>setPromotion(e.target.checked)}/> Yes, my video includes branded content</label></div>}
              </div>

              <div className="col-span-1">
                <div className="bg-[#f9f9f9] rounded p-4 sticky top-0">
                  <video controls className="aspect-video bg-black mb-2 w-full" src={data.videos.find(v=>v.id===draftId)?.videoUrl || undefined}/>
                  <div className="space-y-2">
                    <div className="text-xs text-[#606060]">Video Link</div>
                    <div className="text-[#065fd4] text-sm truncate">{data.videos.find(v=>v.id===draftId)?.watchUrl || 'Uploading…'}</div>
                    <div className="text-xs text-[#606060]">Filename</div>
                    <div className="text-[#0d0d0d] text-sm truncate">{file?.name}</div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-6">
              <h3 className="text-lg font-medium text-[#0d0d0d]">Video elements</h3>
              <p className="text-sm text-[#606060]">Use cards and an end screen to show viewers related videos, websites, and calls to action.</p>

              <div className="bg-[#f9f9f9] p-4 rounded flex items-center justify-between">
                <div className="flex items-center gap-4">
                  <div className="p-2 bg-[#e5e5e5] rounded">
                    <svg viewBox="0 0 24 24" className="w-6 h-6 fill-[#606060]"><path d="M4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6zm16-4H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-8 12.5v-9l6 4.5-6 4.5z"></path></svg>
                  </div>
                  <div>
                    <h4 className="text-[#0d0d0d] font-medium">Add subtitles</h4>
                    <p className="text-xs text-[#606060]">Reach a broader audience by adding subtitles to your video</p>
                  </div>
                </div>
                <button
                  className="text-[#065fd4] font-medium uppercase text-sm hover:bg-[#065fd4]/10 px-3 py-1.5 rounded"
                  onClick={chooseSubtitles}
                >
                  {subtitleFile?subtitleFile.name:'Add'}
                </button>
                {subtitleFile && <label className="text-xs text-[#606060]">Subtitle language<select aria-label="Upload subtitle language" className="block border rounded p-2 mt-1 bg-white text-[#0d0d0d]" value={subtitleLanguage} onChange={e=>setSubtitleLanguage(e.target.value)}>{SUBTITLE_LANGUAGES.map(([code,label])=><option key={code} value={code}>{label}</option>)}</select></label>}
              </div>

              <div className="bg-[#f9f9f9] p-4 rounded flex items-center justify-between">
                <div className="flex items-center gap-4">
                  <div className="p-2 bg-[#e5e5e5] rounded">
                    <svg viewBox="0 0 24 24" className="w-6 h-6 fill-[#606060]"><path d="M21 3H3c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h18c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm0 16H3V5h18v14zM5 15h14v3H5v-3zm0-8h14v6H5V7z"></path></svg>
                  </div>
                  <div>
                    <h4 className="text-[#0d0d0d] font-medium">Add an end screen</h4>
                    <p className="text-xs text-[#606060]">Promote related content at the end of your video</p>
                  </div>
                </div>
                <button
                  className="text-[#065fd4] font-medium uppercase text-sm hover:bg-[#065fd4]/10 px-3 py-1.5 rounded"
                  onClick={()=>setImportOpen(true)}
                >
                  Import from video
                </button>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-6">
              <h3 className="text-lg font-medium text-[#0d0d0d]">Checks</h3>
              <p className="text-sm text-[#606060]">Checks help identify issues that may restrict visibility. Review unavailable results before publishing.</p>

              <div className="space-y-4">
                <div className="flex items-start gap-3">
                  <div className="mt-1">
                    <svg viewBox="0 0 24 24" className="w-6 h-6 text-[#606060]" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 10v7M12 6v1"/></svg>
                  </div>
                  <div className="flex-1">
                    <div className="flex justify-between">
                      <h4 className="text-[#0d0d0d] font-medium">Copyright</h4>
                      <span className="text-[#606060] text-sm flex items-center gap-1">
                        Unavailable
                      </span>
                    </div>
                    <p className="text-xs text-[#606060]">{copyrightCheck?.status==='unavailable'?'The copyright check is currently unavailable. Review usage rights before publishing.':copyrightCheck?.message || 'No copyright result is available.'}</p>
                  </div>
                </div>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="grid grid-cols-3 gap-8">
              <div className="col-span-2 space-y-6">
                <h3 className="text-lg font-medium text-[#0d0d0d]">Visibility</h3>
                <p className="text-sm text-[#606060]">Choose when to publish and who can see your video.</p>

                <div className="border border-[#cccccc] rounded p-4 space-y-4"><label className="flex items-center gap-3 text-sm font-medium"><input type="radio" name="release-mode" checked={!schedule} onChange={()=>setSchedule(false)}/>Save or publish</label>
                  <div className="flex items-start gap-3">
                    <input
                      type="radio"
                      name="visibility"
                      className="mt-1"
                      aria-label="Private" checked={!schedule && visibility === "private"}
                      onChange={() => {setVisibility("private");setSchedule(false);}}
                    />
                    <div>
                      <h4 className="text-[#0d0d0d] font-medium">Private</h4>
                      <p className="text-xs text-[#606060]">Only you and people you choose can watch your video</p>
                    </div>
                  </div>
                  <div className="flex items-start gap-3">
                    <input
                      type="radio"
                      name="visibility"
                      className="mt-1"
                      aria-label="Unlisted" checked={!schedule && visibility === "unlisted"}
                      onChange={() => {setVisibility("unlisted");setSchedule(false);}}
                    />
                    <div>
                      <h4 className="text-[#0d0d0d] font-medium">Unlisted</h4>
                      <p className="text-xs text-[#606060]">Anyone with the video link can watch your video</p>
                    </div>
                  </div>
                  <div className="flex items-start gap-3">
                    <input
                      type="radio"
                      name="visibility"
                      className="mt-1"
                      aria-label="Public" checked={!schedule && visibility === "public"}
                      onChange={() => {setVisibility("public");setSchedule(false);}}
                    />
                    <div>
                      <h4 className="text-[#0d0d0d] font-medium">Public</h4>
                      <p className="text-xs text-[#606060]">Everyone can watch your video</p>
                    </div>
                  </div>
                </div>

                <div className="space-y-2">
                  <label className="flex items-center gap-3 text-sm font-medium"><input type="radio" name="release-mode" checked={schedule} onChange={()=>setSchedule(true)}/>Schedule</label>
                  {schedule && <div className="flex gap-3"><label className="text-xs">Date<input type="text" data-english-date="date" data-studio-now={data.operations?.clock?.now} data-studio-timezone={scheduleZone} placeholder="YYYY-MM-DD" value={scheduleDate} onChange={e=>setScheduleDate(e.target.value)} className="block border p-2 rounded"/></label><label className="text-xs">Time<input type="text" data-english-date="time" placeholder="HH:mm" value={scheduleTime} onChange={e=>setScheduleTime(e.target.value)} className="block border p-2 rounded"/></label><label className="text-xs">Timezone<select value={scheduleZone} onChange={e=>setScheduleZone(e.target.value)} className="block border p-2 rounded"><option value="America/Los_Angeles">Pacific Time — Los Angeles</option><option value="Asia/Shanghai">China — Shanghai</option><option value="UTC">UTC</option><option value="America/New_York">New York</option></select></label></div>}
                </div>
              </div>

              <div className="col-span-1">
                <div className="bg-[#f9f9f9] rounded p-4 sticky top-0">
                  <video controls className="aspect-video bg-black mb-2 w-full" src={data.videos.find(v=>v.id===draftId)?.videoUrl || undefined}/>
                  <div className="space-y-2">
                    <div className="text-xs text-[#606060]">Video Link</div>
                    <div className="text-[#065fd4] text-sm truncate">{data.videos.find(v=>v.id===draftId)?.watchUrl || 'Uploading…'}</div>
                    <div className="text-xs text-[#606060]">Filename</div>
                    <div className="text-[#0d0d0d] text-sm truncate">{file?.name}</div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        {step > 0 && (
          <div className="px-6 py-4 border-t border-[#e5e5e5] flex items-center justify-between">
            <div className="flex min-w-0 flex-1 items-center gap-4">
              {isUploading && (
                <div className="w-full max-w-md">
                  <div className="flex items-center justify-between text-xs text-[#606060]">
                    <span>Uploading video...</span>
                    {typeof uploadProgress === "number" && Number.isFinite(uploadProgress) && (
                      <span>{uploadProgress}%</span>
                    )}
                  </div>
                  <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[#e5e5e5]">
                    <div
                      className={`h-full bg-[#065fd4] transition-all duration-150 ${
                        typeof uploadProgress === "number" && Number.isFinite(uploadProgress)
                          ? ""
                          : "animate-pulse w-1/3"
                      }`}
                      style={
                        typeof uploadProgress === "number" && Number.isFinite(uploadProgress)
                          ? { width: `${uploadProgress}%` }
                          : undefined
                      }
                    ></div>
                  </div>
                  {uploadError && (
                    <div className="mt-2 text-xs text-[#cc0000]">{uploadError}</div>
                  )}
                </div>
              )}
              {!isUploading && uploadError && <div role="alert" className="text-xs text-[#cc0000]">{uploadError}</div>}
              {!isUploading && step === 3 && (
                <div className="flex items-center gap-2 text-[#606060] text-xs">
                  <svg viewBox="0 0 24 24" className="w-4 h-4 fill-current"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"></path></svg>
                  {activeDraft?.processing_status==='processed'?'Processing complete':draftId?'Upload saved':'Waiting for media upload'}
                </div>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setStep(Math.max(1, step - 1))}
                disabled={isUploading}
                className="px-4 py-2 text-[#606060] font-medium uppercase disabled:cursor-not-allowed disabled:opacity-50 hover:text-[#0d0d0d]"
              >
                Back
              </button>
              <button
                onClick={() => {
                  if (isUploading) return;
                  if (step < 4) setStep(step + 1);
                  else handlePublish(); // Finish
                }}
                disabled={isUploading || (step===1 && (!title.trim() || madeForKids===null))}
                className="px-4 py-2 bg-[#065fd4] text-white font-medium rounded-sm uppercase disabled:cursor-not-allowed disabled:opacity-70 hover:bg-[#0056b3]"
              >
                {isUploading ? "Uploading..." : step === 4 ? (schedule?"Schedule":visibility === "private" ? "Save" : "Publish") : "Next"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
