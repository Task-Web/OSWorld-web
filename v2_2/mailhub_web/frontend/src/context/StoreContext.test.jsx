import React from 'react';
import { act, cleanup, render, screen } from '@testing-library/react';
import { vi } from 'vitest';
import { api } from '../apiClient';
import { StoreProvider, useStore } from './StoreContext';

vi.mock('../apiClient', () => ({ api: { getMailbox: vi.fn() } }));

function Probe() {
  const store = useStore();
  return <><output data-testid="subjects">{store.state.emails.map(e => e.subject).join(',')}</output>
    <output data-testid="notices">{store.notifications.length}</output></>;
}

const response = (enabled, emails = []) => ({
  user_id: 'workspace-a', enable_notifications: enabled,
  mail: { user: { email: 'owner@example.test' }, emails, labels: [], drafts: [] },
});
const incoming = { id: 'new-mail', folder: 'inbox', subject: 'New reply', from: { email: 'client@example.test' } };

beforeEach(() => { vi.useFakeTimers(); api.getMailbox.mockReset(); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

it.each([false, true])('refreshes an open inbox when notifications are %s', async enabled => {
  api.getMailbox.mockResolvedValue(response(enabled));
  await act(async () => { render(<StoreProvider><Probe /></StoreProvider>); });
  api.getMailbox.mockResolvedValue(response(enabled, [incoming]));
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(screen.getByTestId('subjects').textContent).toBe('New reply');
  expect(screen.getByTestId('notices').textContent).toBe(enabled ? '1' : '0');
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(screen.getByTestId('notices').textContent).toBe(enabled ? '1' : '0');
});

it('cleans up the poll interval when the provider unmounts', async () => {
  api.getMailbox.mockResolvedValue(response(false));
  let view;
  await act(async () => { view = render(<StoreProvider><Probe /></StoreProvider>); });
  view.unmount();
  const calls = api.getMailbox.mock.calls.length;
  await act(async () => { await vi.advanceTimersByTimeAsync(15000); });
  expect(api.getMailbox).toHaveBeenCalledTimes(calls);
});

it('recovers mailbox refresh after one failed poll', async () => {
  api.getMailbox.mockResolvedValue(response(false));
  await act(async () => { render(<StoreProvider><Probe /></StoreProvider>); });
  api.getMailbox.mockRejectedValueOnce(new Error('temporary transport failure'));
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  api.getMailbox.mockResolvedValue(response(false, [incoming]));
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(screen.getByTestId('subjects').textContent).toBe('New reply');
});
