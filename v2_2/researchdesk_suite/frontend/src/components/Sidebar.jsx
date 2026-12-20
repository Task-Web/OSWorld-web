import Avatar from './Avatar';

import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import Icon from './Icon';
import './Sidebar.css';

function Sidebar() {
  const { state, sendInvitation, createChannel } = useApp();
  const location = useLocation();
  const navigate = useNavigate();
  const [showCreateChannel, setShowCreateChannel] = useState(false);
  const [showInviteTeammates, setShowInviteTeammates] = useState(false);
  const [newChannelName, setNewChannelName] = useState('');
  const [newChannelDesc, setNewChannelDesc] = useState('');
  const [isPrivateChannel, setIsPrivateChannel] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('');
  const [collapsedSections, setCollapsedSections] = useState({
    starred: false,
    channels: false,
    dms: false,
  });

  if (!state || !state.channels || !state.currentUser) {
    return <div className="sidebar">Loading...</div>;
  }

  const starredChannels = state.channels.filter(ch => ch.isStarred && ch.members.includes(state.currentUser.userId));
  const publicChannels = state.channels.filter(ch => !ch.isPrivate && !ch.isStarred && ch.members.includes(state.currentUser.userId));
  const privateChannels = state.channels.filter(ch => ch.isPrivate && ch.members.includes(state.currentUser.userId));

  const getStatusColor = (status) => {
    switch (status) {
      case 'online': return '#2BAC76';
      case 'away': return '#CCCCCC';
      case 'busy': return '#E01E5A';
      default: return '#CCCCCC';
    }
  };

  const isActive = (path) => location.pathname === path;
  const toggleSection = (key) => {
    setCollapsedSections(prev => ({ ...prev, [key]: !prev[key] }));
  };

  const handleKeyToggle = (event, key) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      toggleSection(key);
    }
  };

  return (
    <div className="sidebar">
      <div className="workspace-header">
        <div className="workspace-switch">
          <div className="workspace-info">
            <span className="workspace-name">{state.workspace.workspaceName}</span>
          </div>
        </div>
      </div>

      <div className="sidebar-content">
        <div className="nav-section">
          <Link to="/threads" className={`nav-item ${isActive('/threads') ? 'active' : ''}`}>
            <Icon name="message" size={16} className="nav-icon" />
            <span>Threads</span>
          </Link>
          <Link to="/directories" className={`nav-item ${isActive('/directories') ? 'active' : ''}`}>
            <Icon name="users" size={16} className="nav-icon" />
            <span>Directories</span>
          </Link>
        </div>

        <div className="channels-section">
          {starredChannels.length > 0 && (
            <>
              <div
                className={`section-header ${collapsedSections.starred ? 'collapsed' : ''}`}
                onClick={() => toggleSection('starred')}
                role="button"
                tabIndex={0}
                aria-expanded={!collapsedSections.starred}
                onKeyDown={(e) => handleKeyToggle(e, 'starred')}
              >
                <span className="section-header-label">
                  <Icon name="star" size={12} />
                  Starred
                </span>
              </div>
              {!collapsedSections.starred && starredChannels.map(channel => (
                <Link
                  key={channel.channelId}
                  to={`/channel/${channel.channelId}`}
                  className={`channel-item ${isActive(`/channel/${channel.channelId}`) ? 'active' : ''}`}
                >
                  <span className="channel-icon">
                    {channel.isPrivate ? <Icon name="lock" size={12} /> : '#'}
                  </span>
                  <span>{channel.name}</span>
                </Link>
              ))}
            </>
          )}

          <div
            className={`section-header ${collapsedSections.channels ? 'collapsed' : ''}`}
            onClick={() => toggleSection('channels')}
            role="button"
            tabIndex={0}
            aria-expanded={!collapsedSections.channels}
            onKeyDown={(e) => handleKeyToggle(e, 'channels')}
          >
            <span>Channels</span>
          </div>
          {!collapsedSections.channels && publicChannels.map(channel => (
            <Link
              key={channel.channelId}
              to={`/channel/${channel.channelId}`}
              className={`channel-item ${isActive(`/channel/${channel.channelId}`) ? 'active' : ''}`}
            >
              <span className="channel-icon">#</span>
              <span>{channel.name}</span>
            </Link>
          ))}
          {!collapsedSections.channels && privateChannels.map(channel => (
            <Link
              key={channel.channelId}
              to={`/channel/${channel.channelId}`}
              className={`channel-item ${isActive(`/channel/${channel.channelId}`) ? 'active' : ''}`}
            >
              <span className="channel-icon">
                <Icon name="lock" size={12} />
              </span>
              <span>{channel.name}</span>
            </Link>
          ))}
          {!collapsedSections.channels && (
            <button className="add-channel-btn" onClick={() => setShowCreateChannel(true)}>
              <Icon name="plus" size={12} />
              <span>Create channel</span>
            </button>
          )}
        </div>

        <div className="dms-section">
          <div
            className={`section-header ${collapsedSections.dms ? 'collapsed' : ''}`}
            onClick={() => toggleSection('dms')}
            role="button"
            tabIndex={0}
            aria-expanded={!collapsedSections.dms}
            onKeyDown={(e) => handleKeyToggle(e, 'dms')}
          >
            <span>Direct messages</span>
          </div>
          {!collapsedSections.dms && state.dms.map(dm => {
            const otherUserId = dm.participants.find(id => id !== state.currentUser.userId);
            const otherUser = state.users.find(u => u.userId === otherUserId);
            return (
              <Link
                key={dm.dmId}
                to={`/dm/${dm.dmId}`}
                className={`dm-item ${isActive(`/dm/${dm.dmId}`) ? 'active' : ''}`}
              >
                <div className="dm-avatar-container">
                  <Avatar src={otherUser.avatar} alt={otherUser.displayName} className="dm-avatar" />
                  <span
                    className="status-dot"
                    style={{ backgroundColor: getStatusColor(otherUser.status) }}
                  />
                </div>
                <span>{otherUser.displayName}</span>
                {dm.unreadCount > 0 && <span className="unread-badge">{dm.unreadCount}</span>}
              </Link>
            );
          })}
          {!collapsedSections.dms && (
            <button className="add-channel-btn" onClick={() => setShowInviteTeammates(true)}>
              <Icon name="plus" size={12} />
              <span>Invite teammates</span>
            </button>
          )}
        </div>

      </div>

      {showCreateChannel && (
        <div className="modal-overlay" onClick={() => setShowCreateChannel(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Create a Channel</h2>
              <button onClick={() => setShowCreateChannel(false)}>✕</button>
            </div>
            <div className="modal-body">
              <form onSubmit={async (e) => {
                e.preventDefault();
                if (newChannelName.trim()) {
                  const channelId = await createChannel(newChannelName.trim(), newChannelDesc.trim(), isPrivateChannel);
                  setShowCreateChannel(false);
                  setNewChannelName('');
                  setNewChannelDesc('');
                  setIsPrivateChannel(false);
                  if (channelId) {
                    navigate(`/channel/${channelId}`);
                  }
                }
              }}>
                <div style={{ marginBottom: '16px' }}>
                  <label style={{ display: 'block', marginBottom: '8px', fontWeight: '600' }}>
                    Channel Name *
                  </label>
                  <input
                    type="text"
                    value={newChannelName}
                    onChange={(e) => setNewChannelName(e.target.value)}
                    placeholder="e.g. marketing"
                    required
                    style={{
                      width: '100%',
                      padding: '8px 12px',
                      borderRadius: '4px',
                      border: '1px solid #e0e0e0',
                      fontSize: '14px'
                    }}
                    autoFocus
                  />
                </div>
                <div style={{ marginBottom: '16px' }}>
                  <label style={{ display: 'block', marginBottom: '8px', fontWeight: '600' }}>
                    Description (optional)
                  </label>
                  <textarea
                    value={newChannelDesc}
                    onChange={(e) => setNewChannelDesc(e.target.value)}
                    placeholder="What's this channel about?"
                    style={{
                      width: '100%',
                      padding: '8px 12px',
                      borderRadius: '4px',
                      border: '1px solid #e0e0e0',
                      fontSize: '14px',
                      minHeight: '60px',
                      fontFamily: 'inherit'
                    }}
                  />
                </div>
                <div style={{ marginBottom: '20px' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={isPrivateChannel}
                      onChange={(e) => setIsPrivateChannel(e.target.checked)}
                    />
                    <span style={{ fontSize: '14px' }}>Make private</span>
                  </label>
                  <div style={{ fontSize: '12px', color: '#616061', marginTop: '4px', marginLeft: '24px' }}>
                    {isPrivateChannel ? 'Only invited members can see this channel' : 'Anyone in the workspace can join'}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: '8px' }}>
                  <button
                    type="submit"
                    style={{
                      padding: '8px 16px',
                      background: '#2BAC76',
                      color: 'white',
                      border: 'none',
                      borderRadius: '4px',
                      cursor: 'pointer',
                      fontWeight: '600'
                    }}
                  >
                    Create
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowCreateChannel(false)}
                    style={{
                      padding: '8px 16px',
                      background: '#f8f8f8',
                      color: '#1d1c1d',
                      border: '1px solid #e0e0e0',
                      borderRadius: '4px',
                      cursor: 'pointer'
                    }}
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}

      {showInviteTeammates && (
        <div className="modal-overlay" onClick={() => setShowInviteTeammates(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Invite Teammates</h2>
              <button onClick={() => setShowInviteTeammates(false)}>✕</button>
            </div>
            <div className="modal-body">
              <form onSubmit={async (e) => {
                e.preventDefault();
                if (inviteEmail.trim()) {
                  await sendInvitation(inviteEmail.trim());
                  setInviteEmail('');
                  setShowInviteTeammates(false);
                }
              }}>
                <div style={{ marginBottom: '16px' }}>
                  <label style={{ display: 'block', marginBottom: '8px', fontWeight: '600' }}>
                    Email Address *
                  </label>
                  <input
                    type="email"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="colleague@example.com"
                    required
                    style={{
                      width: '100%',
                      padding: '8px 12px',
                      borderRadius: '4px',
                      border: '1px solid #e0e0e0',
                      fontSize: '14px'
                    }}
                    autoFocus
                  />
                  <div style={{ fontSize: '12px', color: '#616061', marginTop: '8px' }}>
                    We'll send them an email invitation to join {state.workspace.workspaceName}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: '8px' }}>
                  <button
                    type="submit"
                    style={{
                      padding: '8px 16px',
                      background: '#2BAC76',
                      color: 'white',
                      border: 'none',
                      borderRadius: '4px',
                      cursor: 'pointer',
                      fontWeight: '600'
                    }}
                  >
                    Send Invitation
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowInviteTeammates(false)}
                    style={{
                      padding: '8px 16px',
                      background: '#f8f8f8',
                      color: '#1d1c1d',
                      border: '1px solid #e0e0e0',
                      borderRadius: '4px',
                      cursor: 'pointer'
                    }}
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default Sidebar;
