import Avatar from './Avatar';

import React, { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { formatDistanceToNow } from 'date-fns';
import { useApp } from '../context/AppContext';
import Icon from './Icon';
import './SearchPage.css';

function SearchPage() {
  const { state } = useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchQuery, setSearchQuery] = useState('');
  const [activeTab, setActiveTab] = useState('all');

  useEffect(() => {
    if (location.state?.query !== undefined) {
      setSearchQuery(location.state.query);
    }
  }, [location.state]);

  const searchResults = {
    messages: [],
    channels: [],
    people: []
  };

  if (searchQuery.trim()) {
    const query = searchQuery.toLowerCase();

    Object.entries(state.messages).forEach(([key, messages]) => {
      messages.forEach(msg => {
        if (msg.content.toLowerCase().includes(query)) {
          const sender = state.users.find(u => u.userId === msg.senderId);
          const channel = state.channels.find(ch => ch.channelId === key);
          const dm = state.dms.find(d => d.dmId === key);

          searchResults.messages.push({
            ...msg,
            sender,
            channel,
            dm,
            locationKey: key
          });
        }
      });
    });

    state.channels.forEach(channel => {
      if (channel.name.toLowerCase().includes(query) ||
          channel.description.toLowerCase().includes(query)) {
        searchResults.channels.push(channel);
      }
    });

    state.users.forEach(user => {
      if (user.fullName.toLowerCase().includes(query) ||
          user.email.toLowerCase().includes(query)) {
        searchResults.people.push(user);
      }
    });
  }

  const handleMessageClick = (result) => {
    if (result.channel) {
      navigate(`/channel/${result.channel.channelId}`);
    } else if (result.dm) {
      navigate(`/dm/${result.dm.dmId}`);
    }
  };

  return (
    <div className="search-page">
      <div className="search-header">
        <input
          type="text"
          className="search-input"
          placeholder="Search messages, channels, and people..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          autoFocus
        />
      </div>

      <div className="search-tabs">
        <button
          className={`search-tab ${activeTab === 'all' ? 'active' : ''}`}
          onClick={() => setActiveTab('all')}
        >
          All
        </button>
        <button
          className={`search-tab ${activeTab === 'messages' ? 'active' : ''}`}
          onClick={() => setActiveTab('messages')}
        >
          Messages ({searchResults.messages.length})
        </button>
        <button
          className={`search-tab ${activeTab === 'channels' ? 'active' : ''}`}
          onClick={() => setActiveTab('channels')}
        >
          Channels ({searchResults.channels.length})
        </button>
        <button
          className={`search-tab ${activeTab === 'people' ? 'active' : ''}`}
          onClick={() => setActiveTab('people')}
        >
          People ({searchResults.people.length})
        </button>
      </div>

      <div className="search-results">
        {!searchQuery.trim() && (
          <div className="search-empty">
            <p>Start typing to search</p>
          </div>
        )}

        {searchQuery.trim() && (activeTab === 'all' || activeTab === 'messages') && searchResults.messages.length > 0 && (
          <div className="search-section">
            <h3>Messages</h3>
            {searchResults.messages.map(result => (
              <div
                key={result.messageId}
                className="search-result-item"
                onClick={() => handleMessageClick(result)}
              >
                <Avatar src={result.sender.avatar} alt={result.sender.displayName} className="result-avatar" />
                <div className="result-content">
                  <div className="result-meta">
                    <span className="result-sender">{result.sender.fullName}</span>
                    <span className="result-location">
                      {result.channel ? `#${result.channel.name}` : 'Direct Message'}
                    </span>
                    <span className="result-time">
                      {formatDistanceToNow(new Date(result.timestamp), { addSuffix: true })}
                    </span>
                  </div>
                  <div className="result-text">{result.content}</div>
                </div>
              </div>
            ))}
          </div>
        )}

        {searchQuery.trim() && (activeTab === 'all' || activeTab === 'channels') && searchResults.channels.length > 0 && (
          <div className="search-section">
            <h3>Channels</h3>
            {searchResults.channels.map(channel => (
                <div
                  key={channel.channelId}
                  className="search-result-item"
                  onClick={() => navigate(`/channel/${channel.channelId}`)}
                >
                  <div className="result-icon">
                    {channel.isPrivate ? <Icon name="lock" size={12} /> : '#'}
                  </div>
                <div className="result-content">
                  <div className="result-name">{channel.name}</div>
                  <div className="result-desc">{channel.description}</div>
                </div>
              </div>
            ))}
          </div>
        )}

        {searchQuery.trim() && (activeTab === 'all' || activeTab === 'people') && searchResults.people.length > 0 && (
          <div className="search-section">
            <h3>People</h3>
            {searchResults.people.map(person => (
              <div
                key={person.userId}
                className="search-result-item"
              >
                <Avatar src={person.avatar} alt={person.displayName} className="result-avatar" />
                <div className="result-content">
                  <div className="result-name">{person.fullName}</div>
                  <div className="result-desc">{person.title}</div>
                </div>
              </div>
            ))}
          </div>
        )}

        {searchQuery.trim() &&
         searchResults.messages.length === 0 &&
         searchResults.channels.length === 0 &&
         searchResults.people.length === 0 && (
          <div className="search-empty">
            <p>No results found for "{searchQuery}"</p>
          </div>
        )}
      </div>
    </div>
  );
}

export default SearchPage;
