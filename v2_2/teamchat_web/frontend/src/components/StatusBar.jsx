
import React, { useState } from 'react';
import Icon from './Icon';
import './StatusBar.css';

function StatusBar({ variant = 'floating' }) {
  const [dndEnabled, setDndEnabled] = useState(false);
  const className = `status-bar ${variant === 'inline' ? 'inline' : 'floating'}`;

  return (
    <div className={className}>
      <div className="status-bar-left">
        <div className="connection-status">
          <span className="connection-dot"></span>
          <span>Connected</span>
        </div>
      </div>
      <div className="status-bar-right">
        <button
          className={`dnd-toggle ${dndEnabled ? 'active' : ''}`}
          onClick={() => setDndEnabled(!dndEnabled)}
          title="Do Not Disturb"
        >
          <Icon name="bell" size={14} />
          {dndEnabled ? 'DND On' : 'DND Off'}
        </button>
      </div>
    </div>
  );
}

export default StatusBar;
