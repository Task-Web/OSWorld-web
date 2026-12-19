import { afterEach, expect, it, vi } from 'vitest';
import { teamchatApi } from './teamchatApi';

afterEach(() => vi.unstubAllGlobals());

it.each([
  [[{ msg: 'File too large' }, { msg: 'Unsupported type' }], 'File too large; Unsupported type'],
  ['Permission denied', 'Permission denied'],
  [undefined, 'Bad Request'],
])('turns backend validation detail into a useful error: %j', async (detail, expected) => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: false, statusText: 'Bad Request', json: async () => ({ detail }),
  }));
  await expect(teamchatApi.getWorkspace()).rejects.toThrow(expected);
});
