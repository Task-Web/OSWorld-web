
import React, { useState } from 'react';
import { useApp } from '../context/AppContext';
import Message from './Message';
import Icon from './Icon';
import MessageComposer from './MessageComposer';
import './ThreadPanel.css';

function ThreadPanel() {
  const { state, activeThread, setActiveThread, addMessage, addMessageWithAttachments, toggleThreadFollow } = useApp();
  const [alsoSend, setAlsoSend] = useState(false);

  if (!activeThread) return null;

  const thread = state.threads[activeThread];
  if (!thread) return null;
  const threadChannel = thread.channelId
    ? state.channels.find((ch) => ch.channelId === thread.channelId)
    : null;

  const parentMessage = Object.values(state.messages)
    .flat()
    .find(m => m.messageId === thread.parentMessageId);

  if (!parentMessage) return null;

  const threadMessages = Object.values(state.messages)
    .flat()
    .filter(m => m.threadId === activeThread)
    .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));

  const isFollowing = thread.followers.includes(state.currentUser.userId);

  const handleSendReply = async (content, attachments = [], mentions = []) => {
    if (attachments.length > 0 || mentions.length > 0) {
      await addMessageWithAttachments(thread.channelId, thread.dmId, content, attachments, mentions, activeThread);
    } else {
      await addMessage(thread.channelId, thread.dmId, content, activeThread);
    }
    if (alsoSend && thread.channelId) {
      if (attachments.length > 0 || mentions.length > 0) {
        await addMessageWithAttachments(thread.channelId, null, content, attachments, mentions);
      } else {
        await addMessage(thread.channelId, null, content);
      }
    }
  };

  return (
    <div className="thread-panel">
      <div className="thread-header">
        <h3>Thread</h3>
        <div className="thread-actions">
          <button
            className={`follow-btn ${isFollowing ? 'following' : ''}`}
            onClick={() => toggleThreadFollow(activeThread)}
          >
            {isFollowing ? '✓ Following' : 'Follow'}
          </button>
          <button className="close-btn" onClick={() => setActiveThread(null)}>
            <Icon name="close" size={14} />
          </button>
        </div>
      </div>

      <div className="thread-content">
        <div className="thread-parent">
          <Message
            message={parentMessage}
            channelId={thread.channelId}
            dmId={thread.dmId}
            showThreadButton={false}
          />
        </div>

        <div className="thread-replies-list">
          <div className="replies-count">
            {threadMessages.length} {threadMessages.length === 1 ? 'reply' : 'replies'}
          </div>
          {threadMessages.map(message => (
            <Message
              key={message.messageId}
              message={message}
              channelId={thread.channelId}
              dmId={thread.dmId}
              showThreadButton={false}
            />
          ))}
        </div>
      </div>

      <div className="thread-composer">
        <MessageComposer
          placeholder="Reply..."
          onSend={handleSendReply}
          channelId={thread.channelId}
          dmId={thread.dmId}
          threadId={activeThread}
          variant="thread"
          extraFooter={thread.channelId ? (
            <label className="thread-broadcast">
              <input
                type="checkbox"
                checked={alsoSend}
                onChange={(event) => setAlsoSend(event.target.checked)}
              />
              <span>Also send to #{threadChannel?.name || 'channel'}</span>
            </label>
          ) : null}
        />
      </div>
    </div>
  );
}

export default ThreadPanel;
