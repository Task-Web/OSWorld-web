import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { api } from '../apiClient';
import { checkAndSetCookieFromUrl } from '../utils/cookies';

const buildResponse = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

const createDashboardPayload = (userProfile) => ({
  user_id: 'test-user',
  data: {
    accounts: [],
    credit_cards: [],
    loans: [],
    bill_pay: {
      payees: [],
      scheduled_payments: [],
      payment_history: [],
    },
    transfers: { history: [], scheduled: [] },
    user_profile: userProfile,
  },
});

describe('App', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn(async () =>
      buildResponse(
        createDashboardPayload({ first_name: 'Jane', last_name: 'Smith' })
      )
    );
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it('renders the profile name from state in the top navigation', async () => {
    render(<App />);

    expect(
      await screen.findByRole('button', { name: /Jane Smith/ })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Welcome back, Jane!' })
    ).toBeInTheDocument();
    expect(screen.queryByText('John Doe')).not.toBeInTheDocument();
  });

  it('uses a neutral fallback for a legacy state without a profile', async () => {
    globalThis.fetch.mockImplementationOnce(async () =>
      buildResponse(createDashboardPayload(undefined))
    );

    render(<App />);

    expect(
      await screen.findByRole('button', { name: /Valued Customer/ })
    ).toBeInTheDocument();
  });
});

const KEY = 'vaultbank:workspace';
const QA = 'workspace-b';
const FORMAL = 'acme.eu';
describe('workspace selection on app startup', () => {
  beforeEach(() => {
    sessionStorage.clear(); localStorage.clear();
    document.cookie = `user_id=${QA}; path=/`;
    window.history.replaceState({}, '', '/');
    globalThis.fetch = vi.fn(async () => buildResponse(createDashboardPayload()));
  });
  afterEach(() => { cleanup(); vi.clearAllMocks(); });
  it('cleans an explicit new formal URL only after replacing an old QA pin', async () => {
    sessionStorage.setItem(KEY, QA); localStorage.setItem(KEY, QA);
    window.history.replaceState({}, '', `/?cookie=${FORMAL}`);
    render(<App />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(window.location.search).toBe('');
    expect(fetch.mock.calls[0][0]).toBe(`/api/vaultbank/dashboard?cookie=${FORMAL}`);
    expect(sessionStorage.getItem(KEY)).toBe(FORMAL);
    expect(localStorage.getItem(KEY)).toBe(FORMAL);
    // A cookie changed by another website and storage changed by another tab
    // must not override this tab's already selected formal workspace.
    document.cookie = `user_id=${QA}; path=/`;
    localStorage.setItem(KEY, QA);
    window.history.replaceState({}, '', '/accounts/acct_example');
    await api.getDashboard();
    expect(fetch.mock.calls.at(-1)[0]).toContain(`cookie=${FORMAL}`);
  });
  it('a new tab with inherited QA session/origin storage can explicitly select formal', async () => {
    sessionStorage.setItem(KEY, QA); localStorage.setItem(KEY, QA);
    window.history.replaceState({}, '', `/accounts/acct_example?cookie=${FORMAL}`);
    render(<App />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(fetch.mock.calls.every(call => call[0].endsWith(`cookie=${FORMAL}`))).toBe(true);
  });
  it('explicitly returns from formal to QA before the new dashboard request', async () => {
    sessionStorage.setItem(KEY, FORMAL); localStorage.setItem(KEY, FORMAL);
    window.history.replaceState({}, '', `/?cookie=${QA}`);
    render(<App />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(fetch.mock.calls[0][0]).toContain(`cookie=${QA}`);
    expect(sessionStorage.getItem(KEY)).toBe(QA);
  });
  it('rejects an invalid explicit target before issuing a request', () => {
    sessionStorage.setItem(KEY, QA); localStorage.setItem(KEY, QA);
    window.history.replaceState({}, '', '/?cookie=bad%20workspace');
    expect(() => checkAndSetCookieFromUrl(window.location.search)).toThrow('Invalid workspace identity');
    expect(window.location.search).toContain('bad%20workspace');
    expect(fetch).not.toHaveBeenCalled();
  });
});
