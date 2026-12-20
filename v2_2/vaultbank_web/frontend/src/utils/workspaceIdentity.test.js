import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../apiClient';

const response = () => new Response(JSON.stringify({ user_id: 'workspace-b', data: { accounts: [] } }), { headers: { 'Content-Type': 'application/json' } });

describe('bank native request workspace survives navigation and reload', () => {
  beforeEach(() => {
    sessionStorage.clear(); localStorage.clear();
    document.cookie = 'user_id=; max-age=0; path=/';
    window.history.replaceState({}, '', '/');
    globalThis.fetch = vi.fn(async () => response());
  });
  afterEach(() => { vi.restoreAllMocks(); });
  it('pins the initial URL before the first fetch and keeps it after query removal and cookie collision', async () => {
    window.history.replaceState({}, '', '/accounts/acct_example?cookie=workspace-b');
    await api.getDashboard();
    expect(fetch.mock.calls[0][0]).toBe('/api/vaultbank/dashboard?cookie=workspace-b');
    window.history.replaceState({}, '', '/accounts/acct_example');
    // Another website on the same host changed the shared cookie.
    document.cookie = 'user_id=different-native-workspace; path=/';
    await api.getDashboard();
    expect(fetch.mock.calls[1][0]).toBe('/api/vaultbank/dashboard?cookie=workspace-b');
    // Reloading modules/pages does not lose origin-scoped storage.
    sessionStorage.clear();
    await api.getDashboard();
    expect(fetch.mock.calls[2][0]).toBe('/api/vaultbank/dashboard?cookie=workspace-b');
  });
  it('explicitly opening another workspace replaces the pin', async () => {
    window.history.replaceState({}, '', '/?cookie=workspace-a');
    await api.getDashboard();
    window.history.replaceState({}, '', '/?cookie=workspace-b');
    await api.getDashboard();
    expect(fetch.mock.calls[1][0]).toContain('cookie=workspace-b');
  });
  it('restores a URL-encoded workspace cookie without storage', async () => {
    document.cookie = 'user_id=finance%40acme.eu; path=/';
    await api.getDashboard();
    expect(fetch.mock.calls[0][0]).toBe('/api/vaultbank/dashboard?cookie=finance%40acme.eu');
  });
  it('rejects malformed URL workspace rather than issuing a default-user request', async () => {
    window.history.replaceState({}, '', '/?cookie=bad%20workspace');
    await expect(api.getDashboard()).rejects.toThrow('Invalid workspace identity');
    expect(fetch).not.toHaveBeenCalled();
  });
});
