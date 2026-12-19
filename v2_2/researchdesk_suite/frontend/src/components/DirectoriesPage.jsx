import Avatar from './Avatar';
import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import Icon from './Icon';
import './DirectoriesPage.css';

function DirectoriesPage() {
  const { state, createDm, showToast } = useApp();
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState('people');
  const [searchQuery, setSearchQuery] = useState('');

  const query = searchQuery.trim().toLowerCase();
  const currentUser = state?.currentUser;

  const getStatusColor = (status) => {
    switch (status) {
      case 'online':
        return '#2BAC76';
      case 'away':
        return '#CCCCCC';
      case 'busy':
        return '#E01E5A';
      default:
        return '#CCCCCC';
    }
  };

  const filteredUsers = useMemo(() => {
    const users = state?.users || [];
    const ordered = [...users].sort((a, b) => a.fullName.localeCompare(b.fullName));
    if (!query) return ordered;
    return ordered.filter((user) => {
      const haystack = [
        user.fullName,
        user.displayName,
        user.email,
        user.title,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [state?.users, query]);

  const filteredChannels = useMemo(() => {
    const channels = state?.channels || [];
    const ordered = [...channels].sort((a, b) => a.name.localeCompare(b.name));
    if (!query) return ordered;
    return ordered.filter((channel) => {
      const haystack = [channel.name, channel.description]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [state?.channels, query]);

  const handlePersonClick = async (userId) => {
    if (!currentUser) return;
    if (userId === currentUser.userId) {
      navigate('/profile');
      return;
    }
    const existingDm = (state?.dms || []).find((dm) => {
      const participants = dm.participants || [];
      return participants.length === 2
        && participants.includes(currentUser.userId)
        && participants.includes(userId);
    });
    if (existingDm) {
      navigate(`/dm/${existingDm.dmId}`);
      return;
    }
    try {
      const dm = await createDm(userId);
      if (dm?.dmId) {
        navigate(`/dm/${dm.dmId}`);
      } else {
        showToast('Unable to start DM', 'error');
      }
    } catch (error) {
      showToast(error.message || 'Failed to start DM', 'error');
    }
  };

  if (!state) {
    return <div className="directories-page">Loading...</div>;
  }

  return (
    <div className="directories-page">
      <div className="directories-header">
        <h2>Directories</h2>
        <div className="directories-tabs">
          <button
            className={`directories-tab ${activeTab === 'people' ? 'active' : ''}`}
            onClick={() => setActiveTab('people')}
          >
            People
          </button>
          <button
            className={`directories-tab ${activeTab === 'channels' ? 'active' : ''}`}
            onClick={() => setActiveTab('channels')}
          >
            Channels
          </button>
        </div>
      </div>

      <div className="directories-controls">
        <div className="directories-search">
          <Icon name="search" size={16} />
          <input
            type="text"
            placeholder={activeTab === 'people' ? 'Search people' : 'Search channels'}
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
          />
        </div>
      </div>

      <div className="directories-content">
        {activeTab === 'people' ? (
          filteredUsers.length > 0 ? (
            <div className="people-grid">
              {filteredUsers.map((user) => {
                const isCurrentUser = user.userId === currentUser?.userId;
                return (
                  <button
                    key={user.userId}
                    type="button"
                    className="people-card"
                    onClick={() => handlePersonClick(user.userId)}
                  >
                    <Avatar src={user.avatar} alt={user.fullName} className="people-avatar" />
                    <div className="people-info">
                      <div className="people-name">
                        <span className="people-status" style={{ backgroundColor: getStatusColor(user.status) }} />
                        <span>{user.fullName}</span>
                        {isCurrentUser && <span className="people-you">you</span>}
                      </div>
                      {user.title && <div className="people-title">{user.title}</div>}
                    </div>
                    {user.email && <div className="people-meta">{user.email}</div>}
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="directories-empty">No people found.</div>
          )
        ) : filteredChannels.length > 0 ? (
          <div className="channels-list">
            {filteredChannels.map((channel) => (
              <button
                key={channel.channelId}
                type="button"
                className="channel-row"
                onClick={() => navigate(`/channel/${channel.channelId}`)}
              >
                <span className="channel-icon">
                  {channel.isPrivate ? <Icon name="lock" size={12} /> : '#'}
                </span>
                <div className="channel-details">
                  <div className="channel-name">{channel.name}</div>
                  {channel.description && (
                    <div className="channel-description">{channel.description}</div>
                  )}
                </div>
                <div className="channel-meta">{channel.members.length} members</div>
              </button>
            ))}
          </div>
        ) : (
          <div className="directories-empty">No channels found.</div>
        )}
      </div>
    </div>
  );
}

export default DirectoriesPage;
