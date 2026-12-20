import React from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const fixture = vi.hoisted(() => ({ app: null, navigate: vi.fn() }));
vi.mock('../context/AppContext', () => ({ useApp: () => fixture.app }));
vi.mock('react-router-dom', () => ({ useNavigate: () => fixture.navigate }));

describe.each([false, true])('teacher components = %s', (teacher) => {
  beforeEach(() => {
    vi.resetModules();
    vi.stubEnv('VITE_TEACHER_MODE', teacher ? '1' : '');
    vi.stubEnv('VITE_COMPANION_MODE', '1');
    fixture.navigate.mockReset();
    const user = { userId: 'teacher', displayName: 'Eleanor', fullName: 'Eleanor Hart', email: 'teacher@example.test', avatar: '/teacher.png' };
    const colleague = { userId: 'owen', displayName: 'Owen', fullName: 'Owen', email: 'owen@example.test', avatar: '/owen.png' };
    fixture.app = {
      state: {
        currentUser: user, users: [user, colleague], dms: [], threads: {},
        scenarioNow: '2026-10-26T08:00:00Z',
        channels: [{ channelId: 'course', name: 'course', members: ['teacher', 'owen'], pinnedMessages: [] }],
        messages: { course: [
          { messageId: 'mention', senderId: 'owen', content: '@Eleanor, hello', reactions: [], timestamp: '2026-10-26T06:00:00Z' },
          { messageId: 'reply', senderId: 'owen', content: 'Ordinary thread reply', reactions: [], threadId: 'thread1', timestamp: '2026-10-26T07:00:00Z' },
        ] },
        notifications: [{ notificationId: 'n1', userId: 'teacher', channelId: 'course', messageId: 'reply', type: 'mention', read: false }],
      },
      markNotificationAsRead: vi.fn().mockResolvedValue(undefined),
      setActiveThread: vi.fn(), showToast: vi.fn(), uploadAttachments: vi.fn().mockResolvedValue([]),
    };
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllEnvs();
  });

  it('preserves default mentions and enables notification replies only in teacher Activity', async () => {
    const { default: MentionsPage } = await import('./MentionsPage');
    render(<MentionsPage />);
    expect(screen.getByRole('heading', { name: teacher ? 'Activity' : 'Mentions & Reactions' })).toBeInTheDocument();
    expect(screen.getByText('@Eleanor, hello')).toBeInTheDocument();
    if (teacher) {
      fireEvent.click(screen.getByRole('button', { name: 'Replies' }));
      expect(screen.queryByText('@Eleanor, hello')).not.toBeInTheDocument();
      fireEvent.click(screen.getByText('Ordinary thread reply'));
      expect(fixture.app.markNotificationAsRead).toHaveBeenCalledWith('n1');
      expect(fixture.app.setActiveThread).toHaveBeenCalledWith('thread1');
      expect(fixture.navigate).toHaveBeenCalledWith('/channel/course');
      fireEvent.click(screen.getByRole('button', { name: 'Reactions' }));
      expect(screen.getByText('No reactions yet')).toBeInTheDocument();
    } else {
      expect(screen.queryByRole('button', { name: 'Replies' })).not.toBeInTheDocument();
      expect(screen.queryByText('Ordinary thread reply')).not.toBeInTheDocument();
      fireEvent.click(screen.getByText('@Eleanor, hello'));
      expect(fixture.navigate).toHaveBeenCalledWith('/channel/course');
      expect(fixture.app.markNotificationAsRead).not.toHaveBeenCalled();
      expect(fixture.app.setActiveThread).not.toHaveBeenCalled();
    }
  });

  it('keeps normal pending/failed badges and hides them for teacher correspondence', async () => {
    const { default: Message } = await import('./Message');
    const original = fixture.app.state.messages.course[0];
    render(<>
      <Message message={{ ...original, messageId: 'pending', replyStatus: 'pending' }} channelId="course" />
      <Message message={{ ...original, messageId: 'failed', replyStatus: 'failed' }} channelId="course" />
    </>);
    expect(Boolean(screen.queryByText('Waiting for a reply…'))).toBe(!teacher);
    expect(Boolean(screen.queryByText('Reply unavailable. Please try again.'))).toBe(!teacher);
  });

  it('keeps the shared multiline serializer and uses the proper attachment selector', async () => {
    const { default: MessageComposer } = await import('./MessageComposer');
    const onSend = vi.fn().mockResolvedValue(undefined);
    const { container } = render(<MessageComposer onSend={onSend} channelId="course" />);
    const input = container.querySelector('input[type="file"]');
    expect(input.accept.includes('.circ')).toBe(teacher);
    expect(input.accept.includes('.svg')).toBe(true);
    expect(input.accept.includes('.zip')).toBe(true);
    expect(screen.getByTitle('Attach file (Max 50MiB)')).toBeInTheDocument();
    const editor = container.querySelector('[contenteditable="true"]');
    editor.innerHTML = 'first<div>second</div><div>third</div>';
    await act(async () => fireEvent.keyDown(editor, { key: 'Enter' }));
    expect(onSend).toHaveBeenCalledWith('first\nsecond\nthird', [], [], undefined);
  });
});
