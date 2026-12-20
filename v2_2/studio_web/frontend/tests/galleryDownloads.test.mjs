import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../src/GalleryPages.jsx', import.meta.url), 'utf8');
const start = source.indexOf('function downloadSummary(');
const end = source.indexOf('\nfunction Toggle(', start);
assert.ok(start >= 0 && end > start);
const summary = vm.runInNewContext('(' + source.slice(start, end).trim() + ')');

for (const [gallery, expected] of [
  [{ download_enabled: false }, 'OFF'],
  [{ download_enabled: true }, 'ON · Collection + single photos'],
  [{ download_enabled: true, download_settings: { gallery_enabled: false, single_enabled: false } }, 'OFF'],
  [{ download_enabled: true, download_settings: { gallery_enabled: true, single_enabled: false } }, 'ON · Collection only'],
  [{ download_enabled: true, download_settings: { gallery_enabled: false, single_enabled: true } }, 'ON · Single photos only'],
  [{ download_enabled: false, download_settings: { gallery_enabled: true, single_enabled: true } }, 'OFF'],
  [{ download_enabled: true, download_limit: 3 }, 'ON · Single photos only'],
  [{ download_enabled: true, download_settings: { limit: 3, single_enabled: false } }, 'OFF'],
  [{ download_enabled: true, download_limit: 3, download_settings: { limit: 0 } }, 'ON · Collection + single photos'],
]) {
  test('download summary follows effective permissions: ' + JSON.stringify(gallery), () => {
    assert.equal(summary(gallery), expected);
  });
}

test('settings and share summaries both use the effective download helper', () => {
  assert.equal(source.split('downloadSummary(gallery)').length - 1, 3);
});
