import { describe, expect, it, vi } from 'vitest';
import { formatMessageTime } from './messageTime';

const sentAt = '2028-11-30T16:05:00Z';
const absolute = { timestampFormat: 'absolute', use24Hour: true };

describe('message timestamps', () => {
  it('uses the current user’s business date and UTC offset at midnight', () => {
    expect(formatMessageTime(sentAt, {
      settings: absolute, currentUser: { timeZone: 'Asia/Hong_Kong' },
    })).toMatch(/01 Dec 2028,? 00:05 GMT\+8/);
  });

  it.each([undefined, 'invalid-zone'])('uses UTC when the profile zone is %s', timeZone => {
    expect(formatMessageTime(sentAt, {
      settings: absolute, currentUser: { timeZone },
    })).toMatch(/30 Nov 2028,? 16:05 GMT/);
  });

  it('keeps relative timestamps for existing workspaces', () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date('2028-11-30T16:10:00Z'));
      expect(formatMessageTime(sentAt, {})).toBe('5 minutes ago');
    } finally {
      vi.useRealTimers();
    }
  });

  it('displays a placeholder for an invalid timestamp', () => {
    expect(formatMessageTime('bad', { settings: absolute })).toBe('—');
  });
});
