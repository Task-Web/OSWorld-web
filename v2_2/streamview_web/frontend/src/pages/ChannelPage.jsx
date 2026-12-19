
import React, { useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useData } from '../context/DataContext';
import './ChannelPage.css';

const ChannelPage = () => {
  const { channelId } = useParams();
  const navigate = useNavigate();
  const { data, toggleSubscription, showToast } = useData();
  const [activeTab, setActiveTab] = useState('videos');

  const channelFromList = data.channels.find(c => c.channelId === channelId);
  const isOwnChannel = channelId === data.user.channelId || channelId === data.user.userId;
  const fallbackChannel = isOwnChannel
    ? {
        channelId,
        name: data.user.displayName || 'Your Channel',
        handle: data.user.handle || '@you',
        avatar: data.user.avatar,
        banner: '/platforms/streamview/streamview.svg',
        description: 'Welcome to your official channel.',
        subscriberCount: null,
        videoCount: 0,
        joinedDate: '2020-01-01',
        links: [],
        videos: [],
      }
    : null;
  const channel = channelFromList || fallbackChannel;
  const channelVideos = data.videos.filter((video) => {
    if (video.channelId === channelId) return true;
    return isOwnChannel && video.origin === 'studio' && !video.channelId;
  });
  const isSubscribed = channel ? data.user.subscribedChannels.includes(channelId) : false;

  if (!channel) {
    return <div style={{ padding: '24px' }}>Channel not found</div>;
  }
  const channelVideoCount = channelVideos.length;
  const channelPlaylists=data.playlists.filter(p=>p.creatorId===channelId && (isOwnChannel || p.privacy==='Public'));
  const posts=(data.operations.youtube_community || []).filter(p=>p.account_id===channelId && !p.deleted && p.visibility==='public');

  const formatViewCount = (count) => {
    if(!Number.isFinite(count))return '—';
    if (count >= 1000000) return `${(count / 1000000).toFixed(1)}M`;
    if (count >= 1000) return `${(count / 1000).toFixed(0)}K`;
    return count.toString();
  };

  const formatTimeAgo = (dateString) => {
    const now = new Date(data.operations?.clock?.now || Date.now());
    const date = new Date(dateString);
    const diff = now - date;
    const days = Math.floor(diff / 86400000);
    const months = Math.floor(days / 30);
    const years = Math.floor(days / 365);

    if (years > 0) return `${years} year${years > 1 ? 's' : ''} ago`;
    if (months > 0) return `${months} month${months > 1 ? 's' : ''} ago`;
    if (days > 0) return `${days} day${days > 1 ? 's' : ''} ago`;
    return 'Today';
  };

  const handleSubscribe = async () => {
    try {
      await toggleSubscription(channelId);
      showToast(isSubscribed ? 'Unsubscribed' : 'Subscribed');
    } catch (err) {
      console.error(err);
    }
  };

  const handleVideoClick = (videoId) => {
    navigate(`/watch/${videoId}`);
  };

  return (
    <div className="channel-page">
      {channel.banner ? <img src={channel.banner} alt={channel.name} className="channel-banner" /> : <div className="channel-banner" style={{background:"linear-gradient(120deg,#517462,#182a21)"}}/>}

      <div className="channel-header">
        <div className="channel-header-content">
          <img src={channel.avatar} alt={channel.name} className="channel-avatar-xl" />
          <div className="channel-info">
            <h1 className="channel-name-large">{channel.name}</h1>
            <div className="channel-handle">{channel.handle}</div>
            <div className="channel-stats">
              {Number.isFinite(channel.subscriberCount)?formatViewCount(channel.subscriberCount):'—'} subscribers • {channelVideoCount} videos
            </div>
          </div>
          {!isOwnChannel && <button
            className={`subscribe-button ${isSubscribed ? 'subscribed' : ''}`}
            onClick={handleSubscribe}
          >
            {isSubscribed ? 'Subscribed' : 'Subscribe'}
          </button>}
        </div>
      </div>

      <div className="channel-tabs">
        <div
          className={`channel-tab ${activeTab === 'home' ? 'active' : ''}`}
          style={channel.home_tab_enabled===false?{display:'none'}:undefined}
          onClick={() => setActiveTab('home')}
        >
          Home
        </div>
        <div
          className={`channel-tab ${activeTab === 'videos' ? 'active' : ''}`}
          onClick={() => setActiveTab('videos')}
        >
          Videos
        </div>
        <div
          className={`channel-tab ${activeTab === 'playlists' ? 'active' : ''}`}
          onClick={() => setActiveTab('playlists')}
        >
          Playlists
        </div>
        <div
          className={`channel-tab ${activeTab === 'about' ? 'active' : ''}`}
          onClick={() => setActiveTab('about')}
        >
          About
        </div>
      </div>

      <div className="channel-content">
        {channel.pronouns && (channel.pronouns_visibility!=='subscribers' || isSubscribed || isOwnChannel) && <p className="text-sm text-gray-500 mb-4">{channel.pronouns}</p>}
        {activeTab === 'videos' && (
          <div className="channel-videos-grid">
            {channelVideos.map(video => (
              <div
                key={video.videoId}
                className="video-card"
                onClick={() => handleVideoClick(video.videoId)}
              >
                <div className="video-thumbnail-container">
                  <img src={video.thumbnail} alt={video.title} className="video-thumbnail" />
                  <span className="video-duration">{video.duration}</span>
                </div>
                <div className="video-info">
                  <div className="video-details" style={{ marginLeft: 0 }}>
                    <div className="video-title">{video.title}</div>
                    <div className="video-metadata">
                      {formatViewCount(video.viewCount)} views • {formatTimeAgo(video.uploadDate)}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'about' && (
          <div className="channel-about">
            <div className="about-section">
              <h3>Description</h3>
              <p>{channel.description}</p>
            </div>
            <div className="about-section">
              <h3>Channel Details</h3>
              {channel.joinedDate && <p>Joined {new Date(channel.joinedDate).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })}</p>}
              {channel.email && <p>Business inquiries: {channel.email}</p>}
            </div>
            {channel.links && channel.links.length > 0 && (
              <div className="about-section">
                <h3>Links</h3>
                <div className="about-links">
                  {channel.links.map((link, index) => (
                    <a key={index} href={typeof link==='string'?link:link.url} target="_blank" rel="noopener noreferrer" className="about-link">
                      {typeof link==='string'?link:link.title || link.url}
                    </a>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {activeTab === 'home' && channel.home_tab_enabled!==false && <div>{(channel.sections || [{id:'videos',title:'Videos'}]).map(section=><section key={section.id} className="mb-8"><h2 className="text-xl mb-4">{section.title}</h2>{/playlist/i.test(section.title || section.id)?<div className="channel-videos-grid">{channelPlaylists.map(p=><button className="text-left" key={p.playlistId} onClick={()=>navigate('/playlist/'+p.playlistId)}><img src={p.thumbnail} alt="" className="w-full rounded"/><strong>{p.name}</strong><p>{p.videoIds.length} videos</p></button>)}</div>:/post/i.test(section.title || section.id)?posts.map(p=><article key={p.id} className="border rounded p-4 my-3 whitespace-pre-wrap">{p.text}</article>):<div className="channel-videos-grid">{channelVideos.filter(v=>/short/i.test(section.title || section.id)?v.kind==='short':!/live|collaboration|subscription|featured channel/i.test(section.title || section.id)).slice(0,8).map(video=><button key={video.id} className="text-left" onClick={()=>handleVideoClick(video.id)}><img src={video.thumbnail} alt="" className="w-full rounded"/><strong className="text-sm">{video.title}</strong><p className="text-xs text-gray-500">{formatViewCount(video.viewCount)} views</p></button>)}</div>}</section>)}</div>}

        {activeTab === 'playlists' && (
          <div>
            {channelPlaylists.length === 0 ? (
              <p style={{ color: 'var(--text-secondary)' }}>No playlists available</p>
            ) : (
              <div className="channel-videos-grid">
                {channelPlaylists
                  .map(playlist => (
                    <div key={playlist.playlistId} className="video-card" onClick={()=>navigate('/playlist/'+playlist.playlistId)}>
                      <div className="video-thumbnail-container">
                        <img src={playlist.thumbnail} alt={playlist.name} className="video-thumbnail" />
                        <span className="video-duration">{playlist.videoIds.length} videos</span>
                      </div>
                      <div className="video-info">
                        <div className="video-details" style={{ marginLeft: 0 }}>
                          <div className="video-title">{playlist.name}</div>
                          <div className="video-metadata">{playlist.privacy}</div>
                        </div>
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default ChannelPage;
