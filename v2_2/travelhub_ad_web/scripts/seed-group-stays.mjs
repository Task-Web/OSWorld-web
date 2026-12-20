import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';

// Local-only seed. New identity and evidence directory on every invocation.
const origin = new URL(process.argv[2] || 'http://127.0.0.1:3100');
if (!['127.0.0.1', 'localhost', '[::1]'].includes(origin.hostname) || origin.protocol !== 'http:') {
  throw new Error('This preview seeder only accepts HTTP loopback origins.');
}
const payload = JSON.parse(await readFile(new URL('../fixtures/group-stays.json', import.meta.url), 'utf8'));
const directory = new URL(`../.local/group-preview-${randomUUID()}/`, import.meta.url);
await mkdir(directory, { recursive: true, mode: 0o700 });
async function request(options) {
  const response = await fetch(new URL('/api/state', origin), { ...options, signal: AbortSignal.timeout(30000) });
  if (!response.ok) throw new Error(`State API returned ${response.status}`);
  return response.json();
}
const initial = await request();
await writeFile(new URL('identity.json', directory), JSON.stringify({ userId: initial.user_id, origin: origin.origin }), { mode: 0o600 });
const headers = { 'Content-Type': 'application/json', Cookie: `user_id=${initial.user_id}` };
await writeFile(new URL('intent.json', directory), JSON.stringify(payload), { mode: 0o600 });
try { await request({ method: 'PATCH', headers, body: JSON.stringify(payload) }); }
catch (error) { console.warn('Write outcome uncertain; checking state once without repeating the write:', error.message); }
const readback = await request({ headers });
await writeFile(new URL('readback.json', directory), JSON.stringify(readback), { mode: 0o600 });
if (JSON.stringify(readback.state.data.groupBooking) !== JSON.stringify(payload.data.groupBooking)) throw new Error('Seed readback mismatch. Preserve evidence; do not reuse this identity.');
console.log(`${origin.origin}/group-stays?cookie=${initial.user_id}`);
console.log(`Evidence: ${directory.pathname}`);
