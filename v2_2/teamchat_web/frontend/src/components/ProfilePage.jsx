import Avatar from './Avatar';

import React, { useMemo, useState } from 'react';
import { useApp } from '../context/AppContext';
import './ProfilePage.css';

const FALLBACK_TIME_ZONES = [
  'UTC',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'America/Phoenix',
  'America/Sao_Paulo',
  'Europe/London',
  'Europe/Paris',
  'Europe/Berlin',
  'Europe/Madrid',
  'Europe/Rome',
  'Europe/Warsaw',
  'Europe/Moscow',
  'Africa/Johannesburg',
  'Asia/Dubai',
  'Asia/Kolkata',
  'Asia/Bangkok',
  'Asia/Shanghai',
  'Asia/Hong_Kong',
  'Asia/Tokyo',
  'Asia/Seoul',
  'Australia/Sydney',
  'Pacific/Auckland',
];

function ProfilePage() {
  const { state, updateUserProfile } = useApp();

  if (!state || !state.currentUser) {
    return <div className="profile-page">Loading...</div>;
  }

  const [isEditing, setIsEditing] = useState(false);
  const [formData, setFormData] = useState({
    fullName: state.currentUser.fullName,
    displayName: state.currentUser.displayName,
    title: state.currentUser.title,
    statusMessage: state.currentUser.statusMessage,
    email: state.currentUser.email,
    timeZone: state.currentUser.timeZone
  });

  const timeZoneOptions = useMemo(() => {
    let options = FALLBACK_TIME_ZONES;
    if (typeof Intl !== 'undefined' && typeof Intl.supportedValuesOf === 'function') {
      const supported = Intl.supportedValuesOf('timeZone');
      if (supported?.length) {
        options = supported;
      }
    }
    const current = state.currentUser.timeZone;
    const combined = current ? [current, ...options] : options;
    return Array.from(new Set(combined));
  }, [state.currentUser.timeZone]);

  const visibleTimeZones = useMemo(() => {
    const current = formData.timeZone;
    if (!current) return timeZoneOptions;
    if (timeZoneOptions.includes(current)) return timeZoneOptions;
    return [current, ...timeZoneOptions];
  }, [timeZoneOptions, formData.timeZone]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    await updateUserProfile(formData);
    setIsEditing(false);
  };

  const handleChange = (e) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value
    });
  };

  return (
    <div className="profile-page">
      <div className="profile-header">
        <h2>Your Profile</h2>
        {!isEditing && (
          <button
            className="edit-profile-btn"
            onClick={() => {
              setIsEditing(true);
            }}
          >
            Edit Profile
          </button>
        )}
      </div>

      <div className="profile-content">
        <div className="profile-avatar-section">
          <Avatar
            src={state.currentUser.avatar}
            alt={state.currentUser.displayName}
            className="profile-avatar-large"
          />
          <div className="profile-status">
            <span
              className="profile-status-dot"
              style={{
                backgroundColor: state.currentUser.status === 'online' ? '#2BAC76' :
                                state.currentUser.status === 'busy' ? '#E01E5A' : '#CCCCCC'
              }}
            />
            <span className="profile-status-text">
              {state.currentUser.status.charAt(0).toUpperCase() + state.currentUser.status.slice(1)}
            </span>
          </div>
        </div>

        {isEditing ? (
          <form className="profile-form" onSubmit={handleSubmit}>
            <div className="form-group">
              <label>Full Name</label>
              <input
                type="text"
                name="fullName"
                value={formData.fullName}
                onChange={handleChange}
                required
              />
            </div>

            <div className="form-group">
              <label>Display Name</label>
              <input
                type="text"
                name="displayName"
                value={formData.displayName}
                onChange={handleChange}
                required
              />
            </div>

            <div className="form-group">
              <label>Title</label>
              <input
                type="text"
                name="title"
                value={formData.title}
                onChange={handleChange}
              />
            </div>

            <div className="form-group">
              <label>Status Message</label>
              <input
                type="text"
                name="statusMessage"
                value={formData.statusMessage}
                onChange={handleChange}
                placeholder="What's your status?"
              />
            </div>

            <div className="form-group">
              <label>Email</label>
              <input
                type="email"
                name="email"
                value={formData.email}
                onChange={handleChange}
                required
              />
            </div>

            <div className="form-group">
              <label>Time Zone</label>
              <select
                name="timeZone"
                value={formData.timeZone}
                onChange={handleChange}
                className="time-zone-select"
                required
              >
                {visibleTimeZones.map((zone) => (
                  <option key={zone} value={zone}>
                    {zone}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-actions">
              <button type="submit" className="save-btn">Save Changes</button>
          <button
            type="button"
            className="cancel-btn"
            onClick={() => {
              setIsEditing(false);
              setFormData({
                fullName: state.currentUser.fullName,
                displayName: state.currentUser.displayName,
                title: state.currentUser.title,
                statusMessage: state.currentUser.statusMessage,
                    email: state.currentUser.email,
                    timeZone: state.currentUser.timeZone
                  });
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <div className="profile-info">
            <div className="info-group">
              <label>Full Name</label>
              <div className="info-value">{state.currentUser.fullName}</div>
            </div>

            <div className="info-group">
              <label>Display Name</label>
              <div className="info-value">{state.currentUser.displayName}</div>
            </div>

            <div className="info-group">
              <label>Title</label>
              <div className="info-value">{state.currentUser.title}</div>
            </div>

            <div className="info-group">
              <label>Status Message</label>
              <div className="info-value">
                {state.currentUser.statusMessage || <em>No status message</em>}
              </div>
            </div>

            <div className="info-group">
              <label>Email</label>
              <div className="info-value">{state.currentUser.email}</div>
            </div>

            <div className="info-group">
              <label>Time Zone</label>
              <div className="info-value">{state.currentUser.timeZone}</div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default ProfilePage;
