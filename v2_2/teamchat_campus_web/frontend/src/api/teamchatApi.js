const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000/api';

async function request(path, options = {}) {
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers = {
    ...(options.headers || {}),
  };
  if (!isFormData && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  const response = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    headers,
    ...options,
  });

  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}));
    const detail = errorBody.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item?.msg || 'Invalid request').join('; ')
      : typeof detail === 'string' ? detail : response.statusText || 'Request failed';
    throw new Error(message);
  }

  return response.json();
}

export const teamchatApi = {
  baseUrl: API_BASE,
  getWorkspace: () => request('/teamchat/workspace'),
  sendMessage: (data) =>
    request('/teamchat/message', { method: 'POST', body: JSON.stringify({
      conversation_id: data.conversationId,
      conversation_type: data.conversationType,
      content: data.content,
      attachments: data.attachments,
      mentions: data.mentions,
      thread_id: data.threadId,
    }) }),
  createThread: (data) =>
    request('/teamchat/thread', { method: 'POST', body: JSON.stringify({
      parent_message_id: data.parentMessageId,
      conversation_id: data.conversationId,
      conversation_type: data.conversationType,
    }) }),
  toggleReaction: (data) =>
    request('/teamchat/reaction', { method: 'POST', body: JSON.stringify({
      conversation_id: data.conversationId,
      message_id: data.messageId,
      emoji: data.emoji,
    }) }),
  editMessage: (data) =>
    request(`/teamchat/messages/${data.messageId}`, { method: 'PUT', body: JSON.stringify({
      conversation_id: data.conversationId,
      content: data.content,
    }) }),
  deleteMessage: (data) =>
    request(`/teamchat/messages/${data.messageId}`, { method: 'DELETE', body: JSON.stringify({
      conversation_id: data.conversationId,
    }) }),
  togglePin: (data) =>
    request('/teamchat/pin', { method: 'POST', body: JSON.stringify({ channel_id: data.channelId, message_id: data.messageId }) }),
  toggleStar: (channelId) =>
    request(`/teamchat/channel/star?channel_id=${encodeURIComponent(channelId)}`, { method: 'POST' }),
  updateChannelDescription: (data) =>
    request('/teamchat/channel/description', { method: 'POST', body: JSON.stringify({
      channel_id: data.channelId,
      description: data.description,
    }) }),
  createChannel: (data) =>
    request('/teamchat/channel', { method: 'POST', body: JSON.stringify({
      name: data.name,
      description: data.description,
      is_private: data.isPrivate,
    }) }),
  inviteChannelMember: (data) =>
    request('/teamchat/channel/member', { method: 'POST', body: JSON.stringify({
      channel_id: data.channelId,
      user_id: data.userId,
    }) }),
  removeChannelMember: (data) =>
    request('/teamchat/channel/member', { method: 'DELETE', body: JSON.stringify({
      channel_id: data.channelId,
      user_id: data.userId,
    }) }),
  createDm: (data) =>
    request('/teamchat/dm', { method: 'POST', body: JSON.stringify({
      participant_id: data.participantId,
    }) }),
  joinChannel: (channelId) =>
    request(`/teamchat/channel/${channelId}/join`, { method: 'POST' }),
  leaveChannel: (channelId) =>
    request(`/teamchat/channel/${channelId}/leave`, { method: 'POST' }),
  toggleThreadFollow: (threadId) =>
    request(`/teamchat/thread/${threadId}/follow`, { method: 'POST' }),
  startCall: (data) =>
    request('/teamchat/call/start', { method: 'POST', body: JSON.stringify({
      dm_id: data.dmId,
      type: data.type,
    }) }),
  endCall: (data) =>
    request('/teamchat/call/end', { method: 'POST', body: JSON.stringify({
      call_id: data.callId,
      duration: data.duration,
    }) }),
  updateProfile: (updates) =>
    request('/teamchat/profile', { method: 'POST', body: JSON.stringify({ updates }) }),
  updateSettings: (settings) =>
    request('/teamchat/settings', { method: 'POST', body: JSON.stringify({ settings }) }),
  sendInvitation: (email) =>
    request('/teamchat/invite', { method: 'POST', body: JSON.stringify({ email }) }),
  markDmRead: (dmId) =>
    request('/teamchat/dm/read', { method: 'POST', body: JSON.stringify({ dm_id: dmId }) }),
  markNotification: (notificationId) =>
    request('/teamchat/notification', { method: 'POST', body: JSON.stringify({ notification_id: notificationId }) }),
  clearNotifications: () =>
    request('/teamchat/notification', { method: 'DELETE' }),
  uploadFiles: (files) => {
    const formData = new FormData();
    files.forEach((file) => formData.append('files', file));
    return request('/files', { method: 'POST', body: formData });
  },
  listFiles: () => request('/files'),
};
