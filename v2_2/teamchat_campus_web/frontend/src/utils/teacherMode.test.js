import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { activityItems } from './activityItems';

describe.each([false, true])('teacher mode = %s', (teacher) => {
  beforeEach(() => {
    vi.resetModules();
    vi.stubEnv('VITE_TEACHER_MODE', teacher ? '1' : '');
    // Other tasks already use companion mode; it must not enable teacher UI.
    vi.stubEnv('VITE_COMPANION_MODE', '1');
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.useRealTimers();
  });

  it('keeps presentation and native circuit MIME exceptions teacher-only', async () => {
    const { FILE_INPUT_ACCEPT, validateFile } = await import('./fileHandler');
    for (const [name, type] of [
      ['lecture.ppt', 'application/vnd.ms-powerpoint'],
      ['lecture.PPTX', 'application/octet-stream'],
      ['lab.circ', 'application/xml'],
      ['lab.circ', ''],
    ]) {
      expect(validateFile({ name, type, size: 12 }).valid, name).toBe(teacher);
    }
    for (const [name, type] of [
      ['archive.zip', 'application/zip'],
      ['lecture.pptx', 'application/zip'],
      ['art.svg', 'image/svg+xml'],
      ['archive.ZIP', 'application/octet-stream'],
    ]) {
      expect(validateFile({ name, type, size: 12 }).valid, name).toBe(true);
    }
    expect(FILE_INPUT_ACCEPT.includes('.svg')).toBe(true);
    expect(FILE_INPUT_ACCEPT.includes('.zip')).toBe(true);
    expect(validateFile({ name: 'unknown.bin', type: '', size: 12 }).valid).toBe(false);
    expect(FILE_INPUT_ACCEPT.includes('.circ')).toBe(teacher);
    expect(FILE_INPUT_ACCEPT.includes('.pptx')).toBe(teacher);
    expect(validateFile({ name: 'notes.pdf', type: 'application/pdf', size: 12 }).valid).toBe(true);
  });

  it('preserves the shared 50 MiB boundary and upload message', async () => {
    const { validateFile } = await import('./fileHandler');
    const file = { name: 'notes.pdf', type: 'application/pdf', size: 50 * 1024 * 1024 };
    expect(validateFile(file).valid).toBe(true);
    const result = validateFile({ ...file, size: file.size + 1 });
    expect(result.valid).toBe(false);
    expect(result.errors[0]).toContain('50MiB limit');
  });

  it('uses scenario time only for the teacher release', async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-07T08:00:00Z'));
    const { formatRelativeTime } = await import('./scenarioTime');
    const timestamp = '2026-10-26T06:00:00Z';
    expect(formatRelativeTime(timestamp, { scenarioNow: '2026-10-26T08:00:00Z' }))
      .toBe(teacher ? 'about 2 hours ago' : '12 days ago');
    if (teacher) expect(formatRelativeTime(timestamp, {})).toBe('about 2 hours ago');
  });
});

it('derives replies from own notifications without revealing other conversations or inventing mentions', () => {
  const currentUser = { userId: 'teacher', displayName: 'Eleanor' };
  const message = (messageId, content) => ({ messageId, content, senderId: 'owen', timestamp: '2026-10-26T07:00:00Z' });
  const state = {
    currentUser, users: [], dms: [],
    channels: [{ channelId: 'course', members: ['teacher', 'owen'] }, { channelId: 'private', members: ['owen'] }],
    messages: {
      course: [message('reply', 'Here is the document'), message('mention', '@Eleanor, hello'), message('other', 'Other user reply')],
      private: [message('private', '@Eleanor, a private message')],
    },
    notifications: [
      { notificationId: 'n1', userId: 'teacher', channelId: 'course', messageId: 'reply', type: 'mention', read: false },
      { notificationId: 'n2', userId: 'another', channelId: 'course', messageId: 'other', type: 'thread_reply', read: false },
    ],
  };
  const items = activityItems(state);
  expect(items.map(item => item.messageId)).toEqual(['reply', 'mention']);
  expect(items[0]).toMatchObject({ hasReply: true, hasMention: false, unreadNotificationIds: ['n1'] });
  expect(items[1]).toMatchObject({ hasReply: false, hasMention: true });
});
