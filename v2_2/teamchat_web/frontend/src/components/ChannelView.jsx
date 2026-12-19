import Avatar from './Avatar';

import React, { useEffect, useState } from 'react';
import { formatMessageTime } from '../utils/messageTime';
import { useNavigate, useParams } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import MessageList from './MessageList';
import MessageComposer from './MessageComposer';
import Icon from './Icon';
import './ChannelView.css';

function ChannelView() {
  const { channelId } = useParams();
  const navigate = useNavigate();
  const {
    state,
    toggleChannelStar,
    addMessage,
    addMessageWithAttachments,
    showToast,
    updateChannelDescription,
    inviteChannelMember,
    removeChannelMember,
    createDm,
  } = useApp();
  const [showMembers, setShowMembers] = useState(false);
  const [showChannelSettings, setShowChannelSettings] = useState(false);
  const [showPinned, setShowPinned] = useState(false);
  const [inviteUserId, setInviteUserId] = useState('');

  useEffect(() => {
    setShowMembers(false);
    setShowPinned(false);
    setInviteUserId('');
  }, [channelId]);

  if (!state || !state.channels || !state.messages) {
    return <div className="channel-view">Loading...</div>;
  }

  const channel = state.channels.find(ch => ch.channelId === channelId);

  if (!channel) {
    return <div className="channel-view">Channel not found</div>;
  }

  const messages = state.messages[channelId] || [];
  const channelMessages = messages.filter(m => !m.threadId);
  const pinnedIds = channel.pinnedMessages || [];
  const pinnedMessages = pinnedIds
    .map((messageId) => messages.find((msg) => msg.messageId === messageId))
    .filter(Boolean);

  const handleSendMessage = async (content, attachments = [], mentions = []) => {
    if (attachments.length > 0 || mentions.length > 0) {
      await addMessageWithAttachments(channelId, null, content, attachments, mentions);
    } else {
      await addMessage(channelId, null, content);
    }
  };

  const availableMembers = state.users.filter((user) => !channel.members.includes(user.userId));

  const handleInviteMember = async () => {
    if (!inviteUserId) return;
    try {
      await inviteChannelMember(channelId, inviteUserId);
      setInviteUserId('');
      showToast('Member invited');
    } catch (error) {
      showToast(error.message || 'Failed to invite member', 'error');
    }
  };

  const handleMemberClick = async (userId) => {
    if (!state?.currentUser) return;
    if (userId === state.currentUser.userId) {
      showToast('This is you');
      return;
    }
    const existingDm = (state.dms || []).find((dm) => {
      const participants = dm.participants || [];
      return participants.length === 2
        && participants.includes(state.currentUser.userId)
        && participants.includes(userId);
    });
    if (existingDm) {
      setShowMembers(false);
      navigate(`/dm/${existingDm.dmId}`);
      return;
    }
    try {
      const dm = await createDm(userId);
      setShowMembers(false);
      navigate(`/dm/${dm.dmId}`);
    } catch (error) {
      showToast(error.message || 'Failed to start DM', 'error');
    }
  };

  const handleRemoveMember = async (userId, fullName) => {
    if (!channelId) return;
    const confirmRemoval = window.confirm(`Remove ${fullName} from #${channel.name}?`);
    if (!confirmRemoval) return;
    try {
      await removeChannelMember(channelId, userId);
      showToast('Member removed');
    } catch (error) {
      showToast(error.message || 'Failed to remove member', 'error');
    }
  };

  return (
    <div className="channel-view">
      <div className="channel-header">
        <div className="channel-header-left">
          <h2 className="channel-title">
            <span className="channel-title-icon">
              {channel.isPrivate ? <Icon name="lock" size={14} /> : '#'}
            </span>
            {channel.name}
          </h2>
          <button
            className={`star-btn ${channel.isStarred ? 'starred' : ''}`}
            onClick={() => toggleChannelStar(channelId)}
            title={channel.isStarred ? 'Starred' : 'Star channel'}
          >
            <Icon name="star" size={16} />
          </button>
        </div>
        <div className="channel-header-right">
          <button
            className="header-btn"
            onClick={() => {
              setShowPinned(false);
              setShowMembers(!showMembers);
            }}
            title="View members"
          >
            <Icon name="users" size={14} />
            <span>{channel.members.length}</span>
          </button>
          <button
            className="header-btn"
            title="View pinned messages"
            onClick={() => {
              setShowMembers(false);
              setShowPinned(!showPinned);
            }}
          >
            <Icon name="pin" size={14} />
          </button>
          <button
            className="header-btn"
            title="Channel settings"
            onClick={() => setShowChannelSettings(!showChannelSettings)}
          >
            <Icon name="sliders" size={14} />
          </button>
        </div>
      </div>

      {channel.description && (
        <div className="channel-description">
          {channel.description}
        </div>
      )}

      <MessageList messages={channelMessages} channelId={channelId} />

      <MessageComposer
        key={channelId}
        placeholder={`Message #${channel.name}`}
        onSend={handleSendMessage}
        channelId={channelId}
        dmId={null}
      />

      {showMembers && (
        <div className="members-panel">
          <div className="members-header">
            <h3>Members ({channel.members.length})</h3>
            <button onClick={() => setShowMembers(false)}>✕</button>
          </div>
          <div className="members-invite">
            <select
              value={inviteUserId}
              onChange={(event) => setInviteUserId(event.target.value)}
            >
              <option value="">Invite a member</option>
              {availableMembers.map((user) => (
                <option key={user.userId} value={user.userId}>
                  {user.fullName}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={handleInviteMember}
              disabled={!inviteUserId}
            >
              Invite
            </button>
          </div>
          {availableMembers.length === 0 && (
            <div className="members-empty">Everyone is already in this channel.</div>
          )}
          <div className="members-list">
            {channel.members.map(userId => {
              const user = state.users.find(u => u.userId === userId);
              if (!user) return null;
              const canRemove = state.currentUser && state.currentUser.userId !== userId;
              return (
                <div
                  key={userId}
                  className="member-item"
                  onClick={() => handleMemberClick(userId)}
                >
                  <Avatar src={user.avatar} alt={user.displayName} className="member-avatar" />
                  <div className="member-info">
                    <div className="member-name">{user.fullName}</div>
                    <div className="member-title">{user.title}</div>
                  </div>
                  <div className="member-actions">
                    {canRemove && (
                      <button
                        type="button"
                        className="member-remove-btn"
                        onClick={(event) => {
                          event.stopPropagation();
                          handleRemoveMember(userId, user.fullName);
                        }}
                        title="Remove from channel"
                      >
                        Remove
                      </button>
                    )}
                    <span className="member-status" style={{
                      backgroundColor: user.status === 'online' ? '#2BAC76' : user.status === 'busy' ? '#E01E5A' : '#CCCCCC'
                    }} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {showPinned && (
        <div className="pinned-panel">
          <div className="pinned-header">
            <h3>Pinned messages ({pinnedIds.length})</h3>
            <button onClick={() => setShowPinned(false)}>✕</button>
          </div>
          {pinnedMessages.length === 0 ? (
            <div className="pinned-empty">No pinned messages in this channel.</div>
          ) : (
            <div className="pinned-list">
              {pinnedMessages.map((msg) => {
                const sender = state.users.find((u) => u.userId === msg.senderId);
                return (
                  <div key={msg.messageId} className="pinned-item">
                    <div className="pinned-item-header">
                      <span className="pinned-sender">{sender?.fullName || 'Unknown user'}</span>
                      <span className="pinned-time">
                        {formatMessageTime(msg.timestamp, state)}
                      </span>
                    </div>
                    <div className="pinned-preview">{msg.content}</div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {showChannelSettings && (
        <div className="modal-overlay" onClick={() => setShowChannelSettings(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Channel Settings</h2>
              <button onClick={() => setShowChannelSettings(false)}>✕</button>
            </div>
            <div className="modal-body">
              <div style={{ marginBottom: '20px' }}>
                <label style={{ display: 'block', marginBottom: '8px', fontWeight: '600' }}>
                  Channel Description
                </label>
                <textarea
                  defaultValue={channel.description || ''}
                  placeholder="Add a description for this channel"
                  style={{
                    width: '100%',
                    minHeight: '80px',
                    padding: '8px',
                    borderRadius: '4px',
                    border: '1px solid #e0e0e0',
                    fontFamily: 'inherit'
                  }}
                  onBlur={(e) => {
                    if (e.target.value !== channel.description) {
                      updateChannelDescription(channelId, e.target.value);
                    }
                  }}
                />
              </div>
              <div>
                <button
                  style={{
                    padding: '8px 16px',
                    background: '#2BAC76',
                    color: 'white',
                    border: 'none',
                    borderRadius: '4px',
                    cursor: 'pointer',
                    fontWeight: '600'
                  }}
                  onClick={() => setShowChannelSettings(false)}
                >
                  Done
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}

export default ChannelView;
