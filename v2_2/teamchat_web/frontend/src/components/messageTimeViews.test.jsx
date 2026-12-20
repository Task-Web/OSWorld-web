import React from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { useApp } from '../context/AppContext';
import ChannelView from './ChannelView';
import AllDMsPage from './AllDMsPage';
import MentionsPage from './MentionsPage';
import SearchPage from './SearchPage';

vi.mock('../context/AppContext', () => ({ useApp: vi.fn() }));
afterEach(cleanup);

const timestamp = '2028-11-30T16:05:00Z';
const expected = /01 Dec 2028,? 00:05 GMT\+8/;
const alice = { userId: 'u1', displayName: 'Sam', fullName: 'Sam Lee', email: 'sam@example.test', timeZone: 'Asia/Hong_Kong' };
const bob = { userId: 'u2', displayName: 'Jo', fullName: 'Jo Wong', email: 'jo@example.test' };
const message = { messageId: 'm1', senderId: 'u2', timestamp, content: '@Sam New quote', reactions: [], mentions: ['u1'], attachments: [] };
const state = {
  currentUser: alice, users: [alice, bob],
  channels: [{channelId: 'general', name: 'General', description: '', members: ['u1','u2'], pinnedMessages: ['m1']}],
  dms: [{dmId: 'd1', participants: ['u1','u2'], lastMessage: message.content, lastTime: timestamp}],
  messages: { general: [message] }, settings: {timestampFormat: 'absolute', use24Hour: true},
};

it.each([
  ['/channel/general', '/channel/:channelId', ChannelView],
  ['/all-dms', '/all-dms', AllDMsPage],
  ['/mentions', '/mentions', MentionsPage],
  ['/search', '/search', SearchPage],
])('renders the business date in %s', (url, path, Page) => {
  useApp.mockReturnValue({ state });
  render(<MemoryRouter initialEntries={[url]}><Routes><Route path={path} element={<Page />} /></Routes></MemoryRouter>);
  if (Page === SearchPage) fireEvent.change(screen.getByRole('textbox'), {target: {value: 'New quote'}});
  expect(screen.getByText(expected)).toBeInTheDocument();
  if (Page === ChannelView) {
    fireEvent.click(screen.getByTitle('View pinned messages'));
    expect(screen.getAllByText(expected)).toHaveLength(2);
  }
});
