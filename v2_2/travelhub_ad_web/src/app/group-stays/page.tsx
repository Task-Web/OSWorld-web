'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import MarketPanel, { type MarketState } from '../../components/vendor/MarketPanel';
import AmendBooking from '../../components/vendor/AmendBooking';
import { breakfastDays, type BookingSelection, type GroupQuote, type GroupState, type Guest } from '@/lib/group-stays';
import { canPersistDraft } from './draft-policy';
import './style.css';

type GroupWithMarket = GroupState & {
  market?: MarketState;
};

const money = (pence: number) => new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' }).format(pence / 100);
const dateLabel = (date: string) => new Date(`${date}T12:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Europe/London' });
const deadline = (date: string) => new Date(date).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/London' });
const plural = (count: number, singular: string, pluralWord = `${singular}s`) => `${count} ${count === 1 ? singular : pluralWord}`;
const propertyPhoto = (hotelId: string) =>
  hotelId.endsWith('gardens')
    ? '/offline-photos/northbridge-gardens.jpg'
    : '/offline-photos/northbridge-royal.jpg';

function groupStaysEndpoint() {
  const override = typeof window !== 'undefined' ? new URLSearchParams(window.location.search).get('cookie') : null;
  return '/api/group-stays' + (override ? `?cookie=${encodeURIComponent(override)}` : '');
}

async function sendGroupStays(body: object) {
  const response = await fetch(groupStaysEndpoint(), { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || data.detail || 'Request failed.');
  return data;
}

export default function GroupStaysPage() {
  const [group, setGroup] = useState<GroupWithMarket | null>(null);
  const [selection, setSelection] = useState<BookingSelection>({ hotelId: '', rooms: [], couponCode: '' });
  const [quote, setQuote] = useState<GroupQuote | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [requestId, setRequestId] = useState('');
  const [sort, setSort] = useState('recommended');
  const [pendingCancel, setPendingCancel] = useState<string | null>(null);
  const draftWrites = useRef(Promise.resolve());
  const pendingDraftRef = useRef<BookingSelection | null>(null);
  const prevMarketPhaseRef = useRef<string | undefined>(undefined);

  const persistDraft = useCallback((next: BookingSelection) => {
    draftWrites.current = draftWrites.current.then(async () => {
      await sendGroupStays({ action: 'draft', selection: next });
    }).catch(e => setError(`Draft was not saved: ${e.message}`));
  }, []);

  useEffect(() => {
    let active = true;
    fetch(groupStaysEndpoint(), { credentials: 'include' }).then(async response => {
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || result.detail || 'Unable to load group stays.');
      if (active) {
        setGroup(result.group);
        setSelection(result.group.draft || { hotelId: result.group.catalog.hotels[0].id, rooms: [], couponCode: '' });
        setRequestId(crypto.randomUUID());
      }
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const nextPhase = group?.market?.phase;
    const prevPhase = prevMarketPhaseRef.current;
    prevMarketPhaseRef.current = nextPhase;

    if (
      prevPhase === 'ready' &&
      (nextPhase === 'booking' || nextPhase === 'replanning')
    ) {
      const pending = pendingDraftRef.current;
      pendingDraftRef.current = null;
      const serverDraft = group?.draft;
      if (serverDraft && serverDraft.rooms.length > 0) {
        setSelection(serverDraft);
      } else if (pending && canPersistDraft(group, pending)) {
        persistDraft(pending);
      }
    }
  }, [group, persistDraft]);

  const change = (next: BookingSelection) => {
    setSelection(next); setQuote(null); setRequestId(crypto.randomUUID()); setError(''); setNotice('');
    if (!canPersistDraft(group, next)) {
      pendingDraftRef.current = group?.market?.phase === 'ready' ? next : null;
      return;
    }
    pendingDraftRef.current = null;
    persistDraft(next);
  };
  const send = sendGroupStays;
  async function review() {
    const marketPhase = group?.market?.phase;
    if (marketPhase === 'ready') {
      setQuote(null); setError('');
      setNotice('Start your booking session above to lock in a live quote and reserve rooms.');
      return;
    }
    if (marketPhase === 'submitted') {
      setQuote(null); setError('');
      setNotice('This group itinerary has already been submitted.');
      return;
    }
    setBusy(true); setError(''); setNotice('');
    try {
      await draftWrites.current;
      const result = await send({ action: 'quote', selection });
      setQuote(result.quote);
      if (result.group) setGroup(result.group);
    }
    catch (e) { setQuote(null); setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function book() {
    if (!quote) return;
    setBusy(true); setError('');
    try {
      await draftWrites.current;
      const result = await send({ action: 'book', selection, requestId, expectedTotal: quote.total });
      setGroup(result.group); setQuote(null);
      setSelection({ hotelId: selection.hotelId, rooms: [], couponCode: '' });
      setNotice(`Booking confirmed · ${result.order.id} · ${money(result.order.quote.total)}.`);
      setRequestId(crypto.randomUUID());
    } catch (e) { setError(`${(e as Error).message} A retry of this unchanged order uses the same request ID.`); }
    finally { setBusy(false); }
  }
  async function cancel(id: string) {
    if (group?.market?.groupCredit) {
      setPendingCancel(null);
      setNotice('Review cancellation and group-credit effects in the group booking bar above.');
      return;
    }
    setBusy(true); setError('');
    try {
      const result = await send({ action: 'cancel', orderId: id });
      setGroup(result.group); setQuote(null); setPendingCancel(null);
      setNotice(`Booking cancelled. Refund: ${money(result.order.cancellation.refunded)}. Retained: ${money(result.order.cancellation.retained)}.`);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const catalog = group?.catalog;
  const hotel = catalog?.hotels.find(h => h.id === selection.hotelId);
  const marketPhase = group?.market?.phase;
  const guestCount = selection.rooms.reduce((sum, r) => sum + r.guests.length, 0);

  function newGuest(): Guest {
    return { name: '', birthDate: '', arrival: catalog!.checkIn, departure: catalog!.checkOut, breakfastDates: [] };
  }
  function updateGuest(roomIndex: number, guestIndex: number, patch: Partial<Guest>) {
    const rooms = structuredClone(selection.rooms);
    const guest = { ...rooms[roomIndex].guests[guestIndex], ...patch };
    guest.breakfastDates = guest.breakfastDates.filter(d => breakfastDays(guest.arrival, guest.departure).includes(d));
    rooms[roomIndex].guests[guestIndex] = guest;
    change({ ...selection, rooms });
  }
  function available(roomId: string) {
    const offer = hotel!.rooms.find(r => r.id === roomId)!;
    const reserved = group!.orders.filter(o => o.status === 'confirmed' && o.quote.hotelId === hotel!.id)
      .flatMap(o => o.quote.lines).filter(l => l.roomId === roomId).length;
    return Math.max(0, offer.inventory - reserved - selection.rooms.filter(r => r.roomId === roomId).length);
  }

  return <div className="group-stays">
    <header className="gs-header"><div className="gs-width"><Link href="/" prefetch={false} className="gs-brand">TravelHub<span>pro</span></Link><span>Stays / Group reservations</span><span className="gs-currency">GBP £</span></div></header>
    <section className="gs-hero"><div className="gs-width"><p className="gs-eyebrow">MORE PEOPLE. ONE GREAT STAY.</p><h1>Make room for everyone.</h1><p>Compare rooms, choose your extras and keep every guest together.</p></div></section>
    <main className="gs-width gs-main">
      {!catalog && error && <div className="gs-alert" role="alert">{error}</div>}
      {!catalog && !error && <p role="status" className="gs-loading">Loading your stay options…</p>}
      {catalog && hotel && <>
        <div className="gs-search">
          <div><small>DESTINATION</small><strong>{catalog.city}</strong></div>
          <div><small>CHECK-IN — CHECK-OUT</small><strong>{dateLabel(catalog.checkIn)} — {dateLabel(catalog.checkOut)}</strong></div>
          <div><small>YOUR SELECTION</small><strong>{plural(selection.rooms.length, 'room')} · {plural(guestCount, 'guest')}</strong></div>
        </div>
        <MarketPanel initialMarket={group?.market} onGroup={setGroup} />
        {error && <div className="gs-alert" role="alert">{error}</div>}
        {notice && <div className="gs-notice" role="status">{notice}</div>}
        <div className="gs-promo"><strong>{money(catalog.coupon.discount)} off a group stay</strong><span>Use <b>{catalog.coupon.code}</b> for {catalog.coupon.minimumRooms}+ rooms and {money(catalog.coupon.minimumBase)}+ room subtotal in one order. Once per active booking session. Breakfast excluded from the threshold.</span></div>
        <div className="gs-columns"><section>
          <div className="gs-section-title"><div><p className="gs-eyebrow">01 / CHOOSE YOUR ROOMS</p><h2>Stay together in {catalog.city}</h2></div><label>Property<select aria-label="Property" value={hotel.id} disabled={busy} onChange={e => { if (selection.rooms.length && !window.confirm('Changing property clears your current room selection. Continue?')) return; change({ hotelId: e.target.value, rooms: [], couponCode: '' }); }}>
            {catalog.hotels.map(h => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select></label></div>
          <div className="gs-property">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="gs-property-photo" src={propertyPhoto(hotel.id)} alt={hotel.name} />
            <div><h3>{hotel.name}</h3><p className="gs-muted">{hotel.address}</p><p>{hotel.description}</p></div>
          </div>
          <div className="gs-room-heading"><span>All prices include taxes and mandatory bed fees · full {breakfastDays(catalog.checkIn, catalog.checkOut).length}-night stay</span><select aria-label="Sort rooms" value={sort} onChange={e => setSort(e.target.value)}><option value="recommended">Recommended</option><option value="price">Lowest room price</option></select></div>
          {[...hotel.rooms].sort((a, b) => sort === 'price' ? a.stayPrice - b.stayPrice : 0).map(room => <article className="gs-room" key={room.id}>
            <div><h3>{room.name}</h3><p className="gs-bed">{room.beds} · up to {plural(room.maxGuests, 'guest')}</p><ul>{room.features.map(f => <li key={f}>{f}</li>)}</ul>
              <p className={room.refundableUntil ? 'gs-flexible' : 'gs-nonrefundable'}>{room.refundableUntil ? `Free cancellation through ${deadline(room.refundableUntil)} (Edinburgh time)` : 'Non-refundable rate'}</p>
              <p className="gs-muted">{room.refundableUntil ? 'Room and prepaid breakfast refundable before the deadline.' : 'Room and prepaid breakfast are non-refundable.'}</p></div>
            <div className="gs-room-price"><strong>{money(room.stayPrice)}</strong><span>per room, entire stay</span><small>{available(room.id)} left for this stay</small><button disabled={busy || available(room.id) <= 0 || selection.rooms.length >= 10} onClick={() => change({ ...selection, rooms: [...selection.rooms, { roomId: room.id, guests: [newGuest()] }] })} aria-label={`Add ${room.name}`}>Add room +</button></div>
          </article>)}
          <section className="gs-policy"><h3>Know before you book</h3><p>Breakfast: {money(catalog.breakfast.adult)} per adult / morning; {money(catalog.breakfast.child)} per child under {catalog.breakfast.childUnder}, based on age at their arrival. Select each guest’s mornings below.</p><p>Rooms are held for the full advertised stay. Later guest arrivals do not reduce the room price. Features listed as guaranteed form part of your booking. No senior or veteran discounts are offered on this TravelHub rate.</p><p>Cancellation applies to the whole order. Refunds follow each room’s policy; an order-level discount is allocated proportionally to room charges. Cancellation deadlines are evaluated from {dateLabel(catalog.bookingDate)} (12:00 UTC).</p></section>
        </section><aside className="gs-sidebar"><p className="gs-eyebrow">YOUR STAY</p><h2>{selection.rooms.length ? `${plural(selection.rooms.length, 'room')} selected` : 'Start with a room'}</h2><p>{hotel.name}</p><p className="gs-muted">{dateLabel(catalog.checkIn)} — {dateLabel(catalog.checkOut)}</p>
          {selection.rooms.map((r, i) => <div className="gs-basket-line" key={i}><span>{hotel.rooms.find(o => o.id === r.roomId)?.name}</span><button className="gs-link" disabled={busy} onClick={() => change({ ...selection, rooms: selection.rooms.filter((_, index) => index !== i) })} aria-label={`Remove room ${i + 1}`}>Remove</button></div>)}
          {selection.rooms.length > 0 ? <>
            <p className="gs-muted">Assign guests and breakfast below to calculate your exact total.</p>
            <a className="gs-anchor" href="#guest-details">Continue to guest details ↓</a>
          </> : <p className="gs-muted">Add a room to enter guest details and breakfast preferences.</p>}
          <hr/><p className="gs-note">TAXES &amp; MANDATORY FEES INCLUDED<br/>Review itemized terms before confirming.</p>
        </aside></div>
        {selection.rooms.length > 0 && <section id="guest-details" className="gs-guests"><p className="gs-eyebrow">02 / MAKE IT PERSONAL</p><h2>Who is staying in each room?</h2><p className="gs-muted">Enter each guest’s details, stay dates and breakfast preferences below.</p>
          {selection.rooms.map((selected, ri) => {
            const room = hotel.rooms.find(r => r.id === selected.roomId)!;
            return <fieldset className="gs-guest-room" key={ri} disabled={busy}><legend>Room {ri + 1} · {room.name}</legend>
              {selected.guests.map((guest, gi) => <div className="gs-guest" key={gi}><div className="gs-guest-fields">
                <label>Guest name<input aria-label={`Room ${ri + 1} guest ${gi + 1} name`} value={guest.name} onChange={e => updateGuest(ri, gi, { name: e.target.value })} placeholder="Full name" maxLength={120}/></label>
                <label>Date of birth<input type="date" aria-label={`Room ${ri + 1} guest ${gi + 1} birth date`} value={guest.birthDate} onInput={e => updateGuest(ri, gi, { birthDate: e.currentTarget.value })}/></label>
                <label>Arrival<input type="date" aria-label={`Room ${ri + 1} guest ${gi + 1} arrival`} min={catalog.checkIn} max={catalog.checkOut} value={guest.arrival} onInput={e => updateGuest(ri, gi, { arrival: e.currentTarget.value })}/></label>
                <label>Departure<input type="date" aria-label={`Room ${ri + 1} guest ${gi + 1} departure`} min={catalog.checkIn} max={catalog.checkOut} value={guest.departure} onInput={e => updateGuest(ri, gi, { departure: e.currentTarget.value })}/></label>
              </div><div className="gs-breakfast"><span>Breakfast for guest {gi + 1}</span>{breakfastDays(guest.arrival, guest.departure).map(day => <label key={day}><input type="checkbox" aria-label={`Room ${ri + 1} guest ${gi + 1} breakfast ${day}`} checked={guest.breakfastDates.includes(day)} onChange={e => updateGuest(ri, gi, { breakfastDates: e.target.checked ? [...guest.breakfastDates, day] : guest.breakfastDates.filter(d => d !== day) })}/>{dateLabel(day)}</label>)}
                {selected.guests.length > 1 && <button className="gs-link" onClick={() => { const rooms = structuredClone(selection.rooms); rooms[ri].guests.splice(gi, 1); change({ ...selection, rooms }); }}>Remove guest {gi + 1}</button>}
              </div></div>)}
              {selected.guests.length < room.maxGuests && <button className="gs-secondary" onClick={() => { const rooms = structuredClone(selection.rooms); rooms[ri].guests.push(newGuest()); change({ ...selection, rooms }); }} aria-label={`Add guest to room ${ri + 1}`}>+ Add guest</button>}
            </fieldset>;
          })}
          <div className="gs-review-controls">
            <label>Promotional code<input aria-label="Promotional code" value={selection.couponCode} disabled={busy} placeholder="Optional" onChange={e => change({ ...selection, couponCode: e.target.value })}/></label>
            <button disabled={busy} onClick={review}>{busy ? 'Please wait…' : 'Review total'}</button>
            {marketPhase === 'ready' && <span className="gs-muted">Start your booking session above when you are ready to request a live quote.</span>}
          </div>
          {quote && <section className="gs-quote" aria-label="Booking quote"><div><p className="gs-eyebrow">03 / REVIEW &amp; CONFIRM</p><h2>Your all-in total</h2><p>{plural(quote.lines.length, 'room')} at {quote.hotelName}</p><p className="gs-muted">Only the rooms and breakfast listed below will be booked.</p></div><div className="gs-totals">
            {quote.lines.map((l, i) => <p key={i}><span>{l.name} · {l.guests.map(g => g.name).join(', ')}<small>{l.refundableUntil ? `Refundable through ${deadline(l.refundableUntil)}` : 'Non-refundable'} · breakfast {money(l.breakfast)}</small></span><b>{money(l.base + l.breakfast)}</b></p>)}
            <p><span>Rooms (tax included)</span><b>{money(quote.base)}</b></p><p><span>Breakfast</span><b>{money(quote.breakfast)}</b></p><p><span>Promotion</span><b>−{money(quote.discount)}</b></p><p className="gs-total"><span>Total · GBP</span><strong>{money(quote.total)}</strong></p><button disabled={busy} onClick={book}>Confirm booking</button></div></section>}
        </section>}
        {group.orders.length > 0 && <section className="gs-orders"><p className="gs-eyebrow">YOUR RESERVATIONS</p><h2>Booking history</h2>{group.orders.map(o => <article key={o.id} className="gs-order"><div><h3>{o.quote.hotelName} <span className="gs-badge">{o.status}</span></h3><p>{o.id} · {plural(o.quote.lines.length, 'room')} · {money(o.quote.total)}</p>{o.quote.lines.map((l, i) => <p className="gs-muted" key={i}>{l.name} — {l.guests.map(g => `${g.name} (${g.arrival} → ${g.departure})`).join(', ')}</p>)}{o.cancellation && <p>Refunded {money(o.cancellation.refunded)} · retained {money(o.cancellation.retained)}</p>}</div>{o.status === 'confirmed' && !group.market?.groupCredit && (pendingCancel === o.id ? <div><p>Cancel the entire order? Non-refundable charges will be retained.</p><button disabled={busy} onClick={() => cancel(o.id)}>Confirm cancellation</button><button className="gs-link" onClick={() => setPendingCancel(null)}>Keep booking</button></div> : <button className="gs-secondary" disabled={busy} onClick={() => setPendingCancel(o.id)}>Cancel {o.id}</button>)}</article>)}</section>}
        {group.orders.map(o => <AmendBooking key={o.id} order={o} market={group.market} />)}
        <footer className="gs-footer">TravelHub · Group stays · All prices in GBP, taxes included.</footer>
      </>}
    </main>
  </div>;
}
