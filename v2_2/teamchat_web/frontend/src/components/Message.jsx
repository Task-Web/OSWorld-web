import Avatar from './Avatar';

import React, { useRef, useState } from 'react';
import { formatMessageTime } from '../utils/messageTime';
import { useApp } from '../context/AppContext';
import { parseMarkdown } from '../utils/markdownParser';
import { teamchatApi } from '../api/teamchatApi';
import { downloadAttachment, getFileIcon, resolveAttachmentUrl } from '../utils/fileHandler';
import FloatingEmojiPicker from './FloatingEmojiPicker';
import Icon from './Icon';
import './Message.css';

function Message({ message, channelId, dmId, showActionsOnHover = true, showThreadButton = true }) {
  const { state, addReaction, createThread, setActiveThread, editMessage, deleteMessage, togglePinMessage, showToast } = useApp();
  const emojiButtonRef = useRef(null);
  const [showActions, setShowActions] = useState(false);
  const [showEmojiPicker, setShowEmojiPicker] = useState(false);
  const [showMoreOptions, setShowMoreOptions] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [editContent, setEditContent] = useState(message.content);
  const [previewImage, setPreviewImage] = useState(null);

  if (!state || !state.users || !state.currentUser) {
    return null;
  }

  const sender = state.users.find(u => u.userId === message.senderId);
  if (!sender) {
    return null;
  }

  const threadReplies = message.threadId
    ? null
    : Object.values(state.threads || {}).find(t => t.parentMessageId === message.messageId);
  const replyCount = threadReplies?.replies?.length || 0;

  const channel = channelId ? state.channels.find(ch => ch.channelId === channelId) : null;
  const isPinned = channel ? (channel.pinnedMessages || []).includes(message.messageId) : false;

  const handleReaction = async (emoji) => {
    await addReaction(message.messageId, channelId, dmId, emoji);
    setShowEmojiPicker(false);
  };

  const handleEmojiToggle = (event) => {
    emojiButtonRef.current = event.currentTarget;
    setShowEmojiPicker((prev) => !prev);
  };

  const handleReplyInThread = async () => {
    const existingThread = Object.values(state.threads).find(t => t.parentMessageId === message.messageId);
    if (existingThread) {
      setActiveThread(existingThread.threadId);
    } else {
      const threadId = await createThread(message.messageId, channelId, dmId);
      setActiveThread(threadId);
    }
  };

  const handleEdit = async () => {
    if (editContent.trim() && editContent !== message.content) {
      await editMessage(message.messageId, channelId, dmId, editContent);
    }
    setIsEditing(false);
  };

  const handleDelete = async () => {
    if (window.confirm('Delete this message?')) {
      await deleteMessage(message.messageId, channelId, dmId);
    }
  };

  const handleShare = () => {
    const messageLink = channelId
      ? `${window.location.origin}/channel/${channelId}?message=${message.messageId}`
      : `${window.location.origin}/dm/${dmId}?message=${message.messageId}`;

    // Copy to clipboard
    navigator.clipboard.writeText(messageLink).then(() => {
      showToast('Message link copied to clipboard');
    }).catch(() => {
      // Fallback
      showToast('Link copied');
    });
  };

  const handlePin = async () => {
    if (channelId) {
      await togglePinMessage(message.messageId, channelId);
      setShowMoreOptions(false);
    }
  };

  const handleCopyText = () => {
    navigator.clipboard.writeText(message.content).then(() => {
      showToast('Message text copied');
    });
    setShowMoreOptions(false);
  };

  const handleDownloadAttachment = (attachment) => {
    downloadAttachment(attachment.url, attachment.name, teamchatApi.baseUrl);
  };

  // Parse message content for markdown and mentions
  const renderContent = () => {
    const content = message.content;

    // Replace mention syntax with styled mentions
    const mentionRegex = /@\[(.*?):(.*?)\]/g;
    const parts = [];
    let lastIndex = 0;
    let match;

    while ((match = mentionRegex.exec(content)) !== null) {
      // Add text before mention
      if (match.index > lastIndex) {
        const textBefore = content.substring(lastIndex, match.index);
        parts.push({ type: 'text', content: textBefore });
      }

      // Add mention
      const userId = match[1];
      const displayName = match[2];
      parts.push({ type: 'mention', userId, displayName });

      lastIndex = match.index + match[0].length;
    }

    // Add remaining text
    if (lastIndex < content.length) {
      parts.push({ type: 'text', content: content.substring(lastIndex) });
    }

    // Render parts
    return parts.map((part, index) => {
      if (part.type === 'mention') {
        const isSelf = part.userId === state.currentUser.userId;
        return (
          <span
            key={index}
            className={`mention ${isSelf ? 'mention-self' : ''}`}
            title={`@${part.displayName}`}
          >
            @{part.displayName}
          </span>
        );
      }
      // Parse markdown in text
      return <span key={index}>{parseMarkdown(part.content)}</span>;
    });
  };

  return (
    <div
      className="message"
      onMouseEnter={() => {
        if (showActionsOnHover) setShowActions(true);
      }}
      onMouseLeave={() => {
        if (showActionsOnHover) setShowActions(false);
        setShowMoreOptions(false);
      }}
    >
      <Avatar src={sender.avatar} alt={sender.displayName} className="message-avatar" />
      <div className="message-content">
        <div className="message-header">
          <span className="message-sender">{sender.fullName}</span>
          <span className="message-time">
            {formatMessageTime(message.timestamp, state)}
          </span>
          {message.isEdited && <span className="edited-label">(edited)</span>}
          {message.replyStatus === 'pending' && <span className="edited-label" role="status">Waiting for a reply…</span>}
          {message.replyStatus === 'failed' && <span className="edited-label" role="alert">Reply unavailable. Please try again.</span>}
          {isPinned && (
            <span className="pinned-label">
              <Icon name="pin" size={12} />
              Pinned
            </span>
          )}
        </div>

        {isEditing ? (
          <div className="message-edit">
            <textarea
              value={editContent}
              onChange={(e) => setEditContent(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleEdit();
                } else if (e.key === 'Escape') {
                  setIsEditing(false);
                  setEditContent(message.content);
                }
              }}
              autoFocus
            />
            <div className="edit-actions">
              <button onClick={handleEdit}>Save</button>
              <button onClick={() => {
                setIsEditing(false);
                setEditContent(message.content);
              }}>Cancel</button>
            </div>
          </div>
        ) : (
          <div className="message-text">
            {renderContent()}
          </div>
        )}

        {message.attachments && message.attachments.length > 0 && (
          <div className="message-attachments">
            {message.attachments.map((att, idx) => (
              <div key={idx} className="attachment">
                {att.type === 'image' ? (
                  <div className="attachment-image-wrapper">
                    <img
                      src={resolveAttachmentUrl(att.url, teamchatApi.baseUrl)}
                      alt={att.name}
                      className="attachment-image"
                      onClick={() => setPreviewImage({ url: resolveAttachmentUrl(att.url, teamchatApi.baseUrl), name: att.name })}
                      style={{ cursor: 'pointer' }}
                    />
                    <button
                      className="download-attachment-btn"
                      onClick={() => handleDownloadAttachment(att)}
                      title="Download"
                    >
                      <Icon name="download" size={12} />
                    </button>
                  </div>
                ) : (
                  <div className="attachment-file" onClick={() => handleDownloadAttachment(att)} style={{ cursor: 'pointer' }}>
                    <span className="file-icon">{getFileIcon(att.name)}</span>
                    <div className="file-info">
                      <div className="file-name">{att.name}</div>
                      <div className="file-size">{att.size}</div>
                    </div>
                    <span className="download-icon">
                      <Icon name="download" size={14} />
                    </span>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {message.reactions && message.reactions.length > 0 && (
          <div className="message-reactions">
            {message.reactions.map((reaction, idx) => (
              <button
                key={idx}
                className={`reaction ${reaction.users.includes(state.currentUser.userId) ? 'reacted' : ''}`}
                onClick={() => handleReaction(reaction.emoji)}
              >
                <span className="reaction-emoji">{reaction.emoji}</span>
                <span className="reaction-count">{reaction.users.length}</span>
              </button>
            ))}
            <button className="add-reaction-btn" onClick={handleEmojiToggle}>
              <Icon name="plus" size={12} />
            </button>
          </div>
        )}

        {replyCount > 0 && showThreadButton && (
          <button className="thread-replies" onClick={handleReplyInThread}>
            <Icon name="reply" size={14} />
            {replyCount} {replyCount === 1 ? 'reply' : 'replies'}
          </button>
        )}
      </div>

      {showActionsOnHover && showActions && (
        <div className="message-actions">
          <button
            ref={emojiButtonRef}
            onClick={handleEmojiToggle}
            title="Add reaction"
          >
            <Icon name="smile" size={14} />
          </button>
          <button onClick={handleReplyInThread} title="Reply in thread">
            <Icon name="reply" size={14} />
          </button>
          <button onClick={handleShare} title="Share message">
            <Icon name="share" size={14} />
          </button>
          {message.senderId === state.currentUser.userId && (
            <>
              <button onClick={() => setIsEditing(true)} title="Edit">
                <Icon name="edit" size={14} />
              </button>
              <button onClick={handleDelete} title="Delete">
                <Icon name="trash" size={14} />
              </button>
            </>
          )}
          <div className="more-menu-anchor">
            <button onClick={() => setShowMoreOptions(!showMoreOptions)} title="More options">
              <Icon name="more" size={14} />
            </button>
            {showMoreOptions && (
              <div className="more-options-menu">
                {channelId && (
                  <button onClick={handlePin}>
                    <Icon name="pin" size={14} />
                    {isPinned ? 'Unpin from channel' : 'Pin to channel'}
                  </button>
                )}
                <button onClick={handleCopyText}>
                  <Icon name="copy" size={14} />
                  Copy text
                </button>
                <button onClick={() => setShowMoreOptions(false)}>
                  <Icon name="close" size={14} />
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {previewImage && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Image attachment"
          className="attachment-lightbox"
          onKeyDown={(event) => {
            if (event.key === 'Escape') setPreviewImage(null);
          }}
        >
          <button type="button" autoFocus onClick={() => setPreviewImage(null)}>
            Close image
          </button>
          <img src={previewImage.url} alt={previewImage.name} />
        </div>
      )}

      <FloatingEmojiPicker
        anchorRef={emojiButtonRef}
        open={showEmojiPicker}
        onSelect={handleReaction}
        onClose={() => setShowEmojiPicker(false)}
        align="right"
      />
    </div>
  );
}

export default Message;
