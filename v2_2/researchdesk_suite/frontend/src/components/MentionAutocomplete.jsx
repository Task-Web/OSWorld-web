import Avatar from './Avatar';

import React, { useEffect, useRef } from 'react';
import './MentionAutocomplete.css';

function MentionAutocomplete({ users, selectedIndex, onSelect, onHover, onClose }) {
  const listRef = useRef(null);

  useEffect(() => {
    if (!listRef.current) return;
    const selected = listRef.current.querySelector('.mention-autocomplete-item.selected');
    if (selected) {
      selected.scrollIntoView({ block: 'nearest' });
    }
  }, [selectedIndex, users]);

  if (users.length === 0) {
    return null;
  }

  return (
    <div className="mention-autocomplete">
      <div className="mention-autocomplete-header">
        Mention a user
      </div>
      <div className="mention-autocomplete-list" ref={listRef}>
        {users.map((user, index) => (
          <div
            key={user.userId}
            className={`mention-autocomplete-item ${index === selectedIndex ? 'selected' : ''}`}
            onMouseEnter={() => onHover(index)}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onSelect(user)}
          >
            <Avatar
              src={user.avatar}
              alt={user.displayName}
              className="mention-user-avatar"
            />
            <div className="mention-user-info">
              <div className="mention-user-name">
                {user.displayName}
                <span className="mention-user-fullname">({user.fullName})</span>
              </div>
              <div className="mention-user-title">{user.title}</div>
            </div>
            <div className={`mention-user-status ${user.status}`}>
              <span className="status-dot" />
            </div>
          </div>
        ))}
      </div>
      <div className="mention-autocomplete-footer">
        Use ↑ ↓ to navigate, Enter to select, Esc to dismiss
      </div>
    </div>
  );
}

export default MentionAutocomplete;
