import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../apiClient';

const emptyData = {
  user: {
    userId: '',
    displayName: 'Loading...',
    email: '',
    handle: '',
    avatar: '/platforms/streamview/streamview.svg',
    subscribedChannels: [],
    watchHistory: [],
    likedVideos: [],
    dislikedVideos: [],
    watchLater: [],
    playlists: [],
    commentReactions: {},
  },
  videos: [],
  channels: [],
  comments: {},
  playlists: [],
  notifications: [],
  categories: [],
};

const normalizeData = (incoming) => {
  if (!incoming) return emptyData;
  return {
    ...emptyData,
    ...incoming,
    user: {
      ...emptyData.user,
      ...(incoming.user || {}),
    },
    comments: incoming.comments || {},
    videos: incoming.videos || [],
    channels: incoming.channels || [],
    playlists: incoming.playlists || [],
    notifications: incoming.notifications || [],
    categories: incoming.categories || [],
  };
};

const DataContext = createContext();

export const useData = () => {
  const context = useContext(DataContext);
  if (!context) {
    throw new Error('useData must be used within DataProvider');
  }
  return context;
};

export const DataProvider = ({ children }) => {
  const [state, setState] = useState(null);
  const [data, setData] = useState(emptyData);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [miniPlayer, setMiniPlayer] = useState(null);
  const actionVersion = useRef(0);
  const latestRevision = useRef(-1);
  const backgroundPending = useRef(false);
  const accept = useCallback(next => {
    const revision = Number(next.state?.data?.operations?.revision ?? 0);
    if (revision < latestRevision.current) return;
    latestRevision.current = revision;
    setState(next.state);
    setData(normalizeData(next.state?.data));
  }, []);

  const hydrate = useCallback(async (silent = false) => {
    if (silent && backgroundPending.current) return;
    if (silent) backgroundPending.current = true;
    else setLoading(true);
    const version = actionVersion.current;
    try {
      const next = await api.getBootstrap();
      const active = document.activeElement;
      const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(active?.tagName) || active?.isContentEditable;
      // Fetching lets the host deliver elapsed events; apply them when editing is idle.
      if (version === actionVersion.current && !(silent && typing)) accept(next);
      if (!silent) setError('');
    } catch (err) {
      if (!silent) setError(err.message || 'Failed to load state');
    } finally {
      if (silent) backgroundPending.current = false;
      else setLoading(false);
    }
  }, [accept]);

  useEffect(() => {
    hydrate();
    const timer = setInterval(() => hydrate(true), 4000);
    const onFocus = () => hydrate(true);
    window.addEventListener("focus", onFocus);
    return () => { clearInterval(timer); window.removeEventListener("focus", onFocus); };
  }, [hydrate]);

  const applyAction = useCallback(async (action, fallbackMessage) => {
    actionVersion.current++;
    try {
      const next = await action();
      actionVersion.current++;
      accept(next);
      setError('');
      return next;
    } catch (err) {
      const message = err.message || fallbackMessage || 'Request failed';
      setError(message);
      throw err;
    }
  }, [accept]);

  const selectAccount = useCallback(async id => applyAction(() => api.selectAccount(id)), [applyAction]);

  const refreshState = useCallback(async () => {
    await hydrate();
  }, [hydrate]);

  const addToWatchHistory = useCallback(
    async (videoId) => applyAction(() => api.addToHistory(videoId)),
    [applyAction]
  );

  const toggleLike = useCallback(
    async (videoId) => applyAction(() => api.toggleLike(videoId)),
    [applyAction]
  );

  const toggleDislike = useCallback(
    async (videoId) => applyAction(() => api.toggleDislike(videoId)),
    [applyAction]
  );

  const toggleWatchLater = useCallback(
    async (videoId) => applyAction(() => api.toggleWatchLater(videoId)),
    [applyAction]
  );

  const toggleSubscription = useCallback(
    async (channelId) => applyAction(() => api.toggleSubscription(channelId)),
    [applyAction]
  );

  const addComment = useCallback(
    async (videoId, text, parentCommentId = null) =>
      applyAction(() => api.addComment({ video_id: videoId, text, parent_comment_id: parentCommentId })),
    [applyAction]
  );

  const toggleCommentLike = useCallback(
    async (commentId) => applyAction(() => api.toggleCommentLike(commentId)),
    [applyAction]
  );

  const toggleCommentDislike = useCallback(
    async (commentId) => applyAction(() => api.toggleCommentDislike(commentId)),
    [applyAction]
  );

  const toggleCommentHeart = useCallback(
    async (commentId) => applyAction(() => api.toggleCommentHeart(commentId)),
    [applyAction]
  );

  const removeComment = useCallback(
    async (commentId) => applyAction(() => api.removeComment(commentId)),
    [applyAction]
  );

  const createPlaylist = useCallback(
    async (name, description, privacy) =>
      applyAction(() => api.createPlaylist({ name, description, privacy })),
    [applyAction]
  );

  const addToPlaylist = useCallback(
    async (playlistId, videoId) =>
      applyAction(() => api.togglePlaylistVideo(playlistId, videoId)),
    [applyAction]
  );

  const removeFromHistory = useCallback(
    async (videoId) => applyAction(() => api.removeFromHistory(videoId)),
    [applyAction]
  );

  const clearHistory = useCallback(
    async () => applyAction(() => api.clearHistory()),
    [applyAction]
  );

  const markNotificationAsRead = useCallback(
    async (notificationId) =>
      applyAction(() => api.markNotificationRead(notificationId)),
    [applyAction]
  );

  const markAllNotificationsAsRead = useCallback(
    async () => applyAction(() => api.markAllNotificationsRead()),
    [applyAction]
  );

  const updateVideoDetails = useCallback(
    async (videoId, updates) => {
      return applyAction(() => api.updateVideo(videoId, updates), 'Failed to update video');
    },
    [applyAction]
  );

  const hideUser = useCallback(
    async (userId, userName, userAvatar = '') =>
      applyAction(() => api.hideUser(userId, userName, userAvatar)),
    [applyAction]
  );

  const unhideUser = useCallback(
    async (userId) => applyAction(() => api.unhideUser(userId)),
    [applyAction]
  );

  const addModerator = useCallback(
    async (userId, userName, userAvatar = '', moderatorType = 'standard') =>
      applyAction(() => api.addModerator(userId, userName, userAvatar, moderatorType)),
    [applyAction]
  );

  const removeModerator = useCallback(
    async (userId, moderatorType = 'standard') =>
      applyAction(() => api.removeModerator(userId, moderatorType)),
    [applyAction]
  );

  const reportComment = useCallback(
    async (commentId, reason, details = '') =>
      applyAction(() => api.reportComment(commentId, reason, details)),
    [applyAction]
  );

  const publishVideo = useCallback(
    async (videoId) => applyAction(() => api.publishVideo(videoId), 'Failed to publish video'),
    [applyAction]
  );

  const uploadVideo = useCallback(
    async (payload, options) =>
      applyAction(() => api.uploadVideo(payload, options), 'Failed to upload video'),
    [applyAction]
  );

  const showToast = useCallback((message) => {
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => {
      toast.remove();
    }, 3000);
  }, []);

  const value = useMemo(
    () => ({
      state,
      data,
      loading,
      error,
      refreshState,
      selectAccount,
      addToWatchHistory,
      toggleLike,
      toggleDislike,
      toggleWatchLater,
      toggleSubscription,
      addComment,
      toggleCommentLike,
      toggleCommentDislike,
      toggleCommentHeart,
      removeComment,
      createPlaylist,
      addToPlaylist,
      removeFromHistory,
      clearHistory,
      markNotificationAsRead,
      markAllNotificationsAsRead,
      updateVideoDetails,
      hideUser,
      unhideUser,
      addModerator,
      removeModerator,
      reportComment,
      publishVideo,
      uploadVideo,
      showToast,
      miniPlayer,
      setMiniPlayer,
    }),
    [
      state,
      data,
      loading,
      error,
      refreshState,
      selectAccount,
      addToWatchHistory,
      toggleLike,
      toggleDislike,
      toggleWatchLater,
      toggleSubscription,
      addComment,
      toggleCommentLike,
      toggleCommentDislike,
      toggleCommentHeart,
      removeComment,
      createPlaylist,
      addToPlaylist,
      removeFromHistory,
      clearHistory,
      markNotificationAsRead,
      markAllNotificationsAsRead,
      updateVideoDetails,
      hideUser,
      unhideUser,
      addModerator,
      removeModerator,
      reportComment,
      publishVideo,
      uploadVideo,
      showToast,
      miniPlayer,
    ]
  );

  if (loading && !state) {
    return <div className="app-loading">Loading your feed...</div>;
  }

  if (!state && error) return <div className="app-loading">{error}<button onClick={hydrate}>Retry connection</button></div>;

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
};
