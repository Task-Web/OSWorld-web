/** Opt-in group booking domain. Monetary amounts are integer GBP pence. */
export interface RoomOffer {
  id: string;
  name: string;
  beds: string;
  features: string[];
  maxGuests: number;
  inventory: number;
  stayPrice: number;
  refundableUntil: string | null;
}
export interface GroupCatalog {
  version: 1;
  currency: 'GBP';
  city: string;
  checkIn: string;
  checkOut: string;
  bookingDate: string;
  breakfast: { adult: number; child: number; childUnder: number };
  coupon: { code: string; minimumRooms: number; minimumBase: number; discount: number };
  hotels: { id: string; name: string; description: string; address: string; rooms: RoomOffer[] }[];
}
export interface Guest {
  name: string;
  birthDate: string;
  arrival: string;
  departure: string;
  breakfastDates: string[];
}
export interface RoomSelection { roomId: string; guests: Guest[] }
export interface BookingSelection { hotelId: string; rooms: RoomSelection[]; couponCode: string }
export interface GroupQuote {
  currency: 'GBP';
  hotelId: string;
  hotelName: string;
  checkIn: string;
  checkOut: string;
  lines: { roomId: string; name: string; beds: string; features: string[]; base: number; breakfast: number; refundableUntil: string | null; guests: Guest[] }[];
  base: number;
  breakfast: number;
  discount: number;
  total: number;
  couponCode: string;
}
export interface GroupOrder {
  id: string;
  requestId: string;
  selectionKey: string;
  status: 'confirmed' | 'cancelled';
  createdAt: string;
  quote: GroupQuote;
  cancellation?: { refunded: number; retained: number; effectiveDate: string };
}
export interface GroupState { catalog: GroupCatalog; orders: GroupOrder[]; draft?: BookingSelection }

export class BookingError extends Error {
  constructor(message: string, public status = 422) { super(message); }
}
function requireValue(value: unknown, message: string): asserts value {
  if (!value) throw new BookingError(message);
}
function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}
export function validDate(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
    && !Number.isNaN(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value;
}
function amount(value: unknown) { return Number.isSafeInteger(value) && Number(value) >= 0 && Number(value) <= 100_000_000; }
export function breakfastDays(arrival: string, departure: string): string[] {
  if (!validDate(arrival) || !validDate(departure) || arrival >= departure) return [];
  const days: string[] = [];
  for (let time = Date.parse(arrival) + 86400000; time <= Date.parse(departure) && days.length < 32; time += 86400000) {
    days.push(new Date(time).toISOString().slice(0, 10));
  }
  return days;
}
export function ageOn(birthDate: string, date: string) {
  return Number(date.slice(0, 4)) - Number(birthDate.slice(0, 4)) - (date.slice(5) < birthDate.slice(5) ? 1 : 0);
}

/** Validate injected configuration rather than silently filling missing policies. */
export function readGroupState(raw: unknown): GroupState {
  if (!raw) throw new BookingError('No group-stay catalog has been configured for this session.', 404);
  requireValue(record(raw) && record(raw.catalog) && Array.isArray(raw.orders), 'Invalid groupBooking state.');
  const c = raw.catalog as unknown as GroupCatalog;
  requireValue(c.version === 1 && c.currency === 'GBP' && typeof c.city === 'string', 'Invalid catalog version or currency.');
  requireValue(validDate(c.checkIn) && validDate(c.checkOut) && c.checkIn < c.checkOut
    && Date.parse(c.checkOut) - Date.parse(c.checkIn) <= 31 * 86400000, 'Invalid catalog stay dates.');
  requireValue(validDate(c.bookingDate) && c.bookingDate < c.checkIn, 'Invalid booking date.');
  requireValue(c.breakfast && amount(c.breakfast.adult) && amount(c.breakfast.child)
    && Number.isInteger(c.breakfast.childUnder) && c.breakfast.childUnder > 0 && c.breakfast.childUnder <= 18, 'Invalid breakfast policy.');
  requireValue(c.coupon && typeof c.coupon.code === 'string' && c.coupon.code.length > 0
    && Number.isInteger(c.coupon.minimumRooms) && c.coupon.minimumRooms > 0
    && amount(c.coupon.minimumBase) && amount(c.coupon.discount), 'Invalid coupon policy.');
  requireValue(Array.isArray(c.hotels) && c.hotels.length > 0 && c.hotels.length <= 50, 'Catalog requires hotels.');
  const ids = new Set<string>();
  for (const h of c.hotels) {
    requireValue(h && typeof h.id === 'string' && h.id && !ids.has(h.id)
      && typeof h.name === 'string' && typeof h.description === 'string' && typeof h.address === 'string'
      && Array.isArray(h.rooms) && h.rooms.length > 0 && h.rooms.length <= 50, 'Invalid or duplicate hotel.');
    ids.add(h.id);
    const rooms = new Set<string>();
    for (const r of h.rooms) {
      requireValue(r && typeof r.id === 'string' && r.id && !rooms.has(r.id)
        && typeof r.name === 'string' && typeof r.beds === 'string'
        && Array.isArray(r.features) && r.features.every(f => typeof f === 'string')
        && Number.isInteger(r.maxGuests) && r.maxGuests > 0 && r.maxGuests <= 10
        && Number.isInteger(r.inventory) && r.inventory >= 0 && r.inventory <= 100
        && amount(r.stayPrice), 'Invalid room offer.');
      requireValue(r.refundableUntil === null || (typeof r.refundableUntil === 'string'
        && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$/.test(r.refundableUntil)
        && Number.isFinite(Date.parse(r.refundableUntil))), 'Invalid cancellation deadline.');
      rooms.add(r.id);
    }
  }
  for (const order of raw.orders) {
    requireValue(record(order) && typeof order.id === 'string' && typeof order.requestId === 'string'
      && typeof order.selectionKey === 'string' && ['confirmed', 'cancelled'].includes(String(order.status))
      && record(order.quote) && Array.isArray(order.quote.lines)
      && typeof order.quote.hotelId === 'string' && amount(order.quote.total)
      && amount(order.quote.discount) && amount(order.quote.base), 'Invalid stored group order.');
    for (const line of order.quote.lines) {
      requireValue(record(line) && typeof line.roomId === 'string' && amount(line.base)
        && amount(line.breakfast) && Array.isArray(line.guests), 'Invalid stored order line.');
    }
  }
  return raw as unknown as GroupState;
}

export function normalizeSelection(input: unknown): BookingSelection {
  requireValue(record(input) && typeof input.hotelId === 'string' && Array.isArray(input.rooms)
    && input.rooms.length > 0 && input.rooms.length <= 10 && typeof input.couponCode === 'string', 'Select between 1 and 10 rooms.');
  return {
    hotelId: input.hotelId,
    couponCode: input.couponCode.trim().toUpperCase(),
    rooms: input.rooms.map(raw => {
      requireValue(record(raw) && typeof raw.roomId === 'string' && Array.isArray(raw.guests)
        && raw.guests.length > 0 && raw.guests.length <= 10, 'Every room needs at least one guest.');
      return { roomId: raw.roomId, guests: raw.guests.map(g => {
        requireValue(record(g) && typeof g.name === 'string' && g.name.trim().length > 1 && g.name.length <= 120
          && validDate(g.birthDate) && validDate(g.arrival) && validDate(g.departure)
          && Array.isArray(g.breakfastDates) && g.breakfastDates.every(validDate), 'Enter a guest name, valid birth date and stay dates.');
        requireValue(new Set(g.breakfastDates).size === g.breakfastDates.length, 'Duplicate breakfast dates.');
        return { name: g.name.trim(), birthDate: g.birthDate, arrival: g.arrival, departure: g.departure,
          breakfastDates: [...g.breakfastDates].sort() as string[] };
      }) };
    }),
  };
}

/** An editable draft may contain blank names/dates; it is never a reservation. */
export function normalizeDraft(input: unknown): BookingSelection {
  requireValue(record(input) && typeof input.hotelId === 'string' && input.hotelId.length <= 100
    && typeof input.couponCode === 'string' && input.couponCode.length <= 100
    && Array.isArray(input.rooms) && input.rooms.length <= 10, 'Invalid draft.');
  return { hotelId: input.hotelId, couponCode: input.couponCode, rooms: input.rooms.map(r => {
    requireValue(record(r) && typeof r.roomId === 'string' && r.roomId.length <= 100
      && Array.isArray(r.guests) && r.guests.length > 0 && r.guests.length <= 10, 'Invalid draft room.');
    return { roomId: r.roomId, guests: r.guests.map(g => {
      requireValue(record(g) && typeof g.name === 'string' && g.name.length <= 120
        && [g.birthDate, g.arrival, g.departure].every(d => d === '' || validDate(d))
        && Array.isArray(g.breakfastDates) && g.breakfastDates.length <= 31 && g.breakfastDates.every(validDate), 'Invalid draft guest.');
      return { name: g.name, birthDate: g.birthDate as string, arrival: g.arrival as string,
        departure: g.departure as string, breakfastDates: [...g.breakfastDates] as string[] };
    }) };
  }) };
}

export function quoteGroup(state: GroupState, selection: BookingSelection): GroupQuote {
  const c = state.catalog;
  const hotel = c.hotels.find(h => h.id === selection.hotelId);
  requireValue(hotel, 'Unknown hotel.');
  const active = state.orders.filter(o => o.status === 'confirmed');
  const names = new Set<string>();
  const usage = new Map<string, number>();
  const lines = selection.rooms.map(selected => {
    const offer = hotel.rooms.find(r => r.id === selected.roomId);
    requireValue(offer, 'Unknown room type.');
    usage.set(offer.id, (usage.get(offer.id) || 0) + 1);
    const reserved = active.filter(o => o.quote.hotelId === hotel.id)
      .flatMap(o => o.quote.lines).filter(l => l.roomId === offer.id).length;
    requireValue(reserved + usage.get(offer.id)! <= offer.inventory, `${offer.name} is no longer available.`,);
    requireValue(selected.guests.length <= offer.maxGuests, `${offer.name} allows at most ${offer.maxGuests} guests.`);
    let breakfast = 0;
    for (const g of selected.guests) {
      const key = g.name.toLocaleLowerCase('en-GB');
      requireValue(!names.has(key), `${g.name} has been assigned more than once.`);
      requireValue(!active.flatMap(o => o.quote.lines).flatMap(l => l.guests)
        .some(old => old.name.toLocaleLowerCase('en-GB') === key && old.arrival < g.departure && g.arrival < old.departure), `${g.name} already has an active booking.`);
      names.add(key);
      requireValue(g.arrival >= c.checkIn && g.departure <= c.checkOut && g.arrival < g.departure, `Guest stay must be within ${c.checkIn}–${c.checkOut}.`);
      const age = ageOn(g.birthDate, g.arrival);
      requireValue(g.birthDate <= g.arrival && age >= 0 && age <= 120, 'Invalid guest age.');
      const allowed = breakfastDays(g.arrival, g.departure);
      requireValue(g.breakfastDates.every(d => allowed.includes(d)), `Breakfast dates must be mornings during ${g.name}'s stay.`);
      breakfast += g.breakfastDates.length * (age < c.breakfast.childUnder ? c.breakfast.child : c.breakfast.adult);
    }
    requireValue(selected.guests.some(g => ageOn(g.birthDate, g.arrival) >= 18), 'Each room requires an adult.');
    return { roomId: offer.id, name: offer.name, beds: offer.beds, features: [...offer.features],
      base: offer.stayPrice, breakfast, refundableUntil: offer.refundableUntil, guests: selected.guests };
  });
  const base = lines.reduce((sum, l) => sum + l.base, 0);
  const breakfast = lines.reduce((sum, l) => sum + l.breakfast, 0);
  let discount = 0;
  if (selection.couponCode) {
    requireValue(selection.couponCode === c.coupon.code, 'Unknown promotional code.');
    requireValue(!active.some(o => o.quote.couponCode === c.coupon.code), 'This promotional code is already used by an active order in this session.');
    requireValue(lines.length >= c.coupon.minimumRooms && base >= c.coupon.minimumBase, 'This order does not meet the promotional code minimum.');
    discount = Math.min(base, c.coupon.discount);
  }
  return { currency: c.currency, hotelId: hotel.id, hotelName: hotel.name, checkIn: c.checkIn, checkOut: c.checkOut,
    lines, base, breakfast, discount, total: base + breakfast - discount, couponCode: selection.couponCode };
}

export function confirmGroup(state: GroupState, input: unknown, requestId: unknown, expectedTotal: unknown): GroupOrder {
  requireValue(typeof requestId === 'string' && /^[a-zA-Z0-9-]{8,100}$/.test(requestId), 'Invalid request ID.');
  const selection = normalizeSelection(input);
  const selectionKey = JSON.stringify(selection);
  const prior = state.orders.find(o => o.requestId === requestId);
  if (prior) {
    requireValue(prior.selectionKey === selectionKey, 'Request ID was already used for a different order.');
    return prior;
  }
  const quote = quoteGroup(state, selection);
  requireValue(expectedTotal === quote.total, 'Price changed. Review a fresh quote before booking.');
  const order: GroupOrder = { id: `TH-${crypto.randomUUID().slice(0, 8).toUpperCase()}`, requestId,
    selectionKey, status: 'confirmed', createdAt: new Date().toISOString(), quote };
  state.orders.push(order);
  return order;
}

export function cancelGroup(state: GroupState, id: unknown): GroupOrder {
  const order = state.orders.find(o => o.id === id);
  requireValue(order, 'Unknown order.');
  if (order.status === 'cancelled') return order;
  // Pro-rate the order coupon across room bases, with an exact pence remainder.
  let allocated = 0;
  const refunded = order.quote.lines.reduce((sum, line, index) => {
    const discount = index === order.quote.lines.length - 1 ? order.quote.discount - allocated
      : order.quote.base ? Math.floor(order.quote.discount * line.base / order.quote.base) : 0;
    allocated += discount;
    const eligible = line.refundableUntil && Date.parse(`${state.catalog.bookingDate}T12:00:00Z`) <= Date.parse(line.refundableUntil);
    return sum + (eligible ? line.base - discount + line.breakfast : 0);
  }, 0);
  order.status = 'cancelled';
  order.cancellation = { refunded, retained: order.quote.total - refunded, effectiveDate: state.catalog.bookingDate };
  return order;
}
