"use client";
import { useEffect, useState } from "react";
import MarketPanel from '../components/vendor/MarketPanel';
import AmendBooking from '../components/vendor/AmendBooking';
import {
  BedIcon,
  BriefcaseIcon,
  CarIcon,
  InfoIcon,
  PlaneIcon,
} from "./icons";
import { Browse, Modal } from "./browse";
import { PropertyRooms } from "./property-rooms";
import {
  breakfastDays,
  type GroupState,
  type GroupSelection,
  type GroupGuest,
  type GroupQuote,
} from "../lib/commerce";
type Stage = "search" | "rooms" | "guests" | "review" | "trips";
const money = (v: number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(
    v / 100,
  );
const policy = (v: string | null) =>
  v
    ? `Refundable until ${new Date(v).toLocaleString("en-GB", { timeZone: "Europe/London" })} (Edinburgh)`
    : "Non-refundable";

export default function StayAtlas() {
  const [group, setGroup] = useState<GroupState>();
  const [stage, setStage] = useState<Stage>("search");
  const [selection, setSelection] = useState<GroupSelection>({
    hotelId: "",
    rooms: [],
  });
  const [quote, setQuote] = useState<GroupQuote>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [requestId, setRequestId] = useState("");
  const [showHelp, setShowHelp] = useState(false);
  const [cancelId, setCancelId] = useState("");
  const [deskOpen, setDeskOpen] = useState(false);
  const market = (group as (GroupState & { market?: any }) | undefined)?.market;
  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [stage]);
  useEffect(() => {
    if (stage === "trips" && (group?.orders.length || 0) > 0) {
      setDeskOpen(true);
    }
  }, [stage, group?.orders.length]);
  async function api(body?: unknown) {
    const cookie = new URLSearchParams(location.search).get("cookie");
    const response = await fetch(
      "/api/group-stays" +
        (cookie ? "?cookie=" + encodeURIComponent(cookie) : ""),
      {
        method: body ? "POST" : "GET",
        signal: AbortSignal.timeout(30000),
        headers: { "Content-Type": "application/json" },
        ...(body ? { body: JSON.stringify(body) } : {}),
      },
    );
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "Request failed");
    return data;
  }
  useEffect(() => {
    api()
      .then((data) => {
        setGroup(data.group);
        if (data.group.draft) setSelection(data.group.draft);
      })
      .catch((e) => setError(e.message));
  }, []);
  async function action(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  function change(next: GroupSelection) {
    setSelection(next);
    setQuote(undefined);
    setRequestId("");
  }
  function guest(): GroupGuest {
    return {
      name: "",
      birthDate: "",
      arrival: group!.catalog.checkIn,
      departure: group!.catalog.checkOut,
      breakfastDates: [],
    };
  }
  function updateGuest(
    room: number,
    person: number,
    update: Partial<GroupGuest>,
  ) {
    const next = structuredClone(selection),
      g = next.rooms[room].guests[person];
    Object.assign(g, update);
    g.breakfastDates = g.breakfastDates.filter((d) =>
      breakfastDays(g.arrival, g.departure).includes(d),
    );
    change(next);
  }
  async function saveDraft() {
    const data = await api({ action: "draft", selection });
    setGroup(data.group);
  }
  const hotel = group?.catalog.hotels.find((h) => h.id === selection.hotelId);
  const catalog = group?.catalog;
  return (
    <>
      <header className="site-header">
        <div className="header-inner">
          <button className="brand" onClick={() => setStage("search")}>
            StayAtlas<span>.com</span>
          </button>
          <div className="header-actions">
            <span>GBP</span>
            <span>English (UK)</span>
            {market && (
              <button
                type="button"
                className="header-desk-pill"
                onClick={() => {
                  setDeskOpen(true);
                  requestAnimationFrame(() => {
                    document
                      .getElementById("group-booking-desk")
                      ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
                  });
                }}
              >
                <BriefcaseIcon size={14} />
                <span>{market.groupCredit?.reference || "Group desk"}</span>
              </button>
            )}
          </div>
        </div>
        <nav className="header-nav" aria-label="Main navigation">
          <button
            className={stage !== "trips" ? "active" : ""}
            onClick={() => setStage("search")}
          >
            <BedIcon size={17} />
            <span>Stays</span>
          </button>
          <a href="/flights">
            <PlaneIcon size={17} />
            <span>Flights</span>
          </a>
          <a href="/airport-transfers">
            <CarIcon size={17} />
            <span>Airport transfers</span>
          </a>
          <button
            className={stage === "trips" ? "active" : ""}
            onClick={() => setStage("trips")}
          >
            <BriefcaseIcon size={16} />
            <span>My bookings</span>
            <b>
              {group?.orders.filter((o) => o.status === "confirmed").length ||
                0}
            </b>
          </button>
          <button onClick={() => setShowHelp(true)}>
            <InfoIcon size={16} />
            <span>Booking information</span>
          </button>
        </nav>
      </header>
      {showHelp && (
        <Modal
          title="Booking information"
          compact
          close={() => setShowHelp(false)}
        >
          <p>
            StayAtlas brings together independent hotel rates, flights and
            airport transfers with transparent GBP pricing and clear
            cancellation terms.
          </p>
          <p>
            Search properties, choose rooms, enter each guest’s stay dates and
            breakfast preferences, then review the itemized total before
            confirming. Manage or cancel orders under My bookings.
          </p>
          <p>
            Room conditions, not photographs, determine guaranteed facilities.
            Review the itemized refund deadlines before confirming your booking.
          </p>
          <div className="modal-actions">
            <button className="primary" onClick={() => setShowHelp(false)}>Close</button>
          </div>
        </Modal>
      )}
      {cancelId && (
        <Modal
          title="Cancel this reservation?"
          close={() => !busy && setCancelId("")}
        >
          <p>
            This cancels the entire reservation. Non-refundable charges will be
            retained.
          </p>
          <p>Reservation: {cancelId}</p>
          <div className="actions">
            <button disabled={busy} onClick={() => setCancelId("")}>
              Keep reservation
            </button>
            <button
              className="primary"
              disabled={busy}
              onClick={() =>
                action(async () => {
                  const data = await api({ action: "cancel", id: cancelId });
                  setGroup(data.group);
                  setNotice(
                    `Cancelled ${cancelId}. Refund ${money(data.order.cancellation.refunded)}; retained ${money(data.order.cancellation.retained)}.`,
                  );
                  setCancelId("");
                })
              }
            >
              Confirm cancellation
            </button>
          </div>
          {error && <p role="alert">{error}</p>}
        </Modal>
      )}
      <main className={"stage-" + stage}>
        {error && (
          <div role="alert" className="alert">
            {error}
          </div>
        )}
        {notice && (
          <div role="status" className="notice">
            {notice}
          </div>
        )}
        {!group ? (
          <section className="panel">
            {error
              ? "Could not load this session. Reload to retry."
              : "Loading your stays…"}
          </section>
        ) : (
          <>
            {stage === "search" && (
              <Browse
                group={group}
                choose={(id) => {
                  change({ hotelId: id, rooms: [] });
                  setStage("rooms");
                  setNotice("");
                }}
                resume={() => {
                  change(structuredClone(group.draft!));
                  setStage("guests");
                }}
              />
            )}
            {(stage === "rooms" || stage === "guests" || stage === "review") &&
              hotel && (
                <>
                  <button
                    className="back"
                    onClick={() =>
                      setStage(
                        stage === "rooms"
                          ? "search"
                          : stage === "guests"
                            ? "rooms"
                            : "guests",
                      )
                    }
                  >
                    ← Back
                  </button>
                  <div
                    className={
                      "steps " + (stage === "rooms" ? "visually-hidden" : "")
                    }
                  >
                    {["rooms", "guests", "review"].map((s, i) => (
                      <span key={s} className={stage === s ? "current" : ""}>
                        {i + 1} ·{" "}
                        {s === "rooms"
                          ? "Choose rooms"
                          : s === "guests"
                            ? "Guest details"
                            : "Review & confirm"}
                      </span>
                    ))}
                  </div>
                  {stage !== "rooms" && (
                    <>
                      <h1 className="page-title">{hotel.name}</h1>
                      <p>
                        {catalog!.checkIn} – {catalog!.checkOut} ·{" "}
                        {hotel.address}
                      </p>
                    </>
                  )}
                  {stage === "rooms" && (
                    <PropertyRooms
                      group={group}
                      hotel={hotel}
                      selection={selection}
                      change={change}
                      guest={guest}
                      busy={busy}
                      proceed={() =>
                        action(async () => {
                          await saveDraft();
                          setStage("guests");
                        })
                      }
                    />
                  )}
                  {stage === "guests" && (
                    <section className="form-width">
                      <p>
                        Enter each guest’s details, stay dates and breakfast
                        preferences below.
                      </p>
                      {selection.rooms.map((r, ri) => {
                        const room = hotel.rooms.find(
                          (x) => x.id === r.roomId,
                        )!;
                        return (
                          <article className="panel" key={ri}>
                            <h2>
                              Room {ri + 1} · {room.name}
                            </h2>
                            {r.guests.map((g, gi) => (
                              <fieldset key={gi}>
                                <legend>Guest {gi + 1}</legend>
                                <div className="guest-grid">
                                  <label>
                                    Full name
                                    <input
                                      aria-label={`Room ${ri + 1} guest ${gi + 1} name`}
                                      value={g.name}
                                      onChange={(e) =>
                                        updateGuest(ri, gi, {
                                          name: e.target.value,
                                        })
                                      }
                                    />
                                  </label>
                                  <label>
                                    Date of birth
                                    <input
                                      type="date"
                                      value={g.birthDate}
                                      onChange={(e) =>
                                        updateGuest(ri, gi, {
                                          birthDate: e.target.value,
                                        })
                                      }
                                    />
                                  </label>
                                  <label>
                                    Arrival
                                    <input
                                      type="date"
                                      min={catalog!.checkIn}
                                      max={catalog!.checkOut}
                                      value={g.arrival}
                                      onChange={(e) =>
                                        updateGuest(ri, gi, {
                                          arrival: e.target.value,
                                        })
                                      }
                                    />
                                  </label>
                                  <label>
                                    Departure
                                    <input
                                      type="date"
                                      min={catalog!.checkIn}
                                      max={catalog!.checkOut}
                                      value={g.departure}
                                      onChange={(e) =>
                                        updateGuest(ri, gi, {
                                          departure: e.target.value,
                                        })
                                      }
                                    />
                                  </label>
                                </div>
                                <p>
                                  Breakfast: adult{" "}
                                  {money(catalog!.breakfast.adult)}, under{" "}
                                  {catalog!.breakfast.childUnder}{" "}
                                  {money(catalog!.breakfast.child)} per morning.
                                </p>
                                <div className="breakfast">
                                  {breakfastDays(g.arrival, g.departure).map(
                                    (d) => (
                                      <label className="check" key={d}>
                                        <input
                                          type="checkbox"
                                          checked={g.breakfastDates.includes(d)}
                                          onChange={(e) =>
                                            updateGuest(ri, gi, {
                                              breakfastDates: e.target.checked
                                                ? [...g.breakfastDates, d]
                                                : g.breakfastDates.filter(
                                                    (x) => x !== d,
                                                  ),
                                            })
                                          }
                                        />
                                        {d}
                                      </label>
                                    ),
                                  )}
                                </div>
                                {r.guests.length > 1 && (
                                  <button
                                    onClick={() => {
                                      const next = structuredClone(selection);
                                      next.rooms[ri].guests.splice(gi, 1);
                                      change(next);
                                    }}
                                  >
                                    Remove guest
                                  </button>
                                )}
                              </fieldset>
                            ))}
                            <button
                              disabled={r.guests.length >= room.maxGuests}
                              onClick={() => {
                                const next = structuredClone(selection);
                                next.rooms[ri].guests.push(guest());
                                change(next);
                              }}
                            >
                              + Add guest to this room
                            </button>
                            {room.extraBed && (
                              <label className="check">
                                <input
                                  type="checkbox"
                                  checked={r.extraBed}
                                  onChange={(e) => {
                                    const next = structuredClone(selection);
                                    next.rooms[ri].extraBed = e.target.checked;
                                    change(next);
                                  }}
                                />
                                Add extra bed · {money(room.extraBed.price)}
                              </label>
                            )}
                          </article>
                        );
                      })}
                      <div className="actions">
                        <button
                          disabled={busy}
                          onClick={() => action(saveDraft)}
                        >
                          Save details
                        </button>
                        <button
                          className="primary"
                          disabled={busy}
                          onClick={() =>
                            action(async () => {
                              await saveDraft();
                              const data = await api({
                                action: "quote",
                                selection,
                              });
                              setQuote(data.quote);
                              setRequestId(crypto.randomUUID());
                              setStage("review");
                            })
                          }
                        >
                          Review exact price →
                        </button>
                      </div>
                    </section>
                  )}
                  {stage === "review" && quote && (
                    <div className="booking-layout">
                      <section className="panel">
                        <p className="eyebrow">
                          CHECK EVERYTHING BEFORE YOU BOOK
                        </p>
                        <h2>Your reservation details</h2>
                        {quote.lines.map((l, i) => (
                          <div className="quote-line" key={i}>
                            <h3>{l.name}</h3>
                            {l.guests.map((g) => (
                              <p key={g.name}>
                                {g.name} · {g.arrival} → {g.departure}
                                <br />
                                <small>
                                  Breakfast:{" "}
                                  {g.breakfastDates.join(", ") || "none"}
                                </small>
                              </p>
                            ))}
                            {l.charges.map((c, j) => (
                              <p className="charge" key={j}>
                                <span>
                                  {c.kind}
                                  <small>{policy(c.refundableUntil)}</small>
                                </span>
                                <strong>{money(c.amount)}</strong>
                              </p>
                            ))}
                          </div>
                        ))}
                        <p>
                          Cancellation applies to the whole order. Refunds are
                          calculated per charge according to the booked policy.
                        </p>
                      </section>
                      <aside className="panel basket">
                        <p className="eyebrow">TOTAL · TAX INCLUDED</p>
                        <strong className="grand-total">
                          {money(quote.total)}
                        </strong>
                        <p>
                          Includes your selected breakfasts and all mandatory
                          fees.
                        </p>
                        <button
                          className="primary"
                          disabled={busy}
                          onClick={() =>
                            action(async () => {
                              const data = await api({
                                action: "confirm",
                                selection,
                                requestId,
                                expectedTotal: quote.total,
                              });
                              setGroup(data.group);
                              setNotice(
                                `Reservation confirmed · ${data.order.id} · ${money(data.order.quote.total)}`,
                              );
                              change({ hotelId: "", rooms: [] });
                              setStage("trips");
                            })
                          }
                        >
                          {busy ? "Confirming…" : "Confirm booking"}
                        </button>
                      </aside>
                    </div>
                  )}
                </>
              )}
            {stage === "trips" && (
              <>
                <p className="eyebrow">YOUR TRAVEL NOTEBOOK</p>
                <h1 className="page-title">My bookings</h1>
                <p>
                  Manage your hotel reservations here. For <a href="/flights">flights</a> or{" "}
                  <a href="/airport-transfers">airport transfers</a>, select My travel bookings.
                </p>
                {!group.orders.length && (
                  <div className="panel bookings-empty">
                    <BriefcaseIcon size={36} />
                    <h2>No hotel bookings yet</h2>
                    <p>After you book a stay, you’ll find your confirmation and room details here.</p>
                    <button className="primary" onClick={() => setStage("search")}>
                      Find your stay
                    </button>
                  </div>
                )}
                {group.orders.map((o) => (
                  <article className="panel" key={o.id}>
                    <AmendBooking order={o} market={(group as any).market} />
                    <div className="results-heading">
                      <div>
                        <p className="eyebrow">{o.status}</p>
                        <h2>{o.quote.hotelName}</h2>
                        <code>{o.id}</code>
                      </div>
                      <strong className="total">{money(o.quote.total)}</strong>
                    </div>
                    {o.quote.lines.map((l, i) => (
                      <div className="quote-line" key={i}>
                        <h3>{l.name}</h3>
                        {l.guests.map((g) => (
                          <p key={g.name}>
                            {g.name} · {g.arrival} → {g.departure} · breakfast{" "}
                            {g.breakfastDates.join(", ") || "none"}
                          </p>
                        ))}
                        <details>
                          <summary>Price and cancellation breakdown</summary>
                          {l.charges.map((c, j) => (
                            <p key={j}>
                              {c.kind}: {money(c.amount)} ·{" "}
                              {policy(c.refundableUntil)}
                            </p>
                          ))}
                        </details>
                      </div>
                    ))}
                    {o.cancellation ? (
                      <p>
                        Refunded {money(o.cancellation.refunded)} · retained{" "}
                        {money(o.cancellation.retained)}
                      </p>
                    ) : market?.groupCredit ? (
                      <p className="muted">
                        Review cancellation refunds and group-credit adjustments
                        in the Group Booking Desk below.
                      </p>
                    ) : (
                      <button disabled={busy} onClick={() => setCancelId(o.id)}>
                        Cancel this order
                      </button>
                    )}
                  </article>
                ))}
              </>
            )}
          </>
        )}
        <MarketPanel
          id="group-booking-desk"
          onGroup={setGroup}
          expanded={deskOpen}
          onExpandedChange={setDeskOpen}
        />
      </main>
    </>
  );
}
