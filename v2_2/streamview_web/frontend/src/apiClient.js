// Product API client. The caller supplies account state and service responses.
const API_BASE = import.meta.env.VITE_API_BASE || '/api';
const ACCOUNT_KEY = 'streamview.selectedAccount';
const PREF_KEY = 'streamview.viewerPreferences';
const memory = {};
const readLocal = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch { return memory[key] || fallback; } };
const writeLocal = (key, value) => { memory[key] = value; try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* display preference only */ } };
export const avatar = (name = 'Creator') => `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96"><rect width="96" height="96" rx="48" fill="#6355a5"/><text x="48" y="61" text-anchor="middle" font-family="Arial" font-size="38" fill="white">${String(name).replace(/[<>&]/g, '').slice(0, 1).toUpperCase()}</text></svg>`)}`;
let config;
export async function getConfig() { config ||= await request('/config'); return config; }
export async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, { credentials: 'include', ...options,
    headers: { ...(options.body instanceof Blob ? {} : {'Content-Type':'application/json'}), ...options.headers } });
  if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(typeof body.detail === 'string' ? body.detail : body.detail?.message || response.statusText || 'Request failed'); }
  return response.json();
}
export async function siteUrl(site, path = '') {
  await getConfig();
  const app = config.applications?.[site];
  const base = typeof app === 'string' ? app : app?.url;
  if (!base) throw new Error(`The ${site} application is unavailable`);
  return `${base.replace(/\/$/, '')}${path}`;
}
const prefs = () => readLocal(PREF_KEY, {history:[], subscriptions:[], playlists:[], disliked:[], notifications:[]});
// Standard channel uploads at the frozen 2026-10-25 product baseline.
export function classifyYouTubeUpload(asset) {
  const width=Number(asset.width),height=Number(asset.height),seconds=Number(asset.duration);
  return width>0 && height>=width && seconds>0 && seconds<=180 ? 'short' : 'video';
}
const duration = seconds => `${Math.floor((seconds || 0) / 60)}:${String(Math.floor((seconds || 0) % 60)).padStart(2,'0')}`;
export function relativeTime(value, now) {
  const seconds=Math.max(0,Math.floor((Date.parse(now)-Date.parse(value))/1000));
  if(!Number.isFinite(seconds)) return value || '';
  if(seconds<60)return 'Just now';
  const [count,unit]=seconds<3600?[Math.floor(seconds/60),'minute']:seconds<86400?[Math.floor(seconds/3600),'hour']:[Math.floor(seconds/86400),'day'];
  return `${count} ${unit}${count===1?'':'s'} ago`;
}
export function mapState(raw, studio = (typeof location !== 'undefined' && (globalThis.__STREAMVIEW_SITE === 'studio' || location.pathname.startsWith('/studio') || location.port === '8771'))) {
  const accounts = (raw.accounts || []).filter(a => a.platform === 'youtube');
  const selected = readLocal(ACCOUNT_KEY, null);
  const account = accounts.find(a => a.id === selected) || accounts[0] || {id:'',name:'No channel',handle:''};
  const p = raw.youtube_ui?.[account.id] || {};
  const preferences=p.preferences || {};
  const subscriptions=(p.subscriptions || []).map(x=>typeof x==='string'?{channel_id:x,subscribed:true}:x);
  const playlistSource=studio?(p.playlists || []).map(x=>({...x,account_id:x.account_id || account.id})):Object.entries(raw.youtube_ui || {}).flatMap(([id,ui])=>(ui.playlists || []).filter(x=>id===account.id || x.privacy==='public' || (typeof location!=='undefined' && location.pathname==='/playlist/'+x.id && x.privacy==='unlisted')).map(x=>({...x,account_id:x.account_id || id})));
  const playlists=playlistSource.filter(x=>!x.deleted).map(x=>({...x,playlistId:x.playlistId || x.id,creatorId:x.creatorId || x.account_id || account.id,videoIds:x.videoIds || x.video_ids || [],privacy:(x.privacy || 'private').slice(0,1).toUpperCase()+(x.privacy || 'private').slice(1).toLowerCase()}));
  const sourceManagement=p.user_management || p.userManagement || {};
  const management=Array.isArray(sourceManagement)?{hiddenUsers:sourceManagement.filter(u=>u.mode==='hidden'),approvedUsers:sourceManagement.filter(u=>u.mode==='approved'),standardModerators:sourceManagement.filter(u=>u.mode==='standard_moderator'),managingModerators:sourceManagement.filter(u=>u.mode==='managing_moderator')}:sourceManagement;
  const managementList=items=>(items || []).map(u=>({...u,userId:u.userId || u.user_id,userName:u.userName || u.user_name,userAvatar:u.userAvatar || avatar(u.user_name || u.userName),addedAt:u.addedAt || u.added_at}));
  const hidden=management.hiddenUsers || management.hidden_users || [];
  const hiddenNames=new Set(hidden.map(x=>x.user_name || x.userName || x.name || x));
  const assets = Object.fromEntries((raw.assets || []).map(a => [a.id,a]));
  for(const p of playlists){const app=config?.applications?.youtube;const url=typeof app==='string'?app:app?.url;p.publicUrl=url?url.replace(/\/$/,'')+'/playlist/'+p.playlistId:'/playlist/'+p.playlistId;const first=(raw.posts || []).find(v=>v.id===p.videoIds[0]);p.thumbnail ||=assets[first?.cover_id]?.url || '/platforms/streamview/streamview.svg';}
  const allPosts = (raw.posts || []).filter(p => p.platform === 'youtube' && !p.trashed && !p.deleted && p.status!=='trashed');
  const visible = studio ? allPosts.filter(p => p.account_id === account.id) : allPosts.filter(p => p.status === 'published' && p.visibility === 'public');
  // A direct unlisted link remains playable; it is excluded from the public feed.
  const watchId = typeof location === 'undefined' ? '' : location.pathname.match(/^\/watch\/([^/]+)/)?.[1];
  if (!studio && watchId) { const linked = allPosts.find(p => p.id === watchId && p.status === 'published' && p.visibility === 'unlisted'); if (linked && !visible.includes(linked)) visible.push(linked); }
  const videos = visible.map(post => {
    const channel = accounts.find(a => a.id === post.account_id) || account;
    const media = assets[(post.media_ids || [])[0]];
    const configured=config?.applications?.youtube || config?.applications?.studio;
    const publicBase = (typeof configured==='string' ? configured : configured?.url) || (typeof location !== 'undefined' ? location.origin : '');
    return {...post, videoId:post.id,channelId:post.account_id,channelName:channel.name,channelAvatar:assets[channel.avatar_asset_id]?.url || avatar(channel.name),
      thumbnail:assets[post.cover_id]?.url || '/platforms/streamview/streamview.svg',videoUrl:media?.url || '', asset:media,
      watchUrl:`${publicBase}/watch/${post.id}`,viewCount:post.views ?? null,views:post.views ?? null,likeCount:post.like_count ?? null,dislikeCount:0,
      duration:duration(media?.duration),uploadDate:post.published_at || post.scheduled_at || post.created_at || null,origin:'studio',category:post.category || 'Nature'};
  });
  const videoIds = new Set(videos.map(v => v.id));
  const comments = {};
  const commentMap = new Map();
  for (const c of raw.comments || []) {
    const ownerId=allPosts.find(v=>v.id===c.post_id)?.account_id;
    const hiddenForOwner=(raw.youtube_ui?.[ownerId]?.user_management || []).filter(u=>u.mode==='hidden');
    if (c.hidden_by_channel || !videoIds.has(c.post_id) || hiddenForOwner.some(u=>u.user_id===c.author_account_id || u.user_name===c.author) || c.status === 'removed' || c.deleted || (!studio && c.status !== 'published')) continue;
    const item = {...c,commentId:c.id,userId:c.author_account_id || (c.owner_comment ? c.account_id : `reader:${c.author}`),userName:c.author,
      userAvatar:avatar(c.author),timestamp:c.created_at,createdAt:c.created_at,displayTimestamp:relativeTime(c.created_at,raw.clock?.now),likes:Number(c.liked || 0),isHearted:!!c.hearted,replies:[],videoId:c.post_id};
    if (c.owner_reply && !(raw.comments || []).some(child=>child.parent_id===c.id && child.linked_owner_reply && !child.deleted && child.status!=='removed')) item.replies.push({commentId:`owner:${c.id}`,userId:c.account_id,userName:accounts.find(a=>a.id===c.account_id)?.name || 'Creator',userAvatar:avatar(accounts.find(a=>a.id===c.account_id)?.name || 'Creator'),text:c.owner_reply,timestamp:c.owner_reply_at || c.created_at,displayTimestamp:relativeTime(c.owner_reply_at || c.created_at,raw.clock?.now),likes:0,replies:[],syntheticOwnerReply:true});
    commentMap.set(c.id,item);
  }
  for (const c of commentMap.values()) {
    if (c.parent_id && commentMap.has(c.parent_id)) commentMap.get(c.parent_id).replies.push(c);
    else (comments[c.post_id] ||= []).push(c);
  }
  const user = {userId:account.id,channelId:account.id,displayName:account.name,name:account.name,email:account.email || '',handle:account.handle,avatar:assets[account.avatar_asset_id]?.url || avatar(account.name),
    subscribedChannels:subscriptions.filter(x=>x.subscribed!==false).map(x=>x.channel_id || x.channelId),watchHistory:(p.history || []).map(x=>({...x,videoId:x.videoId || x.video_id,watchedAt:x.watchedAt || x.watched_at})),likedVideos:allPosts.filter(x=>(x.reactions_by_account?.[account.id] || (x.reactions_by_account?{}:x)).liked).map(x=>x.id),dislikedVideos:preferences.disliked_video_ids || [],watchLater:allPosts.filter(x=>(x.reactions_by_account?.[account.id] || (x.reactions_by_account?{}:x)).saved).map(x=>x.id),playlists,commentReactions:Object.fromEntries((raw.comments || []).filter(c=>c.liked || c.disliked).map(c=>[c.id,c.disliked?'dislike':'like']))};
  return {user_id:account.id,state:{data:{user,videos,comments,channels:accounts.map(a=>({...a,description:a.description || a.bio || '',channelId:a.id,avatar:assets[a.avatar_asset_id]?.url || avatar(a.name),banner:assets[a.banner_asset_id]?.url || '',subscriberCount:Number.isFinite(a.subscriber_count)?a.subscriber_count:Number.isFinite(a.subscriberCount)?a.subscriberCount:null,videoCount:allPosts.filter(p=>p.account_id===a.id && (studio || (p.status==='published' && p.visibility==='public'))).length,joinedDate:a.joined_at || null,links:a.links || [],videos:videos.filter(v=>v.channelId===a.id).map(v=>v.id)})),playlists,notifications:(p.notifications || []).map(n=>({...n,notificationId:n.notificationId || n.id,isRead:!!(n.isRead || n.read),videoId:n.videoId || n.video_id || n.post_id,message:n.message || n.text || n.title || 'Notification',text:n.text || n.message || n.title || 'Notification',timestamp:n.created_at || n.timestamp,displayTimestamp:relativeTime(n.created_at || n.timestamp,raw.clock?.now),thumbnail:n.thumbnail || assets[(raw.posts || []).find(p=>p.id===(n.videoId || n.video_id || n.post_id))?.cover_id]?.url || ''})),categories:['All',...new Set(videos.map(v=>v.category)),'Shorts'],userManagement:{hiddenUsers:managementList(management.hiddenUsers || management.hidden_users),managingModerators:managementList(management.managingModerators || management.managing_moderators),standardModerators:managementList(management.standardModerators || management.standard_moderators),approvedUsers:managementList(management.approvedUsers || management.approved_users),liveRedirectUsers:[]},reports:p.saved_reports || [],preferences,viewer:p,community:(raw.youtube_community || []).filter(p=>p.account_id===account.id && !p.deleted),operations:raw,accounts,selectedAccount:account.id}}};
}
const product = raw => mapState(raw);
export const action = async (actionName, id, data = {}) => product(await request('/actions', {method:'POST',body:JSON.stringify({action:actionName,id,data})}));
const toggle = (list,id) => list.includes(id) ? list.filter(x=>x!==id) : [...list,id];
async function viewerAction(name,data={},id=null){const s=await current();return action(name,id || mapState(s,true).user_id,data);}
async function viewer(){const s=await current();const id=mapState(s,true).user_id;return {id,ui:s.youtube_ui?.[id] || {},raw:s};}
async function current() { return request('/state'); }
async function react(postId, key) { const s = await current(); const post = s.posts.find(p=>p.id===postId);const id=mapState(s,true).user_id;const prior=post?.reactions_by_account?.[id] || (post?.reactions_by_account?{}:post);return action('post.react',postId,{[key]:!prior?.[key],actor_account_id:id}); }
async function upload(file,onProgress) { onProgress?.(null); const asset = await request(`/uploads?filename=${encodeURIComponent(file.name)}`,{method:'POST',body:file,headers:{'Content-Type':file.type || 'application/octet-stream'}}); onProgress?.(100); return asset; }
export const api = {
  baseUrl:API_BASE, getBootstrap:async()=>{await getConfig();return product(await current());},getInfo:()=>request('/config'),getOperations:current,
  selectAccount:async id=>{writeLocal(ACCOUNT_KEY,id); return api.getBootstrap();},
  updateVideo:async(id,updates)=>{
    if ('media_ids' in updates) {
      const state=await current(),post=state.posts.find(p=>p.id===id);
      if(post?.media_ids?.length && JSON.stringify(post.media_ids)!==JSON.stringify(updates.media_ids))
        throw new Error('You cannot replace an uploaded YouTube video. Upload a new video to get a new URL.');
    }
    return action('post.update',id,updates);
  },
  finalizeVideo:async()=>({ok:true,status:'draft'}), // host probe already verified bytes; uploading does not publish.
  publishVideo:id=>action('post.publish',id),
  perform:action,
  addComment:async({video_id,text,parent_comment_id})=>{const {id,raw}=await viewer();const post=raw.posts.find(p=>p.id===video_id);return parent_comment_id && post?.account_id===id && !String(parent_comment_id).startsWith('owner:')?action('comment.reply',parent_comment_id,{text}):action('comment.create',null,{post_id:video_id,text,parent_id:parent_comment_id || null,account_id:id});},
  toggleCommentLike:async id=>{const s=await current();return action('comment.like',id,{liked:!s.comments.find(c=>c.id===id)?.liked});},
  toggleCommentDislike:async id=>{const s=await current();return action('youtube.comment.react',id,{disliked:!s.comments.find(c=>c.id===id)?.disliked});},toggleCommentHeart:async id=>{const s=await current();return action('youtube.comment.react',id,{hearted:!s.comments.find(c=>c.id===id)?.hearted});},
  removeComment:id=>String(id).startsWith('owner:') ? action('youtube.comment.delete',id.slice(6),{owner_reply:true}) : action('youtube.comment.delete',id),
  approveComment:id=>action('comment.moderate',id,{status:'published',reason:'Approved after review'}),
  reportComment:(id,reason,details)=>action('comment.report',id,{reason:String(reason).toLowerCase(),details:String(details || '')}),
  toggleLike:id=>react(id,'liked'),toggleWatchLater:id=>react(id,'saved'),
  toggleDislike:async id=>{const {ui}=await viewer();return viewerAction('youtube.preferences.update',{disliked_video_ids:toggle(ui.preferences?.disliked_video_ids || [],id)});},
  addToHistory:id=>viewerAction('youtube.history.add',{video_id:id}),
  removeFromHistory:id=>viewerAction('youtube.history.remove',{video_id:id}),clearHistory:()=>viewerAction('youtube.history.clear'),
  toggleSubscription:async channelId=>{const {ui}=await viewer();const entry=(ui.subscriptions || []).find(s=>(s.channel_id || s.channelId || s)===channelId);return viewerAction('youtube.subscription.update',{channel_id:channelId,subscribed:!entry || entry.subscribed===false,notification_mode:'personalized'});},
  setSubscription:(channelId,subscribed,notification_mode)=>viewerAction('youtube.subscription.update',{channel_id:channelId,subscribed,notification_mode}),
  createPlaylist:payload=>viewerAction('youtube.playlist.create',{...payload,privacy:payload.privacy?.toLowerCase()}),
  updatePlaylist:(id,payload)=>action('youtube.playlist.update',id,{...payload,privacy:payload.privacy?.toLowerCase()}),
  deletePlaylist:id=>action('youtube.playlist.delete',id),
  togglePlaylistVideo:(id,videoId)=>action('youtube.playlist.toggle',id,{video_id:videoId}),
  markNotificationRead:notification_id=>viewerAction('youtube.notification.read',{notification_id}),markAllNotificationsRead:()=>viewerAction('youtube.notification.read_all'),
  hideUser:(user_id,user_name)=>viewerAction('youtube.user.moderate',{user_id,user_name,mode:'hidden',enabled:true}),
  unhideUser:user_id=>viewerAction('youtube.user.moderate',{user_id,mode:'hidden',enabled:false}),
  addModerator:(user_id,user_name,user_avatar,moderatorType)=>viewerAction('youtube.user.moderate',{user_id,user_name,mode:moderatorType==='managing'?'managing_moderator':'standard_moderator',enabled:true}),
  removeModerator:(user_id,moderatorType)=>viewerAction('youtube.user.moderate',{user_id,mode:moderatorType==='managing'?'managing_moderator':'standard_moderator',enabled:false}),
  approveUser:(user_id,user_name)=>viewerAction('youtube.user.moderate',{user_id,user_name,mode:'approved',enabled:true}),
  saveSettings:settings=>viewerAction('youtube.settings.update',{settings}),
  saveProfile:profile=>viewerAction('youtube.profile.update',profile),
  savePreferences:preferences=>viewerAction('youtube.preferences.update',{...preferences,...('keep_watch_history' in preferences?{pause_watch_history:!preferences.keep_watch_history}:{})}),
  saveSubtitles:(id,payload)=>action('youtube.subtitle.save',id,payload),
  deleteSubtitles:(id,language)=>action('youtube.subtitle.delete',id,{language}),
  saveReport:(name,query)=>viewerAction('youtube.report.save',{name,query}),
  getAnalytics:query=>request(`/youtube/analytics?${new URLSearchParams(Object.entries(query).filter(([,v])=>v!==null && v!==undefined && v!==''))}`),
  createCommunity:payload=>viewerAction('youtube.community.create',payload),
  deleteVideo:id=>action('youtube.video.delete',id,{confirmed:true}),
  trashVideo:id=>action('post.trash',id),restoreVideo:id=>action('post.restore',id), // Legacy bridge compatibility; no native recovery UI.
  uploadFiles:async(files,{onProgress}={})=>({files:await Promise.all(files.map(f=>upload(f,onProgress)))}),
  listFiles:async()=>({files:(await current()).assets}),
  uploadVideo:async({file,title,description='',visibility='private'},{onProgress}={})=>{
    const asset=await upload(file,onProgress);const s=await current();const account=mapState(s,true).user_id;
    const existing=new Set(s.posts.map(p=>p.id));const next=await action('post.create',null,{platform:'youtube',account_id:account,kind:classifyYouTubeUpload(asset),title,description,visibility:String(visibility).toLowerCase(),media_ids:[asset.id],source_project_id:asset.source_project_id || null});next.created_video_id=next.state.data.videos.find(v=>!existing.has(v.id))?.id;return next;
  },
};
