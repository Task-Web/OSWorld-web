import { NextRequest } from 'next/server';
import { createResponseWithCookie, getUserId } from '@/lib/cookies';
import { stateStore } from '@/lib/state-store';
import { BookingError, cancelGroup, confirmGroup, normalizeDraft, normalizeSelection, quoteGroup, readGroupState } from '@/lib/group-stays';
import { marketRequest } from '../../../lib/vendor/group_market/engine.mjs';
const marketHandlers={quote:(g:Parameters<typeof quoteGroup>[0],s:unknown)=>quoteGroup(g,normalizeSelection(s)),confirm:confirmGroup,cancel:cancelGroup,normalize:normalizeDraft};

// This matches the existing single-process, memory-backed state store. All group
// mutations for one identity serialize; other identities remain independent.
const shared = globalThis as typeof globalThis & { groupStayLocks?: Map<string, Promise<void>> };
const locks = shared.groupStayLocks ??= new Map();
async function serial<T>(id: string, action: () => Promise<T>): Promise<T> {
  const previous = locks.get(id) || Promise.resolve();
  let release!: () => void;
  const current = new Promise<void>(resolve => { release = resolve; });
  locks.set(id, current);
  await previous;
  try { return await action(); }
  finally { release(); if (locks.get(id) === current) locks.delete(id); }
}
function failure(error: unknown, id: string) {
  if (error instanceof BookingError) return createResponseWithCookie({ detail: error.message }, id, error.status);
  console.error('Group-stay request failed', error instanceof Error ? error.message : 'Unknown failure');
  return createResponseWithCookie({ detail: 'Unable to process this request. Reload to check existing orders before retrying.' }, id, 500);
}
export async function GET(request: NextRequest) {
  const id = await getUserId(request);
  try {
    const dynamic=marketRequest('travelhub',id);
    if(dynamic)return createResponseWithCookie(dynamic,id,dynamic.marketError?422:200);
    const state = await stateStore.getState(id);
    const group = readGroupState(state.data.groupBooking);
    return createResponseWithCookie({ group }, id);
  } catch (error) { return failure(error, id); }
}
export async function POST(request: NextRequest) {
  const id = await getUserId(request);
  let body;
  try { body = await request.json(); }
  catch { return createResponseWithCookie({ detail: 'Invalid JSON body' }, id, 400); }
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    return createResponseWithCookie({ detail: 'Invalid request' }, id, 422);
  }
  return serial(id, async () => {
    try {
      const dynamic=marketRequest('travelhub',id,body,marketHandlers);
      if(dynamic)return createResponseWithCookie(dynamic,id,dynamic.marketError?422:200);
      const state = await stateStore.getState(id);
      const group = readGroupState(state.data.groupBooking);
      if (body.action === 'draft') {
        const draft = normalizeDraft(body.selection);
        const hotel = group.catalog.hotels.find(h => h.id === draft.hotelId);
        if (!hotel || draft.rooms.some(r => !hotel.rooms.some(o => o.id === r.roomId))) throw new BookingError('Unknown draft hotel or room.');
        group.draft = draft;
        await stateStore.patchState(id, { groupBooking: group }, 'Updated group-stay draft');
        return createResponseWithCookie({ saved: true }, id);
      }
      if (body.action === 'quote') {
        const selection = normalizeSelection(body.selection);
        const quote = quoteGroup(group, selection);
        group.draft = selection;
        await stateStore.patchState(id, { groupBooking: group }, 'Reviewed group-stay quote');
        return createResponseWithCookie({ quote }, id);
      }
      if (body.action === 'book') {
        const order = confirmGroup(group, body.selection, body.requestId, body.expectedTotal);
        delete group.draft;
        // Replace this category without discarding any legacy state categories.
        await stateStore.replaceState(id, { data: { ...state.data, groupBooking: group }, meta: { ...state.meta, version: state.meta.version + 1 }, note: 'Confirmed group-stay order' });
        return createResponseWithCookie({ order, group }, id);
      }
      if (body.action === 'cancel') {
        const order = cancelGroup(group, body.orderId);
        await stateStore.patchState(id, { groupBooking: group }, 'Cancelled group-stay order');
        return createResponseWithCookie({ order, group }, id);
      }
      throw new BookingError('Unknown action.');
    } catch (error) { return failure(error, id); }
  });
}
