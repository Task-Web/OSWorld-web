import React from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useApp } from '../context/AppContext';
import App from '../App';
import Message from './Message';

vi.mock('../context/AppContext', () => ({
  AppProvider: ({ children }) => <>{children}</>,
  useApp: vi.fn(),
}));
vi.mock('./Sidebar', () => ({ default: () => null }));
vi.mock('./TopNav', () => ({ default: () => null }));
vi.mock('./WorkspaceRail', () => ({ default: () => null }));

afterEach(() => {
  cleanup();
  window.history.pushState({}, '', '/');
  vi.clearAllMocks();
});

const alice = {
  userId: 'u1',
  displayName: 'Alice',
  fullName: 'Alice Rivera',
  email: 'alice@example.test',
  avatar: 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg"></svg>',
};

describe('WorkspaceHome dynamic first-channel navigation', () => {
  it('navigates from / to the first available non-general channel', async () => {
    window.history.pushState({}, '', '/');
    useApp.mockReturnValue({
      state: {
        currentUser: alice,
        users: [alice],
        channels: [
          {
            channelId: 'ops-hq',
            name: 'ops-hq',
            description: 'Operations HQ',
            members: ['u1'],
            pinnedMessages: [],
          },
        ],
        dms: [],
        messages: { 'ops-hq': [] },
        threads: {},
        settings: {},
      },
      activeThread: null,
      addMessage: vi.fn(),
      uploadAttachments: vi.fn(),
      showToast: vi.fn(),
    });

    render(<App />);
    await waitFor(() => {
      expect(window.location.pathname).toBe('/channel/ops-hq');
    });
    expect(screen.getByText('ops-hq')).toBeInTheDocument();
  });
});

describe('Message image attachment lightbox', () => {
  const imageDataUrl =
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7Z0sQAAAAASUVORK5CYII=';

  const message = {
    messageId: 'msg-img-1',
    senderId: 'u1',
    timestamp: '2028-11-30T16:05:00Z',
    content: 'Latest floor plan',
    reactions: [],
    mentions: [],
    attachments: [{ name: 'plan.png', type: 'image', url: imageDataUrl }],
  };

  const mockContext = () => ({
    state: {
      currentUser: alice,
      users: [alice],
      channels: [{ channelId: 'ops-hq', name: 'ops-hq', members: ['u1'], pinnedMessages: [] }],
      dms: [],
      messages: { 'ops-hq': [message] },
      threads: {},
      settings: {},
    },
    addReaction: vi.fn(),
    createThread: vi.fn(),
    setActiveThread: vi.fn(),
    editMessage: vi.fn(),
    deleteMessage: vi.fn(),
    togglePinMessage: vi.fn(),
    showToast: vi.fn(),
  });

  it('opens an accessible lightbox on image click and closes via button or Escape', () => {
    useApp.mockReturnValue(mockContext());
    render(<Message message={message} channelId="ops-hq" />);

    expect(screen.queryByRole('dialog', { name: 'Image attachment' })).toBeNull();
    fireEvent.click(screen.getByAltText('plan.png'));

    const dialog = screen.getByRole('dialog', { name: 'Image attachment' });
    expect(dialog).toBeInTheDocument();
    expect(dialog.querySelector('img')).toHaveAttribute('src', imageDataUrl);

    fireEvent.keyDown(dialog, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'Image attachment' })).toBeNull();

    fireEvent.click(screen.getByAltText('plan.png'));
    expect(screen.getByRole('dialog', { name: 'Image attachment' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Close image' }));
    expect(screen.queryByRole('dialog', { name: 'Image attachment' })).toBeNull();
  });
});
