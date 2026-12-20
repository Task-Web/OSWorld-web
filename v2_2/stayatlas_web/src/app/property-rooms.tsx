"use client";
import { useState } from "react";
import type { GroupState, GroupSelection, GroupGuest } from "../lib/commerce";
import { remaining, type Hotel } from "../lib/browse-model";
import { Modal, money } from "./browse";
import { CalendarIcon, CheckIcon, PinIcon, UserIcon } from "./icons";
import {
  filterPropertyAmenities,
  formatBedLabel,
  formatRoomAvailability,
  propertyGalleryFor,
} from "../lib/market-display";
const policy = (value: string | null) =>
  value
    ? `Refundable until ${new Date(value).toLocaleString("en-GB", { timeZone: "Europe/London" })} (Edinburgh)`
    : "Non-refundable";

export function PropertyRooms({
  group,
  hotel,
  selection,
  change,
  guest,
  proceed,
  busy,
}: {
  group: GroupState;
  hotel: Hotel;
  selection: GroupSelection;
  change: (s: GroupSelection) => void;
  guest: () => GroupGuest;
  proceed: () => void;
  busy: boolean;
}) {
  const [photo, setPhoto] = useState<number | null>(null);
  const gallery = propertyGalleryFor(hotel.id);
  const nights = Math.round(
    (Date.parse(group.catalog.checkOut) - Date.parse(group.catalog.checkIn)) /
      86400000,
  );
  function countRoom(roomId: string, count: number) {
    const existing = selection.rooms.filter((r) => r.roomId === roomId);
    const other = selection.rooms.filter((r) => r.roomId !== roomId);
    const chosen = Array.from(
      { length: count },
      (_, i) =>
        existing[i] || {
          roomId,
          guests: [guest()],
          discountId: "",
          extraBed: false,
        },
    );
    change({ ...selection, rooms: [...other, ...chosen] });
  }
  return (
    <>
      <nav className="property-tabs" aria-label="Property sections">
        <a href="#overview">Overview</a>
        <a href="#availability">Info & prices</a>
        <a href="#facilities">Facilities</a>
        <a href="#house-rules">House rules</a>
      </nav>
      <div id="overview" className="property-heading">
        <div>
          <span className="rate-badge">
            Independent property · Tax-inclusive rates
          </span>
          <h1>{hotel.name}</h1>
          <p className="address property-address">
            <PinIcon size={15} />
            <span>{hotel.address}</span>
          </p>
        </div>
        <a className="primary" href="#availability">
          Reserve your rooms
        </a>
      </div>
      <div className="photo-grid">
        {gallery.slice(0, 5).map((item, i) => (
          <button
            key={item.id}
            aria-label={"View " + item.label}
            onClick={() => setPhoto(i)}
          >
            <img
              src={"/photos/" + item.id + ".jpg"}
              alt={item.label}
            />
            {i === 4 && <span>See all {gallery.length} photos</span>}
          </button>
        ))}
      </div>
      <p className="photo-note">
        Room layouts may vary by category. Check each room’s written features
        and guaranteed facilities below.
      </p>
      {photo !== null && (
        <Modal title="Property photos" close={() => setPhoto(null)}>
          <img
            className="lightbox-photo"
            src={"/photos/" + gallery[photo].id + ".jpg"}
            alt={gallery[photo].label}
          />
          <div className="lightbox-controls">
            <button
              onClick={() =>
                setPhoto((photo + gallery.length - 1) % gallery.length)
              }
            >
              ← Previous photo
            </button>
            <span>
              {photo + 1} / {gallery.length} · {gallery[photo].label}
            </span>
            <button onClick={() => setPhoto((photo + 1) % gallery.length)}>
              Next photo →
            </button>
          </div>
        </Modal>
      )}
      <div className="property-description">
        <section>
          <h2>About this property</h2>
          <p>{hotel.description}</p>
          <p>
            Choose the rooms that suit your group, then enter the actual stay
            dates and breakfast choices for each guest. Your reservation is
            confirmed only after you review the complete price.
          </p>
        </section>
        <aside className="highlights">
          <h3>Your stay at a glance</h3>
          <p>
            {group.catalog.checkIn} → {group.catalog.checkOut}
          </p>
          <strong>{nights} nights · tax-inclusive room rates</strong>
          <p>Taxes and mandatory fees included.</p>
          <a href="#availability">See room choices ↓</a>
        </aside>
      </div>
      <section id="facilities">
        <h2>Room features &amp; facilities</h2>
        <div className="facility-chips">
          {filterPropertyAmenities(
            hotel.rooms.flatMap((r) => r.features),
          ).map((f) => (
            <span key={f}>
              <CheckIcon size={14} />
              <span>{f}</span>
            </span>
          ))}
        </div>
        <p className="muted">
          Facilities vary by room. Accessibility is guaranteed only for room
          types explicitly marked below.
        </p>
      </section>
      <section id="availability">
        <h2>Availability</h2>
        <div className="availability-dates">
          <CalendarIcon size={17} />
          <strong>
            {group.catalog.checkIn} — {group.catalog.checkOut}
          </strong>
          <span>{nights} nights · choose room quantities below</span>
        </div>
        <div className="availability-layout">
          <div className="table-scroll">
            <table className="room-table">
              <caption>Choose your room types and quantities</caption>
              <thead>
                <tr>
                  <th>Room type</th>
                  <th>Sleeps</th>
                  <th>Price for {nights} nights</th>
                  <th>Your choices</th>
                  <th>Rooms</th>
                </tr>
              </thead>
              <tbody>
                {hotel.rooms.map((r) => {
                  const count = selection.rooms.filter(
                    (x) => x.roomId === r.id,
                  ).length;
                  const left = remaining(group, hotel, r);
                  const max = Math.min(
                    left,
                    10 - selection.rooms.length + count,
                  );
                  return (
                    <tr key={r.id}>
                      <td>
                        <strong className="room-name">{r.name}</strong>
                        <p>
                          {r.beds
                            .map((b) => formatBedLabel(b.type, b.count))
                            .join(" + ")}
                        </p>
                        <p className="stock">{formatRoomAvailability(left)}</p>
                        <small>{r.features.join(" · ")}</small>
                      </td>
                      <td>
                        <span
                          className="sleeps"
                          aria-label={`Maximum ${r.maxGuests} guests`}
                        >
                          {Array.from({ length: r.maxGuests }, (_, idx) => (
                            <UserIcon key={idx} size={16} />
                          ))}
                        </span>
                        <small>Up to {r.maxGuests}</small>
                      </td>
                      <td>
                        <strong>{money(r.stayPrice + r.mandatoryFee)}</strong>
                        <small>
                          Room {money(r.stayPrice)}
                          <br />
                          Fee {money(r.mandatoryFee)}
                          <br />
                          Tax included
                        </small>
                      </td>
                      <td>
                        <span
                          className={r.refundableUntil ? "positive" : "muted"}
                        >
                          {r.refundableUntil
                            ? "✓ Refundable room rate"
                            : "Non-refundable room rate"}
                        </span>
                        <p>Breakfast available separately</p>
                        <details>
                          <summary>Conditions & accessibility</summary>
                          <p>Room: {policy(r.refundableUntil)}</p>
                          <p>Breakfast: {policy(r.breakfastRefundableUntil)}</p>
                          <p>Mandatory fee: {policy(r.feeRefundableUntil)}</p>
                          <p>
                            Step-free:{" "}
                            {r.stepFree ? "guaranteed" : "not guaranteed"}
                            <br />
                            Walk-in shower:{" "}
                            {r.walkInShower ? "guaranteed" : "not guaranteed"}
                          </p>
                          {r.extraBed && (
                            <p>
                              Extra bed {money(r.extraBed.price)}, ages{" "}
                              {r.extraBed.minAge}–{r.extraBed.maxAge},{" "}
                              {r.extraBed.guaranteed
                                ? "guaranteed"
                                : "on request"}
                              . {policy(r.extraBed.refundableUntil)}
                            </p>
                          )}
                        </details>
                      </td>
                      <td>
                        <label className="sr-only" htmlFor={"quantity-" + r.id}>
                          {r.name} room quantity
                        </label>
                        <select
                          id={"quantity-" + r.id}
                          value={count}
                          disabled={max === 0}
                          onChange={(e) => countRoom(r.id, +e.target.value)}
                        >
                          {Array.from({ length: max + 1 }, (_, i) => (
                            <option key={i} value={i}>
                              {i}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <aside className="panel basket">
            <h3>
              {selection.rooms.length} room
              {selection.rooms.length !== 1 ? "s" : ""} selected
            </h3>
            {selection.rooms.map((r, i) => (
              <p key={i}>
                {hotel.rooms.find((x) => x.id === r.roomId)?.name}
                <button
                  aria-label={`Remove room ${i + 1}`}
                  onClick={() =>
                    change({
                      ...selection,
                      rooms: selection.rooms.filter((_, n) => n !== i),
                    })
                  }
                >
                  ×
                </button>
              </p>
            ))}
            <strong className="total">
              {money(
                selection.rooms.reduce((sum, r) => {
                  const room = hotel.rooms.find((x) => x.id === r.roomId)!;
                  return sum + room.stayPrice + room.mandatoryFee;
                }, 0),
              )}
            </strong>
            <small>
              Room + mandatory fees. Guest breakfasts and extras calculated
              next.
            </small>
            <button
              className="primary"
              disabled={!selection.rooms.length || busy}
              onClick={proceed}
            >
              Continue to guest details →
            </button>
            <p>You can review everything before confirming.</p>
          </aside>
        </div>
      </section>
      <section id="house-rules" className="house-rules">
        <h2>House rules</h2>
        <dl>
          <dt>Arrival & departure</dt>
          <dd>
            The room stay is {group.catalog.checkIn} to {group.catalog.checkOut}
            . Individual guest dates must fall within it.
          </dd>
          <dt>Cancellation</dt>
          <dd>
            Cancellation applies to the entire order. Room, breakfast, mandatory
            fees and extra beds can have different refund conditions; review the
            itemized terms before booking.
          </dd>
          <dt>Children & extra beds</dt>
          <dd>
            Check each room’s capacity and extra-bed age limits. Only explicitly
            guaranteed beds are included.
          </dd>
          <dt>Payments</dt>
          <dd>
            All prices are shown in GBP including taxes and mandatory fees.
            Review itemized cancellation policies before confirming.
          </dd>
        </dl>
      </section>
    </>
  );
}
