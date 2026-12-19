import { describe, expect, it } from 'vitest';
import fixture from '../../fixtures/group-stays.json';
import { ageOn, breakfastDays, cancelGroup, confirmGroup, normalizeSelection, quoteGroup, readGroupState, type BookingSelection, type Guest } from './group-stays';

const fresh = () => readGroupState(structuredClone(fixture.data.groupBooking));
const guest = (name: string, birthDate = '1980-01-01', arrival = '2027-05-14'): Guest => ({ name, birthDate, arrival, departure: '2027-05-17', breakfastDates: breakfastDays(arrival, '2027-05-17') });
export const groupSelection = (): BookingSelection => ({ hotelId: 'northbridge-royal', couponCode: 'GROUP180', rooms: [
  { roomId: 'accessible-twin', guests: [guest('Guohua Lin', '1945-02-18'), guest('Meilan Chen', '1950-11-08')] },
  { roomId: 'double', guests: [guest('Daniel Brooks', '1981-08-12'), guest('Mia Brooks', '1983-12-03', '2027-05-15')] },
  { roomId: 'twin', guests: [guest('Zoe Turner', '1998-09-20'), guest('Iris Reed', '1996-06-09')] },
  { roomId: 'family', guests: [guest('Hannah Parker', '1988-07-15'), guest('Leo Parker', '2017-10-21')] },
] });

describe('group-stay pricing and booking', () => {
  it('prices four mixed rooms and 20 adult / 3 child breakfasts in exact pence', () => {
    expect(quoteGroup(fresh(), groupSelection())).toMatchObject({ base: 411000, breakfast: 38700, discount: 18000, total: 431700 });
  });
  it('prices two singles as separate inventory units', () => {
    const s = groupSelection();
    const twins = s.rooms.splice(2, 1)[0];
    s.rooms.push(...twins.guests.map(g => ({ roomId: 'single', guests: [g] })));
    expect(quoteGroup(fresh(), s).total).toBe(437700);
    s.rooms.push({ roomId: 'single', guests: [guest('Extra Guest')] });
    expect(() => quoteGroup(fresh(), s)).toThrow('no longer available');
  });
  it('honors catalog changes, not hardcoded pricing', () => {
    const state = fresh(); state.catalog.breakfast.adult = 2000;
    expect(quoteGroup(state, groupSelection()).breakfast).toBe(42700);
  });
  it('normalizes the coupon and validates child age on arrival', () => {
    expect(normalizeSelection({ ...groupSelection(), couponCode: ' group180 ' }).couponCode).toBe('GROUP180');
    expect(ageOn('2015-05-15', '2027-05-14')).toBe(11);
    expect(ageOn('2015-05-14', '2027-05-14')).toBe(12);
  });
  it.each(['missing', 'duplicate', 'invalid-date', 'child-only', 'breakfast', 'coupon'])('rejects %s selections', kind => {
    const input = groupSelection();
    if (kind === 'missing') input.rooms[0].guests[0].name = '';
    if (kind === 'duplicate') input.rooms[1].guests[0].name = 'Guohua Lin';
    if (kind === 'invalid-date') input.rooms[0].guests[0].birthDate = '2027-02-30';
    if (kind === 'child-only') input.rooms[3].guests = [guest('Leo Parker', '2017-10-21')];
    if (kind === 'breakfast') input.rooms[1].guests[1].breakfastDates.push('2027-05-15');
    if (kind === 'coupon') input.couponCode = 'FAKE';
    expect(() => quoteGroup(fresh(), normalizeSelection(input))).toThrow();
  });
  it('requires a matching server total and deduplicates identical retries', () => {
    const state = fresh(), input = groupSelection();
    expect(() => confirmGroup(state, input, 'request-001', 1)).toThrow('Price changed');
    const first = confirmGroup(state, input, 'request-001', 431700);
    expect(confirmGroup(state, input, 'request-001', 431700)).toEqual(first);
    expect(state.orders).toHaveLength(1);
    input.rooms.pop();
    expect(() => confirmGroup(state, input, 'request-001', 431700)).toThrow('different order');
  });
  it('blocks sold inventory and overlapping reservations', () => {
    const state = fresh(); confirmGroup(state, groupSelection(), 'request-002', 431700);
    expect(() => quoteGroup(state, groupSelection())).toThrow('no longer available');
    const other = groupSelection(); other.hotelId = 'northbridge-gardens';
    expect(() => quoteGroup(state, other)).toThrow('already has an active booking');
  });
  it('cancels only refundable lines including breakfast and preserves history', () => {
    const state = fresh(); const order = confirmGroup(state, groupSelection(), 'request-003', 431700);
    const result = cancelGroup(state, order.id);
    expect(result.status).toBe('cancelled');
    // Discount pence: 5255, 4072, 4204, then remainder 4469 on family.
    expect(result.cancellation?.refunded).toBe(231176);
    expect(result.cancellation!.refunded + result.cancellation!.retained).toBe(431700);
    expect(cancelGroup(state, order.id)).toEqual(result);
    expect(quoteGroup(state, groupSelection()).total).toBe(431700);
  });
  it('retains all costs after cancellation deadlines', () => {
    const state = fresh(); const order = confirmGroup(state, groupSelection(), 'request-004', 431700);
    state.catalog.bookingDate = '2027-05-12';
    expect(cancelGroup(state, order.id).cancellation?.refunded).toBe(0);
  });
  it('rejects absent and malformed injected catalogs', () => {
    expect(() => readGroupState(undefined)).toThrow('No group-stay');
    const state = fresh(); state.catalog.hotels[0].rooms[0].stayPrice = -1;
    expect(() => readGroupState(state)).toThrow('Invalid room');
  });
});
