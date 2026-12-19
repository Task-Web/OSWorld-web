import React, { createContext, useContext, useCallback, useEffect, useRef, useState } from 'react';
import { teamchatApi } from '../api/teamchatApi';
import { buildAttachmentFromUpload } from '../utils/fileHandler';

const AppContext = createContext(null);
const COOKIE_NAME = import.meta.env.VITE_COOKIE_NAME || 'user_id';
const COOKIE_MAX_AGE = Number(import.meta.env.VITE_COOKIE_MAX_AGE || 60 * 60 * 24 * 30);

const applyCookieFromQuery = () => {
  if (typeof window === 'undefined') return false;
  const url = new URL(window.location.href);
  const override = url.searchParams.get('cookie');
  if (!override) return false;
  let cookie = `${COOKIE_NAME}=${encodeURIComponent(override)}; Path=/; SameSite=Lax`;
  if (Number.isFinite(COOKIE_MAX_AGE) && COOKIE_MAX_AGE > 0) {
    cookie += `; Max-Age=${Math.floor(COOKIE_MAX_AGE)}`;
  }
  document.cookie = cookie;
  url.searchParams.delete('cookie');
  const redirectUrl = `${url.pathname}${url.search}${url.hash}`;
  const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (currentUrl !== redirectUrl) {
    window.location.replace(redirectUrl);
    return true;
  }
  return false;
};

export const useApp = () => {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error('useApp must be used within AppProvider');
  }
  return context;
};

export const AppProvider = ({ children }) => {
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [activeThread, setActiveThread] = useState(null);
  const [toast, setToast] = useState(null);
  const [notifToasts, setNotifToasts] = useState([]);
  const seenNotifIds = useRef(new Set());

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3000);
  };

  const bootstrap = async () => {
    try {
      setLoading(true);
      const result = await teamchatApi.getWorkspace();
      setState(result.teamchat);
    } catch (error) {
      console.error(error);
      showToast(error.message || 'Failed to load workspace', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // Request browser notification permission on mount
    if ('Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission();
    }
    const redirected = applyCookieFromQuery();
    if (redirected) return;
    bootstrap();
  }, []);

  const updateFromServer = (teamchatState) => {
    setState(teamchatState);
  };

  const addMessage = async (channelId, dmId, content, threadId = null) => {
    const conversationId = channelId || dmId;
    const conversationType = channelId ? 'channel' : 'dm';
    const result = await teamchatApi.sendMessage({
      conversationId,
      conversationType,
      content,
      threadId,
    });
    updateFromServer(result.teamchat);
    return result.message;
  };

  const addMessageWithAttachments = async (channelId, dmId, content, attachments = [], mentions = [], threadId = null) => {
    const conversationId = channelId || dmId;
    const conversationType = channelId ? 'channel' : 'dm';
    const result = await teamchatApi.sendMessage({
      conversationId,
      conversationType,
      content,
      attachments,
      mentions,
      threadId,
    });
    updateFromServer(result.teamchat);
    return result.message;
  };

  const uploadAttachments = async (files) => {
    if (!files || files.length === 0) return [];
    const response = await teamchatApi.uploadFiles(files);
    const uploaded = response?.files || [];
    return uploaded.map(buildAttachmentFromUpload).filter(Boolean);
  };

  const addReaction = async (messageId, channelId, dmId, emoji) => {
    const conversationId = channelId || dmId;
    const result = await teamchatApi.toggleReaction({ conversationId, messageId, emoji });
    updateFromServer(result.teamchat);
  };

  const toggleChannelStar = async (channelId) => {
    const result = await teamchatApi.toggleStar(channelId);
    updateFromServer(result.teamchat);
    const channel = result.teamchat.channels.find((ch) => ch.channelId === channelId);
    showToast(channel?.isStarred ? 'Channel starred' : 'Channel unstarred');
  };

  const updateUserProfile = async (updates) => {
    const result = await teamchatApi.updateProfile(updates);
    updateFromServer(result.teamchat);
    showToast('Profile updated successfully');
  };

  const createThread = async (messageId, channelId, dmId) => {
    const conversationId = channelId || dmId;
    const conversationType = channelId ? 'channel' : 'dm';
    const result = await teamchatApi.createThread({ parentMessageId: messageId, conversationId, conversationType });
    updateFromServer(result.teamchat);
    setActiveThread(result.threadId);
    return result.threadId;
  };

  const toggleThreadFollow = async (threadId) => {
    const result = await teamchatApi.toggleThreadFollow(threadId);
    updateFromServer(result.teamchat);
    const thread = result.teamchat.threads[threadId];
    const isFollowing = thread?.followers?.includes(result.teamchat.currentUser.userId);
    showToast(isFollowing ? 'Thread followed' : 'Thread unfollowed');
  };

  const editMessage = async (messageId, channelId, dmId, newContent) => {
    const conversationId = channelId || dmId;
    const result = await teamchatApi.editMessage({ conversationId, messageId, content: newContent });
    updateFromServer(result.teamchat);
    showToast('Message updated');
  };

  const deleteMessage = async (messageId, channelId, dmId) => {
    const conversationId = channelId || dmId;
    const result = await teamchatApi.deleteMessage({ conversationId, messageId });
    updateFromServer(result.teamchat);
    showToast('Message deleted');
  };

  const togglePinMessage = async (messageId, channelId) => {
    const result = await teamchatApi.togglePin({ channelId, messageId });
    updateFromServer(result.teamchat);
    const channel = result.teamchat.channels.find((ch) => ch.channelId === channelId);
    const isPinned = (channel?.pinnedMessages || []).includes(messageId);
    showToast(isPinned ? 'Message pinned' : 'Message unpinned');
  };

  const joinChannel = async (channelId) => {
    const result = await teamchatApi.joinChannel(channelId);
    updateFromServer(result.teamchat);
    showToast('Joined channel successfully');
  };

  const leaveChannel = async (channelId) => {
    const result = await teamchatApi.leaveChannel(channelId);
    updateFromServer(result.teamchat);
    showToast('Left channel');
  };

  const updateChannelDescription = async (channelId, description) => {
    const result = await teamchatApi.updateChannelDescription({ channelId, description });
    updateFromServer(result.teamchat);
    showToast('Channel description updated');
  };

  const createChannel = async (name, description, isPrivate) => {
    const result = await teamchatApi.createChannel({ name, description, isPrivate });
    updateFromServer(result.teamchat);
    showToast(`Channel #${name} created successfully`);
    return result.channel?.channelId;
  };

  const inviteChannelMember = async (channelId, userId) => {
    const result = await teamchatApi.inviteChannelMember({ channelId, userId });
    updateFromServer(result.teamchat);
    return result.channel;
  };

  const removeChannelMember = async (channelId, userId) => {
    const result = await teamchatApi.removeChannelMember({ channelId, userId });
    updateFromServer(result.teamchat);
    return result.channel;
  };

  const createDm = async (participantId) => {
    const result = await teamchatApi.createDm({ participantId });
    updateFromServer(result.teamchat);
    return result.dm;
  };

  const startCall = async (dmId, type) => {
    const result = await teamchatApi.startCall({ dmId, type });
    updateFromServer(result.teamchat);
    return result.callId;
  };

  const endCall = async (callId, duration) => {
    const result = await teamchatApi.endCall({ callId, duration });
    updateFromServer(result.teamchat);
    showToast('Call ended');
  };

  const updateSettings = async (newSettings) => {
    const result = await teamchatApi.updateSettings(newSettings);
    updateFromServer(result.teamchat);
    showToast('Settings updated');
  };

  const sendInvitation = async (email) => {
    const result = await teamchatApi.sendInvitation(email);
    updateFromServer(result.teamchat);
    showToast(`Invitation sent to ${email}`);
  };

  const markDmRead = async (dmId) => {
    const result = await teamchatApi.markDmRead(dmId);
    updateFromServer(result.teamchat);
  };

  const markNotificationAsRead = async (notificationId) => {
    const result = await teamchatApi.markNotification(notificationId);
    updateFromServer(result.teamchat);
  };

  const clearAllNotifications = async () => {
    const result = await teamchatApi.clearNotifications();
    updateFromServer(result.teamchat);
    showToast('All notifications cleared');
  };

  const refreshState = async () => {
    const result = await teamchatApi.getWorkspace();
    updateFromServer(result.teamchat);
  };

  // ── Polling for dynamic events (time_data / action_data) ──
  useEffect(() => {
    if (loading || !state) return;
    // Seed seen IDs from initial notifications
    (state.notifications || []).forEach((n) => seenNotifIds.current.add(n.notificationId));

    const interval = setInterval(async () => {
      try {
        const result = await teamchatApi.getWorkspace();
        const tc = result.teamchat;
        if (!tc) return;

        // Detect new notifications
        const newNotifs = (tc.notifications || []).filter(
          (n) => !n.read && !seenNotifIds.current.has(n.notificationId)
        );
        newNotifs.forEach((n) => seenNotifIds.current.add(n.notificationId));

        if (newNotifs.length > 0) {
          // Show Slack-style toasts (max 3 at a time)
          const toasts = newNotifs.slice(0, 3).map((n) => ({
            id: n.notificationId,
            sender: n.senderName || n.senderId || 'Someone',
            channel: n.channelId ? `#${n.channelId}` : (n.dmId ? 'Direct Message' : ''),
            preview: n.preview || 'New message',
            dmId: n.dmId,
            channelId: n.channelId,
          }));
          setNotifToasts((prev) => [...prev, ...toasts].slice(-5));

          // Auto-dismiss after 5 seconds
          setTimeout(() => {
            setNotifToasts((prev) =>
              prev.filter((t) => !toasts.some((nt) => nt.id === t.id))
            );
          }, 5000);

          // Browser OS-level notifications (visible on top of all apps)
          if ('Notification' in window && Notification.permission === 'granted') {
            newNotifs.slice(0, 3).forEach((n) => {
              const sender = n.senderName || n.senderId || 'Someone';
              const where = n.channelId ? `#${n.channelId}` : 'Direct Message';
              try {
                new Notification(`${sender} — ${where}`, {
                  body: n.preview || 'New message',
                  tag: n.notificationId,
                  requireInteraction: false,
                });
              } catch { /* Notification API not available */ }
            });
          }

        }

        updateFromServer(tc);
      } catch {
        // Silently ignore poll errors
      }
    }, 3000);

    return () => clearInterval(interval);
  }, [loading, !!state]);

  const dismissNotifToast = useCallback((id) => {
    setNotifToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const value = {
    state,
    loading,
    activeThread,
    setActiveThread,
    updateState: updateFromServer,
    addMessage,
    addMessageWithAttachments,
    uploadAttachments,
    addReaction,
    toggleChannelStar,
    updateUserProfile,
    createThread,
    toggleThreadFollow,
    editMessage,
    deleteMessage,
    togglePinMessage,
    joinChannel,
    leaveChannel,
    updateChannelDescription,
    createChannel,
    inviteChannelMember,
    removeChannelMember,
    createDm,
    startCall,
    endCall,
    updateSettings,
    sendInvitation,
    markDmRead,
    markNotificationAsRead,
    clearAllNotifications,
    showToast,
    refreshState,
  };

  if (loading) {
    return <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh' }}>Loading workspace...</div>;
  }

  return (
    <AppContext.Provider value={value}>
      {children}
      {toast && (
        <div className={`toast ${toast.type}`}>
          {toast.message}
        </div>
      )}
      {notifToasts.length > 0 && (
        <div className="notification-toast-container">
          {notifToasts.map((nt) => (
            <div
              key={nt.id}
              className="notification-toast"
              onClick={() => dismissNotifToast(nt.id)}
            >
              <div className="notification-toast-header">
                <span className="notification-toast-sender">{nt.sender}</span>
                <span className="notification-toast-channel">{nt.channel}</span>
              </div>
              <div className="notification-toast-body">{nt.preview}</div>
            </div>
          ))}
        </div>
      )}
    </AppContext.Provider>
  );
};
