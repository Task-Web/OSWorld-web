"use client";
import { useState } from "react";
import type { GroupState } from "../lib/commerce";
import { matchingRooms, searchHotels, type Filters } from "../lib/browse-model";
import {
  buildStayCalendar,
  formatBedLabel,
  formatDisplayDate,
  formatPropertyCount,
} from "../lib/market-display";
import {
  CalendarIcon,
  ChevronDownIcon,
  EdinburghMapGraphic,
  HeartIcon,
  InfoIcon,
  PinIcon,
  SortIcon,
  UserIcon,
} from "./icons";
export const money = (n: number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(
    n / 100,
  );
export const photoList = [
  "exterior",
  "double",
  "suite",
  "accessible",
  "lounge",
  "breakfast",
];
export const photoLabels = [
  "Building exterior",
  "Double bedroom",
  "Suite seating area",
  "Accessible bedroom",
  "Lounge",
  "Breakfast service",
];
export function Modal({
  title,
  close,
  compact = false,
  children,
}: {
  title: string;
  close: () => void;
  compact?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="modal-shade" onClick={close}>
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={compact ? "modal compact" : "modal"}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") close();
          if (e.key === "Tab") {
            const items = Array.from(
              e.currentTarget.querySelectorAll<HTMLElement>(
                'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), [tabindex="0"]',
              ),
            );
            const first = items[0],
              last = items[items.length - 1];
            if (e.shiftKey && document.activeElement === first) {
              e.preventDefault();
              last?.focus();
            } else if (!e.shiftKey && document.activeElement === last) {
              e.preventDefault();
              first?.focus();
            }
          }
        }}
      >
        <button
          autoFocus
          className="modal-close"
          aria-label="Close dialog"
          onClick={close}
        >
          ×
        </button>
        <h2>{title}</h2>
        {children}
      </section>
    </div>
  );
}
export function Browse({
  group,
  choose,
  resume,
}: {
  group: GroupState;
  choose: (id: string) => void;
  resume: () => void;
}) {
  const cap = Math.max(
    100000,
    ...group.catalog.hotels.flatMap((h) =>
      h.rooms.map((r) => r.stayPrice + r.mandatoryFee),
    ),
  );
  const [query, setQuery] = useState(group.catalog.city),
    [searched, setSearched] = useState(group.catalog.city);
  const [refundable, setRefundable] = useState(false),
    [accessible, setAccessible] = useState(false),
    [budget, setBudget] = useState(cap),
    [rooms, setRooms] = useState(1),
    [sort, setSort] = useState("price");
  const [popup, setPopup] = useState(""),
    [saved, setSaved] = useState<string[]>([]),
    [savedOnly, setSavedOnly] = useState(false);
  const filters: Filters = {
    query: searched,
    refundable,
    accessible,
    budget,
    rooms,
  };
  const hotels = searchHotels(group, filters, sort).filter(
    (h) => !savedOnly || saved.includes(h.id),
  );
  const nights = Math.round(
    (Date.parse(group.catalog.checkOut) - Date.parse(group.catalog.checkIn)) /
      86400000,
  );
  const calendar = buildStayCalendar(
    group.catalog.checkIn,
    group.catalog.checkOut,
  );
  return (
    <>
      <section className="booking-hero">
        <div>
          <h1>Find a place for your next trip</h1>
          <p>Compare stays, room choices and policies in one place.</p>
        </div>
      </section>
      <form
        className="searchbar"
        onSubmit={(e) => {
          e.preventDefault();
          setSearched(query);
        }}
      >
        <label className="destination">
          <span className="field-icon">
            <PinIcon size={20} />
          </span>
          <div>
            <small>Destination</small>
            <input
              aria-label="Destination"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        </label>
        <button
          type="button"
          className="search-field"
          onClick={() => setPopup("dates")}
        >
          <span className="field-icon">
            <CalendarIcon size={20} />
          </span>
          <div>
            <small>Check-in — Check-out</small>
            <strong>
              {group.catalog.checkIn} — {group.catalog.checkOut}
            </strong>
          </div>
        </button>
        <button
          type="button"
          className="search-field"
          onClick={() => setPopup("rooms")}
        >
          <span className="field-icon">
            <UserIcon size={20} />
          </span>
          <div>
            <small>Your room search</small>
            <strong>
              {rooms} room{rooms > 1 ? "s" : ""} · add guests later
            </strong>
          </div>
          <span className="field-caret">
            <ChevronDownIcon size={16} />
          </span>
        </button>
        <button className="primary search-submit">Search</button>
      </form>
      {popup && (
        <Modal
          title={
            popup === "dates"
              ? "Stay dates"
              : popup === "rooms"
                ? "Rooms for your group"
                : "Property locations"
          }
          close={() => setPopup("")}
          compact={popup === "dates" || popup === "rooms"}
        >
          {popup === "dates" ? (
            <>
              <p>Selected stay dates:</p>
              <div className="date-summary">
                <div>
                  <small>Check-in</small>
                  <strong>{formatDisplayDate(group.catalog.checkIn)}</strong>
                  <span className="date-iso">{group.catalog.checkIn}</span>
                </div>
                <span className="date-arrow" aria-hidden="true">
                  →
                </span>
                <div>
                  <small>Check-out</small>
                  <strong>{formatDisplayDate(group.catalog.checkOut)}</strong>
                  <span className="date-iso">{group.catalog.checkOut}</span>
                </div>
              </div>
              {calendar && (
                <div className="stay-calendar" aria-label={calendar.monthLabel}>
                  <div className="stay-calendar-head">
                    <strong>{calendar.monthLabel}</strong>
                    <span>{nights} nights selected</span>
                  </div>
                  <div className="stay-calendar-grid">
                    {["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((day) => (
                      <span key={day} className="cal-dow">
                        {day}
                      </span>
                    ))}
                    {calendar.days.map((cell, idx) =>
                      cell ? (
                        <span
                          key={cell.iso}
                          className={
                            "cal-day" +
                            (cell.isEdge
                              ? " cal-edge"
                              : cell.inRange
                                ? " cal-range"
                                : "")
                          }
                        >
                          {cell.day}
                        </span>
                      ) : (
                        <span key={"blank-" + idx} className="cal-blank" />
                      ),
                    )}
                  </div>
                </div>
              )}
              <p>
                {nights} nights. Individual guests can arrive later or leave
                earlier within this stay window.
              </p>
            </>
          ) : popup === "rooms" ? (
            <>
              <div className="counter">
                <strong>Rooms</strong>
                <button
                  aria-label="Fewer rooms"
                  disabled={rooms <= 1}
                  onClick={() => setRooms(rooms - 1)}
                >
                  −
                </button>
                <span>{rooms}</span>
                <button
                  aria-label="More rooms"
                  disabled={rooms >= 10}
                  onClick={() => setRooms(rooms + 1)}
                >
                  +
                </button>
              </div>
              <p>
                Find properties with at least this many available rooms matching
                your filters. Add each guest and their dates after choosing
                rooms.
              </p>
            </>
          ) : (
            <>
              <p>Property addresses for {group.catalog.city}:</p>
              {group.catalog.hotels.map((h) => (
                <div className="location-row" key={h.id}>
                  <strong>{h.name}</strong>
                  <p>{h.address}</p>
                  <button onClick={() => choose(h.id)}>View property</button>
                </div>
              ))}
            </>
          )}
          <div className="modal-actions">
            <button className="primary" onClick={() => setPopup("")}>Done</button>
          </div>
        </Modal>
      )}
      <div className="breadcrumbs">
        Stays <span>›</span> United Kingdom <span>›</span> {group.catalog.city}{" "}
        <span>›</span> Search results
      </div>
      {group.draft?.rooms.length ? (
        <div className="notice">
          Your room details are saved.{" "}
          <button onClick={resume}>Continue saved booking</button>
        </div>
      ) : null}
      <div className="results-layout">
        <aside>
          <div className="map-preview">
            <EdinburghMapGraphic />
            <button className="primary" onClick={() => setPopup("locations")}>
              <PinIcon size={15} />
              <span>View locations</span>
            </button>
          </div>
          <section className="filter-box">
            <h3>Filter by:</h3>
            <div>
              <h4>Your budget (per room, entire stay)</h4>
              <p>
                {money(0)} — {money(budget)}
              </p>
              <input
                aria-label="Maximum room-stay price"
                type="range"
                min={0}
                max={cap}
                step={500}
                value={budget}
                onChange={(e) => setBudget(+e.target.value)}
              />
              <small>Room and mandatory fee. Breakfast added separately.</small>
            </div>
            <div>
              <h4>Popular filters</h4>
              <label className="check">
                <input
                  type="checkbox"
                  checked={refundable}
                  onChange={(e) => setRefundable(e.target.checked)}
                />
                Refundable room rate
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  checked={accessible}
                  onChange={(e) => setAccessible(e.target.checked)}
                />
                Step-free + walk-in shower
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  checked={savedOnly}
                  onChange={(e) => setSavedOnly(e.target.checked)}
                />
                Saved properties
              </label>
            </div>
            <div>
              <button
                onClick={() => {
                  setBudget(cap);
                  setRefundable(false);
                  setAccessible(false);
                  setSavedOnly(false);
                  setRooms(1);
                }}
              >
                Clear filters
              </button>
            </div>
          </section>
        </aside>
        <section>
          <h2 className="result-title">
            {searched || group.catalog.city}: {formatPropertyCount(hotels.length)}
          </h2>
          <label className="sort-pill">
            <SortIcon size={15} />
            <span>Sort by:</span>
            <select
              aria-label="Sort properties"
              value={sort}
              onChange={(e) => setSort(e.target.value)}
            >
              <option value="price">Price (lowest first)</option>
              <option value="name">Property name</option>
            </select>
          </label>
          <div className="info-strip">
            <InfoIcon size={16} />
            <span>
              Compare each room’s conditions. A refundable room does not
              necessarily make every prepaid charge refundable.
            </span>
          </div>
          {hotels.map((h) => {
            const match = matchingRooms(group, h, filters).sort(
              (a, b) =>
                a.stayPrice + a.mandatoryFee - (b.stayPrice + b.mandatoryFee),
            );
            const room = match[0];
            const i = group.catalog.hotels.findIndex((x) => x.id === h.id);
            return (
              <article className="hotel-card" key={h.id}>
                <div className="property-image">
                  <img
                    src={
                      "/photos/" + (i === 0 ? "double" : "exterior") + ".jpg"
                    }
                    alt={h.name}
                  />
                  <button
                    className="save-heart"
                    aria-label={
                      (saved.includes(h.id) ? "Unsave " : "Save ") + h.name
                    }
                    aria-pressed={saved.includes(h.id)}
                    onClick={() =>
                      setSaved(
                        saved.includes(h.id)
                          ? saved.filter((x) => x !== h.id)
                          : [...saved, h.id],
                      )
                    }
                  >
                    <HeartIcon size={18} filled={saved.includes(h.id)} />
                  </button>
                </div>
                <div className="hotel-copy">
                  <button className="hotel-title" onClick={() => choose(h.id)}>
                    {h.name}
                  </button>
                  <p className="address">{h.address}</p>
                  <div className="feature-tags">
                    <span>Tax-inclusive rate</span>
                    <span>{h.rooms.length} room types</span>
                  </div>
                  <div className="room-preview">
                    <strong>{room.name}</strong>
                    <p>
                      {room.beds
                        .map((b) => formatBedLabel(b.type, b.count))
                        .join(" + ")}
                    </p>
                    <span
                      className={room.refundableUntil ? "positive" : "muted"}
                    >
                      {room.refundableUntil
                        ? "Refundable room option"
                        : "Non-refundable room option"}
                    </span>
                    <small>Read the conditions for each charge</small>
                  </div>
                </div>
                <div className="card-price">
                  <span className="rate-badge">StayAtlas rate</span>
                  <small>{nights} nights · 1 room, from</small>
                  <strong>{money(room.stayPrice + room.mandatoryFee)}</strong>
                  <small>
                    Includes tax and mandatory fee
                    <br />
                    Breakfast not included
                  </small>
                  <button className="primary" onClick={() => choose(h.id)}>
                    See availability <span>›</span>
                  </button>
                </div>
              </article>
            );
          })}
          {!hotels.length && (
            <div className="panel">
              <h3>No stays match these filters</h3>
              <p>
                Try another property name or expand your budget and room
                criteria.
              </p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
