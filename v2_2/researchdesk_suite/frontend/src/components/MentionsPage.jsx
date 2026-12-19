import Avatar from './Avatar';

import React, { useState } from 'react';
import { formatDistanceToNow } from 'date-fns';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import './MentionsPage.css';

function MentionsPage() {
  const { state } = useApp();
  const navigate = useNavigate();
  const [filter, setFilter] = useState('all');

  const mentionsAndReactions = Object.entries(state.messages).flatMap(([key, messages]) => {
    return messages
      .filter(m => {
        const hasMention = m.content.includes(`@${state.currentUser.displayName}`);
        const hasReaction = m.reactions.some(r => r.users.includes(state.currentUser.userId));
        return hasMention || hasReaction;
      })
      .map(m => {
        const sender = state.users.find(u => u.userId === m.senderId);
        const channel = state.channels.find(ch => ch.channelId === key);
        const dm = state.dms.find(d => d.dmId === key);

        return {
          ...m,
          sender,
          channel,
          dm,
          locationKey: key,
          hasMention: m.content.includes(`@${state.currentUser.displayName}`),
          hasReaction: m.reactions.some(r => r.users.includes(state.currentUser.userId))
        };
      });
  }).sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));

  const handleItemClick = (item) => {
    if (item.channel) {
      navigate(`/channel/${item.channel.channelId}`);
    } else if (item.dm) {
      navigate(`/dm/${item.dm.dmId}`);
    }
  };

  return (
    <div className="mentions-page">
      <div className="mentions-header">
        <h2>Mentions & Reactions</h2>
        <div className="mentions-filters">
          <button
            className={`filter-btn ${filter === 'all' ? 'active' : ''}`}
            onClick={() => setFilter('all')}
          >
            All
          </button>
          <button
            className={`filter-btn ${filter === 'mentions' ? 'active' : ''}`}
            onClick={() => setFilter('mentions')}
          >
            Mentions
          </button>
          <button
            className={`filter-btn ${filter === 'reactions' ? 'active' : ''}`}
            onClick={() => setFilter('reactions')}
          >
            Reactions
          </button>
        </div>
      </div>

      <div className="mentions-list">
        {mentionsAndReactions
          .filter(item => {
            if (filter === 'mentions') return item.hasMention;
            if (filter === 'reactions') return item.hasReaction;
            return true;
          })
          .map(item => (
            <div
              key={item.messageId}
              className="mention-item"
              onClick={() => handleItemClick(item)}
            >
              <Avatar
                src={item.sender.avatar}
                alt={item.sender.displayName}
                className="mention-avatar"
              />
              <div className="mention-content">
                <div className="mention-meta">
                  {item.hasMention && <span className="mention-badge">Mention</span>}
                  {item.hasReaction && <span className="mention-badge">Reaction</span>}
                  <span className="mention-sender">{item.sender.fullName}</span>
                  <span className="mention-location">
                    {item.channel ? `#${item.channel.name}` : 'Direct Message'}
                  </span>
                  <span className="mention-time">
                    {formatDistanceToNow(new Date(item.timestamp), { addSuffix: true })}
                  </span>
                </div>
                <div className="mention-text">{item.content}</div>
              </div>
            </div>
          ))}

        {mentionsAndReactions.length === 0 && (
          <div className="no-mentions">
            <p>No mentions or reactions yet</p>
          </div>
        )}
      </div>
    </div>
  );
}

export default MentionsPage;
