
import React, { useMemo, useState } from 'react';
import { useApp } from '../context/AppContext';
import Message from './Message';
import MessageComposer from './MessageComposer';
import './ThreadsPage.css';

function ThreadsPage() {
  const { state, addMessage, addMessageWithAttachments, showToast } = useApp();

  const threadsArray = useMemo(() => {
    const allMessages = Object.values(state.messages || {}).flat();
    return Object.values(state.threads || {})
      .map((thread) => {
        const parentMessage = allMessages.find((m) => m.messageId === thread.parentMessageId);
        const channel = state.channels.find((ch) => ch.channelId === thread.channelId);
        const dm = state.dms.find((entry) => entry.dmId === thread.dmId);
        const replies = allMessages
          .filter((m) => m.threadId === thread.threadId)
          .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));
        const lastTimestamp = replies.length > 0
          ? replies[replies.length - 1].timestamp
          : parentMessage?.timestamp;

        return {
          ...thread,
          parentMessage,
          replies,
          channel,
          dm,
          lastTimestamp
        };
      })
      .filter((thread) => thread.parentMessage)
      .sort((a, b) => new Date(b.lastTimestamp) - new Date(a.lastTimestamp));
  }, [state.channels, state.dms, state.messages, state.threads]);

  const groupedThreads = useMemo(() => {
    return threadsArray.reduce((acc, thread) => {
      const key = thread.channelId || thread.dmId || 'unknown';
      if (!acc[key]) {
        acc[key] = {
          label: thread.channel
            ? `#${thread.channel.name}`
            : thread.dm
              ? 'Direct messages'
              : 'Threads',
          threads: []
        };
      }
      acc[key].threads.push(thread);
      return acc;
    }, {});
  }, [threadsArray]);

  const ThreadCard = ({ thread }) => {
    const [alsoSend, setAlsoSend] = useState(false);
    const channelName = thread.channel?.name;

    const handleSend = async (content, attachments = [], mentions = []) => {
      if (attachments.length > 0 || mentions.length > 0) {
        await addMessageWithAttachments(thread.channelId, thread.dmId, content, attachments, mentions, thread.threadId);
      } else {
        await addMessage(thread.channelId, thread.dmId, content, thread.threadId);
      }
      if (alsoSend && thread.channelId) {
        if (attachments.length > 0 || mentions.length > 0) {
          await addMessageWithAttachments(thread.channelId, null, content, attachments, mentions);
        } else {
          await addMessage(thread.channelId, null, content);
        }
        showToast(`Also sent to #${channelName}`);
      }
    };

    return (
      <div className="thread-card">
        <div className="thread-card-body">
          <Message
            message={thread.parentMessage}
            channelId={thread.channelId}
            dmId={thread.dmId}
            showActionsOnHover={false}
            showThreadButton={false}
          />
          {thread.replies.map((reply) => (
            <Message
              key={reply.messageId}
              message={reply}
              channelId={thread.channelId}
              dmId={thread.dmId}
              showActionsOnHover={false}
              showThreadButton={false}
            />
          ))}
        </div>
        <div className="thread-card-composer">
          <MessageComposer
            placeholder="Reply..."
            onSend={handleSend}
            channelId={thread.channelId}
            dmId={thread.dmId}
            threadId={thread.threadId}
            variant="thread"
            extraFooter={thread.channel ? (
              <label className="thread-broadcast">
                <input
                  type="checkbox"
                  checked={alsoSend}
                  onChange={(event) => setAlsoSend(event.target.checked)}
                />
                <span>Also send to #{thread.channel.name}</span>
              </label>
            ) : null}
          />
        </div>
      </div>
    );
  };

  return (
    <div className="threads-page">
      <div className="threads-header">
        <h2>Threads</h2>
      </div>

      <div className="threads-list">
        {Object.entries(groupedThreads).map(([key, group]) => (
          <div key={key} className="thread-group">
            <div className="thread-group-title">{group.label}</div>
            {group.threads.map((thread) => (
              <ThreadCard key={thread.threadId} thread={thread} />
            ))}
          </div>
        ))}

        {threadsArray.length === 0 && (
          <div className="no-threads">
            <p>No threads yet</p>
          </div>
        )}
      </div>
    </div>
  );
}

export default ThreadsPage;
