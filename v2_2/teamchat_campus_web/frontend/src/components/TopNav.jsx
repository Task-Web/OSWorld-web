import React, { useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import Icon from './Icon';
import './TopNav.css';

function TopNav() {
  const { state } = useApp();
  const location = useLocation();
  const navigate = useNavigate();
  const [query, setQuery] = useState('');

  const placeholder = useMemo(() => {
    if (!state) return 'Search';
    const parts = location.pathname.split('/');
    if (parts[1] === 'channel') {
      const channel = state.channels.find((ch) => ch.channelId === parts[2]);
      return channel ? `Search in #${channel.name}` : 'Search channels';
    }
    if (parts[1] === 'dm') {
      const dm = state.dms.find((d) => d.dmId === parts[2]);
      if (!dm) return 'Search direct messages';
      const otherUserId = dm.participants.find((id) => id !== state.currentUser.userId);
      const otherUser = state.users.find((u) => u.userId === otherUserId);
      return otherUser ? `Search in @${otherUser.displayName}` : 'Search direct messages';
    }
    return 'Search';
  }, [location.pathname, state]);

  const handleSubmit = (event) => {
    event.preventDefault();
    navigate('/search', { state: { query } });
  };

  return (
    <div className="top-nav">
      <div className="top-nav-spacer" />
      <div className="top-nav-center">
        <div className="top-nav-nav">
          <button className="top-nav-btn" onClick={() => navigate(-1)} title="Back">
            <Icon name="back" size={16} />
          </button>
          <button className="top-nav-btn" onClick={() => navigate(1)} title="Forward">
            <Icon name="forward" size={16} />
          </button>
        </div>
        <form className="top-nav-search" onSubmit={handleSubmit}>
          <Icon name="search" size={16} className="top-nav-search-icon" />
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={placeholder}
            onFocus={() => {
              if (!location.pathname.startsWith('/search')) {
                navigate('/search', { state: { query } });
              }
            }}
          />
        </form>
      </div>

      <div className="top-nav-right" />
    </div>
  );
}

export default TopNav;
