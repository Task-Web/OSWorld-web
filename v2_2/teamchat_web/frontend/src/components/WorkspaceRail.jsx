import Avatar from './Avatar';
import React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import Icon from './Icon';
import './WorkspaceRail.css';

function WorkspaceRail() {
  const { state } = useApp();
  const location = useLocation();
  const navigate = useNavigate();

  if (!state || !state.workspace || !state.currentUser) {
    return null;
  }

  const railItems = [
    { key: 'home', label: 'Home', icon: 'home', to: '/channel/general' },
    { key: 'dms', label: 'DMs', icon: 'message', to: '/all-dms' },
    { key: 'activity', label: 'Activity', icon: 'bell', to: '/mentions' }
  ];

  const isActive = (item) => {
    if (item.key === 'home') {
      return location.pathname.startsWith('/channel');
    }
    if (!item.to) return false;
    return location.pathname.startsWith(item.to);
  };

  const statusColors = {
    online: '#2BAC76',
    away: '#F2C744',
    busy: '#E01E5A',
    default: '#CCCCCC'
  };

  const statusColor = statusColors[state.currentUser.status] || statusColors.default;

  return (
    <div className="workspace-rail">
      <button
        className="rail-workspace"
        onClick={() => navigate('/channel/general')}
        title={state.workspace.workspaceName}
      >
        <Avatar src={state.workspace.icon} alt={state.workspace.workspaceName} />
      </button>

      <div className="rail-nav">
        {railItems.map((item) => (
          <button
            key={item.key}
            className={`rail-item ${isActive(item) ? 'active' : ''}`}
            onClick={() => (item.to ? navigate(item.to) : item.action?.())}
            title={item.label}
          >
            <Icon name={item.icon} size={20} />
            <span className="rail-label">{item.label}</span>
          </button>
        ))}
      </div>

      <div className="rail-footer">
        <button
          className="rail-user"
          onClick={() => navigate('/profile')}
          title={state.currentUser.displayName}
        >
          <div className="rail-user-avatar">
            <Avatar src={state.currentUser.avatar} alt={state.currentUser.displayName} />
            <span className="rail-status" style={{ backgroundColor: statusColor }} />
          </div>
        </button>
      </div>
    </div>
  );
}

export default WorkspaceRail;
