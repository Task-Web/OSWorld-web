import { NextRequest } from 'next/server';
import { describe, expect, it } from 'vitest';
import fixture from '../../../../fixtures/group-stays.json';
import { stateStore } from '@/lib/state-store';
import { GET, POST } from './route';
import { PATCH as patchState } from '../state/route';

const selection = { hotelId: 'northbridge-royal', couponCode: '', rooms: [{ roomId: 'single', guests: [{ name: 'Test Guest', birthDate: '1980-01-01', arrival: '2027-05-14', departure: '2027-05-17', breakfastDates: [] }] }] };
const req = (id: string, body?: unknown) => new NextRequest(`http://localhost/api/group-stays?cookie=${id}`, body ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : undefined);
async function seed() {
  const id = crypto.randomUUID();
  await patchState(new NextRequest(`http://localhost/api/state?cookie=${id}`, { method: 'PATCH', body: JSON.stringify(fixture) }));
  return id;
}
describe('group booking API contracts', () => {
  it('uses real PATCH injection and isolates identities', async () => {
    const id = await seed();
    const response = await GET(req(id));
    expect(response.status).toBe(200);
    expect(response.headers.get('set-cookie')).toContain(id);
    expect((await response.json()).group.catalog.city).toBe('Edinburgh');
    expect((await GET(req(crypto.randomUUID()))).status).toBe(404);
    const before = await stateStore.getState(id);
    expect((await POST(req(id, { action: 'quote', selection }))).status).toBe(200);
    expect((await stateStore.getState(id)).data.hotels).toEqual(before.data.hotels);
  });
  it('serializes simultaneous retries into one order', async () => {
    const id = await seed();
    const input = { action: 'book', selection, requestId: 'repeat-0001', expectedTotal: 51000 };
    const responses = await Promise.all([POST(req(id, input)), POST(req(id, input))]);
    expect(responses.map(r => r.status)).toEqual([200, 200]);
    const state = await GET(req(id));
    expect((await state.json()).group.orders).toHaveLength(1);
  });
  it('does not oversell the last room under concurrent booking', async () => {
    const id = await seed();
    const one = structuredClone(selection); one.rooms[0].roomId = 'double';
    const two = structuredClone(one); two.rooms[0].guests[0].name = 'Another Guest';
    const replies = await Promise.all([one, two].map((s, i) => POST(req(id, { action: 'book', selection: s, requestId: `parallel-${i}`, expectedTotal: 93000 }))));
    expect(replies.map(r => r.status).sort()).toEqual([200, 422]);
  });
  it('returns errors without creating orders', async () => {
    const id = await seed();
    expect((await POST(req(id, { action: 'unknown' }))).status).toBe(422);
    expect((await POST(req(id, { action: 'book', selection, expectedTotal: 1, requestId: 'tampered-01' }))).status).toBe(422);
    const broken = new NextRequest(`http://localhost/api/group-stays?cookie=${id}`, { method: 'POST', body: '{' });
    expect((await POST(broken)).status).toBe(400);
    expect((await (await GET(req(id))).json()).group.orders).toHaveLength(0);
  });
});
