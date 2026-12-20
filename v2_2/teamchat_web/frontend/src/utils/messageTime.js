import { formatDistanceToNow } from 'date-fns';

export function formatMessageTime(value, { settings, currentUser }) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return '—';
  if (settings?.timestampFormat !== 'absolute') {
    return formatDistanceToNow(date, { addSuffix: true });
  }

  const options = {
    year: 'numeric', month: 'short', day: '2-digit',
    hour: '2-digit', minute: '2-digit', timeZoneName: 'shortOffset',
    hourCycle: settings.use24Hour === false ? 'h12' : 'h23',
    timeZone: currentUser?.timeZone || 'UTC',
  };
  try {
    return date.toLocaleString('en-GB', options);
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    return date.toLocaleString('en-GB', { ...options, timeZone: 'UTC' });
  }
}
