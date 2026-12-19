import PlaylistManager from '../studio/components/PlaylistManager';
import React from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useData } from '../context/DataContext';
import './HomePage.css';

const PlaylistPage = () => {
  const navigate = useNavigate();
  const { playlistId } = useParams();
  const { data } = useData();

  const playlist = data.playlists.find(p => p.playlistId === playlistId);

  if (!playlist) {
    return (
      <div className="home-page">
        <div style={{ marginBottom: '24px' }}>
          <h1>Playlist not found</h1>
          <p>The playlist you're looking for doesn't exist.</p>
        </div>
      </div>
    );
  }

  const playlistVideos = playlist.videoIds.map(id=>data.videos.find(v=>v.videoId===id)).filter(Boolean);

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

  return (
    <div className="home-page">
      <div style={{ marginBottom: '24px' }}>
        <h1>{playlist.name}</h1>{playlist.creatorId===data.selectedAccount && <details style={{marginTop:16}}><summary>Edit your playlists</summary><PlaylistManager studio={false}/></details>}
        <p>{playlist.privacy} • {playlistVideos.length} videos</p>
        {playlist.description && <p style={{ color: 'var(--text-secondary)', marginTop: '8px' }}>{playlist.description}</p>}
      </div>
      <div className="videos-grid">
        {playlistVideos.map(video => (
          <div
            key={video.videoId}
            className="video-card"
            onClick={() => navigate(`/watch/${video.videoId}`)}
          >
            <div className="video-thumbnail-container">
              <img
                src={video.thumbnail}
                alt={video.title}
                className="video-thumbnail"
              />
              <span className="video-duration">{video.duration}</span>
            </div>
            <div className="video-info">
              <img
                src={video.channelAvatar}
                alt={video.channelName}
                className="channel-avatar-small"
              />
              <div className="video-details">
                <div className="video-title">{video.title}</div>
                <div className="video-channel-name">{video.channelName}</div>
                <div className="video-metadata">
                  {formatViewCount(video.viewCount)} views • {formatTimeAgo(video.uploadDate)}
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

export default PlaylistPage;
