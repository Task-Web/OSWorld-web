
import React from 'react';
import { useApp } from '../context/AppContext';
import Message from './Message';
import './MessageList.css';

function MessageList({ messages, channelId, dmId }) {
  const { state } = useApp();

  return (
    <div className="message-list">
      {messages.map(message => (
        <Message
          key={message.messageId}
          message={message}
          channelId={channelId}
          dmId={dmId}
        />
      ))}
    </div>
  );
}

export default MessageList;
