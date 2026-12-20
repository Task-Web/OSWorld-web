import Avatar from './Avatar';

import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import MessageList from './MessageList';
import MessageComposer from './MessageComposer';
import Icon from './Icon';
import './DMView.css';

function DMView() {
  const { dmId } = useParams();
  const { state, addMessage, addMessageWithAttachments, startCall, showToast, markDmRead } = useApp();
  const [showSettings, setShowSettings] = useState(false);

  useEffect(() => {
    if (dmId) {
      markDmRead(dmId);
    }
  }, [dmId]);

  if (!state || !state.dms || !state.users || !state.currentUser) {
    return <div className="dm-view">Loading...</div>;
  }

  const dm = state.dms.find(d => d.dmId === dmId);

  if (!dm) {
    return <div className="dm-view">DM not found</div>;
  }

  const otherUserId = dm.participants.find(id => id !== state.currentUser.userId);
  const otherUser = state.users.find(u => u.userId === otherUserId);

  if (!otherUser) {
    return <div className="dm-view">User not found</div>;
  }

  const messages = state.messages[dmId] || [];
  const dmMessages = messages.filter(m => !m.threadId);

  const getStatusColor = (status) => {
    switch (status) {
      case 'online': return '#2BAC76';
      case 'away': return '#CCCCCC';
      case 'busy': return '#E01E5A';
      default: return '#CCCCCC';
    }
  };

  const handleSendMessage = async (content, attachments = [], mentions = []) => {
    if (attachments.length > 0 || mentions.length > 0) {
      await addMessageWithAttachments(null, dmId, content, attachments, mentions);
    } else {
      await addMessage(null, dmId, content);
    }
  };

  return (
    <div className="dm-view">
      <div className="dm-header">
        <div className="dm-header-left">
          <div className="dm-user-avatar-container">
            <Avatar src={otherUser.avatar} alt={otherUser.displayName} className="dm-user-avatar" />
            <span
              className="dm-status-dot"
              style={{ backgroundColor: getStatusColor(otherUser.status) }}
            />
          </div>
          <div className="dm-user-info">
            <h2 className="dm-user-name">{otherUser.fullName}</h2>
            {otherUser.statusMessage && (
              <div className="dm-user-status">{otherUser.statusMessage}</div>
            )}
          </div>
        </div>
        <div className="dm-header-right">
          <button
            className="header-btn"
            title="Start voice call"
            onClick={() => {
              startCall(dmId, 'voice').then(() => showToast('Voice call started'));
            }}
          >
            <Icon name="phone" size={14} />
          </button>
          <button
            className="header-btn"
            title="Start video call"
            onClick={() => {
              startCall(dmId, 'video').then(() => showToast('Video call started'));
            }}
          >
            <Icon name="video" size={14} />
          </button>
          <button
            className="header-btn"
            title="Conversation settings"
            onClick={() => setShowSettings(!showSettings)}
          >
            <Icon name="sliders" size={14} />
          </button>
        </div>
      </div>

      <MessageList messages={dmMessages} dmId={dmId} />

      <MessageComposer
        key={dmId}
        placeholder={`Message @${otherUser.displayName}`}
        onSend={handleSendMessage}
        channelId={null}
        dmId={dmId}
      />

      {showSettings && (
        <div className="modal-overlay" onClick={() => setShowSettings(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Conversation Settings</h2>
              <button onClick={() => setShowSettings(false)}>✕</button>
            </div>
            <div className="modal-body">
              <div style={{ marginBottom: '16px' }}>
                <h3 style={{ fontSize: '16px', marginBottom: '12px' }}>Conversation with {otherUser.fullName}</h3>
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', background: '#f8f8f8', borderRadius: '8px' }}>
                  <Avatar src={otherUser.avatar} alt={otherUser.displayName} style={{ width: '48px', height: '48px', borderRadius: '6px' }} />
                  <div>
                    <div style={{ fontWeight: '600' }}>{otherUser.fullName}</div>
                    <div style={{ fontSize: '13px', color: '#616061' }}>{otherUser.title}</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default DMView;
