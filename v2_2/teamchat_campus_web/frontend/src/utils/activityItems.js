// Derive Activity from committed messages and notifications for this user.
// Legacy NPC notifications used "mention" for ordinary thread replies; they
// may appear as replies without inventing an @mention in the message itself.
export function activityItems(state) {
  const current = state.currentUser;
  if (!current?.userId) return [];
  const escape = (value) => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const displayMention = current.displayName
    ? new RegExp(`(^|[\\s(])@${escape(current.displayName)}(?![\\w.-])`, 'i')
    : null;
  const notifications = (state.notifications || []).filter(n => n.userId === current.userId);
  return Object.entries(state.messages || {}).flatMap(([key, messages]) => {
    const channel = (state.channels || []).find(ch => ch.channelId === key);
    const dm = (state.dms || []).find(d => d.dmId === key);
    const members = channel?.members || dm?.participants || [];
    if (!members.includes(current.userId)) return [];
    return messages.flatMap(m => {
      const content = m.content || '';
      const hasMention = (m.mentions || []).includes(current.userId)
        || content.includes(`<@${current.userId}>`)
        || Boolean(displayMention?.test(content));
      const hasReaction = (m.reactions || []).some(r => (r.users || []).includes(current.userId));
      const ownNotifications = notifications.filter(n => n.messageId === m.messageId
        && (n.channelId === key || n.dmId === key));
      const hasReply = !hasMention && m.senderId !== current.userId
        && ownNotifications.some(n => ['thread_reply', 'message', 'mention'].includes(n.type));
      if (!hasMention && !hasReaction && !hasReply) return [];
      return [{ ...m, sender: (state.users || []).find(u => u.userId === m.senderId),
        channel, dm, locationKey: key, hasMention, hasReaction, hasReply,
        unreadNotificationIds: ownNotifications.filter(n => !n.read).map(n => n.notificationId) }];
    });
  }).sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));
}
