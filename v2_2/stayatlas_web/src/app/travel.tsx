"use client";
import { useEffect, useState } from "react";
import type { Catalog, Selection, Quote, Order } from "../lib/transport";
import { formatTravelReceipt } from "../lib/travel-receipt";
import {
  classifyTransportResponse,
  formatFlightOptionCount,
  formatTransferTitle,
} from "../lib/market-display";
import { BedIcon, BriefcaseIcon, CarIcon, InfoIcon, PlaneIcon, VehicleIcon } from "./icons";
import { Modal } from "./browse";
import "./travel.css";
type Passenger = Selection["passengers"][number];
type Data = {
  catalog: Catalog;
  inventory: Record<
    string,
    { seats: number; tiers: { price: number; seats: number }[] }
  >;
  orders: Order[];
  totalPaid: number;
};
const money = (v: number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(
    v / 100,
  );
const person = (): Passenger => ({
  name: "",
  birthDate: "",
  cabin: 0,
  bags: 0,
  assistance: false,
});
const local = (v: string) => v.slice(11, 16);
const duration = (start: string, end: string) => {
  const m = (Date.parse(end) - Date.parse(start)) / 60000;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
};
export default function Travel({ kind }: { kind: "flight" | "transfer" }) {
  const [data, setData] = useState<Data>();
  const [unavailable, setUnavailable] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<
    "search" | "passengers" | "review" | "orders"
  >("search");
  const [origin, setOrigin] = useState("LHR");
  const [destination, setDestination] = useState("EDI");
  const [date, setDate] = useState("2027-05-14");
  const [stops, setStops] = useState("all");
  const [sort, setSort] = useState("price");
  const [showHelp, setShowHelp] = useState(false);
  const [expanded, setExpanded] = useState("");
  const [selection, setSelection] = useState<Selection>();
  const [q, setQ] = useState<Quote & { charge?: number }>();
  const [requestId, setRequestId] = useState("");
  const [editing, setEditing] = useState<Order>();
  const [cancel, setCancel] = useState<Order>();
  const [cancelNames, setCancelNames] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const [airport, setAirport] = useState("EDI");
  async function api(body?: unknown) {
    const cookie = new URLSearchParams(location.search).get("cookie");
    const r = await fetch(
      "/api/transport" +
        (cookie ? "?cookie=" + encodeURIComponent(cookie) : ""),
      {
        method: body ? "POST" : "GET",
        headers: { "Content-Type": "application/json" },
        ...(body ? { body: JSON.stringify(body) } : {}),
      },
    );
    const v = await r.json();
    const outcome = classifyTransportResponse(r.ok, !body, v);
    if (outcome.kind === "error") {
      if (!body) setUnavailable(false);
      throw Error(outcome.message);
    }
    if (outcome.kind === "unavailable") {
      setData(undefined);
      setUnavailable(true);
      setError("");
      return v;
    }
    setUnavailable(false);
    setData(v);
    return v;
  }
  useEffect(() => {
    api().catch((e) => setError(e.message));
  }, []);
  async function run(fn: () => Promise<void>) {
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
  function pick(id: string) {
    setQ(undefined);
    setRequestId("");
    setSelection(
      kind === "flight"
        ? {
            kind,
            flight: id,
            fare: "basic",
            passengers: editing?.selection.passengers || [person()],
          }
        : {
            kind,
            service: id,
            direction: "arrival",
            pickup: `${date}T12:00:00+01:00`,
            hotels: ["northbridge-royal"],
            passengers: editing?.selection.passengers || [person()],
          },
    );
    setView("passengers");
  }
  function update(p: Partial<Selection>) {
    setSelection({ ...selection!, ...p } as Selection);
    setQ(undefined);
  }
  function updatePerson(i: number, p: Partial<Passenger>) {
    const rows = [...selection!.passengers];
    rows[i] = { ...rows[i], ...p };
    update({ passengers: rows });
  }
  async function review() {
    const v = await api(
      editing
        ? { action: "change-quote", orderId: editing.id, selection }
        : { action: "quote", selection },
    );
    setQ(v.quote);
    setRequestId(crypto.randomUUID());
    setView("review");
  }
  async function confirm() {
    const v = await api(
      editing
        ? {
            action: "change",
            orderId: editing.id,
            selection,
            fingerprint: q!.fingerprint,
            requestId,
          }
        : {
            action: "confirm",
            selection,
            fingerprint: q!.fingerprint,
            requestId,
          },
    );
    setNotice(`Confirmed · ${v.order.id}`);
    setEditing(undefined);
    setView("orders");
  }
  function receipt(o: Order) {
    if (!c) return;
    const text = formatTravelReceipt(o, c);
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${o.id}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  }
  const c = data?.catalog;
  const legsFor = (id: string) =>
    c!.flights
      .find((f) => f.id === id)!
      .legs.map((id) => c!.legs.find((l) => l.id === id)!);
  const cheapest = (id: string) =>
    data!.inventory[id].tiers.find((t) => t.seats)?.price ?? Infinity;
  const flights = c?.flights
    .filter((f) => {
      const ls = legsFor(f.id);
      return (
        ls[0].origin === origin &&
        (destination === "SCOTLAND"
          ? ["EDI", "GLA"].includes(ls.at(-1)!.destination)
          : ls.at(-1)!.destination === destination) &&
        ls[0].departure.startsWith(date) &&
        (stops !== "direct" || ls.length === 1)
      );
    })
    .sort((a, b) =>
      sort === "price"
        ? cheapest(a.id) - cheapest(b.id)
        : Date.parse(legsFor(a.id)[0].departure) -
          Date.parse(legsFor(b.id)[0].departure),
    );
  function itinerary(s: Selection) {
    if (s.kind === "transfer")
      return `${s.direction === "arrival" ? "Airport → hotel" : "Hotel → airport"} · ${s.service} · ${s.pickup.slice(0, 16).replace("T", " ")} UK time`;
    const ls = legsFor(s.flight);
    return `${s.flight} · ${ls[0].origin} → ${ls.at(-1)!.destination} · ${ls[0].departure.slice(0, 10)} · ${local(ls[0].departure)}–${local(ls.at(-1)!.arrival)} · ${s.fare}`;
  }
  return (
    <div className="travel-page">
      <header className="travel-header">
        <div>
          <a href="/" className="travel-brand">
            StayAtlas<span>.com</span>
          </a>
          <span>GBP · English (UK)</span>
        </div>
        <nav>
          <a href="/group-stays">
            <BedIcon size={17} />
            <span>Stays</span>
          </a>
          <a
            className={kind === "flight" && view !== "orders" ? "selected" : ""}
            href="/flights"
          >
            <PlaneIcon size={17} />
            <span>Flights</span>
          </a>
          <a
            className={
              kind === "transfer" && view !== "orders" ? "selected" : ""
            }
            href="/airport-transfers"
          >
            <CarIcon size={17} />
            <span>Airport transfers</span>
          </a>
          <button
            className={view === "orders" ? "selected" : ""}
            onClick={() => {
              setView("orders");
              run(async () => {
                await api();
              });
            }}
          >
            <BriefcaseIcon size={16} />
            <span>My travel bookings</span>
          </button>
          <button onClick={() => setShowHelp(true)}>
            <InfoIcon size={16} /> Booking information
          </button>
        </nav>
      </header>
      {showHelp && (
        <Modal title="Booking information" compact close={() => setShowHelp(false)}>
          <p>Open My travel bookings to review your flight and airport transfer reservations.</p>
          {c && <p>{c.notes}</p>}
          <div className="modal-actions">
            <button className="primary" onClick={() => setShowHelp(false)}>Close</button>
          </div>
        </Modal>
      )}
      <section className="travel-hero">
        <div className="travel-width">
          <small>YOUR NEXT JOURNEY</small>
          <h1>
            {kind === "flight"
              ? "Find your next flight"
              : "From the airport to your doorstep"}
          </h1>
          <p>
            {kind === "flight"
              ? "Compare flights and fares. Find the journey that works for you."
              : "Choose a shared shuttle or a vehicle just for your group."}
          </p>
        </div>
      </section>
      <main className="travel-width">
        {error && (
          <div role="alert" className="travel-error">
            {error}
            <button
              onClick={() =>
                run(async () => {
                  await api();
                })
              }
            >
              Refresh availability
            </button>
          </div>
        )}
        {notice && (
          <div role="status" className="travel-notice">
            {notice}
          </div>
        )}
        {!c && !error && !unavailable && <p>Loading travel options…</p>}
        {unavailable && !error && (
          <section className="travel-card travel-empty" role="status">
            <h2>
              {kind === "flight"
                ? "Flight schedules are currently unavailable"
                : "Airport transfer schedules are currently unavailable"}
            </h2>
            <p className="travel-muted">
              {kind === "flight"
                ? "Live flight timetables and fare availability are not loaded for this session right now. You can browse independent hotel stays in the meantime or check again shortly."
                : "Shared shuttle and private airport transfer timetables are not loaded for this session right now. You can browse independent hotel stays in the meantime or check again shortly."}
            </p>
            <div className="travel-empty-actions">
              <a className="travel-link-btn" href="/">
                Browse hotel stays
              </a>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await api();
                  })
                }
              >
                Check availability again
              </button>
            </div>
          </section>
        )}
        {c && view === "search" && (
          <>
            {editing && (
              <div className="travel-notice">
                Changing {editing.id}. Existing reservation stays confirmed
                until you accept a new quote.
                <button onClick={() => setEditing(undefined)}>
                  Exit change
                </button>
              </div>
            )}
            <form
              className="travel-search"
              onSubmit={(e) => {
                e.preventDefault();
                run(async () => {
                  await api();
                });
              }}
            >
              {kind === "flight" ? (
                <>
                  <label>
                    From
                    <select
                      value={origin}
                      onChange={(e) => setOrigin(e.target.value)}
                    >
                      {Object.entries(c.airports).map(([id, name]) => (
                        <option key={id} value={id}>
                          {name} ({id})
                        </option>
                      ))}
                    </select>
                  </label>
                  <button
                    type="button"
                    aria-label="Swap airports"
                    onClick={() => {
                      setOrigin(
                        destination === "SCOTLAND" ? "EDI" : destination,
                      );
                      setDestination(origin);
                    }}
                  >
                    ⇄
                  </button>
                  <label>
                    To
                    <select
                      value={destination}
                      onChange={(e) => setDestination(e.target.value)}
                    >
                      <option value="SCOTLAND">Edinburgh & Glasgow</option>
                      {Object.entries(c.airports).map(([id, name]) => (
                        <option key={id} value={id}>
                          {name} ({id})
                        </option>
                      ))}
                    </select>
                  </label>
                </>
              ) : (
                <label>
                  Airport
                  <select
                    value={airport}
                    onChange={(e) => setAirport(e.target.value)}
                  >
                    <option value="EDI">Edinburgh (EDI)</option>
                    <option value="GLA">Glasgow (GLA)</option>
                  </select>
                </label>
              )}
              <label>
                {kind === "flight" ? "One-way departure" : "Pickup date"}
                <input
                  type="date"
                  required
                  value={date}
                  onChange={(e) => setDate(e.target.value)}
                />
              </label>
              <button className="primary" disabled={busy}>
                Search
              </button>
            </form>
            <div className="travel-columns">
              <aside>
                <h3>Make it your journey</h3>
                {kind === "flight" ? (
                  <>
                    <label>
                      Stops
                      <select
                        value={stops}
                        onChange={(e) => setStops(e.target.value)}
                      >
                        <option value="all">Any number of stops</option>
                        <option value="direct">Direct only</option>
                      </select>
                    </label>
                    <label>
                      Sort by
                      <select
                        value={sort}
                        onChange={(e) => setSort(e.target.value)}
                      >
                        <option value="price">Lowest price</option>
                        <option value="time">Departure time</option>
                      </select>
                    </label>
                  </>
                ) : (
                  <p>
                    Prices include taxes. Check vehicle capacity, luggage and
                    accessibility before booking.
                  </p>
                )}
                <p className="travel-muted">
                  All fares are shown in GBP including applicable taxes.
                </p>
                <details>
                  <summary>Booking information</summary>
                  <p>{c.notes}</p>
                </details>
              </aside>
              <section className="travel-results">
                {kind === "flight" ? (
                  <>
                    <h2>{formatFlightOptionCount(flights?.length ?? 0)}</h2>
                    {flights?.map((f) => {
                      const ls = legsFor(f.id),
                        price = cheapest(f.id),
                        inv = data!.inventory[f.id];
                      return (
                        <article className="travel-card" key={f.id}>
                          <div className="travel-flight-row">
                            <div>
                              <small className="travel-carrier">
                                <span aria-hidden="true" className="carrier-badge">
                                  {f.airline.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase()}
                                </span>
                                {f.airline} · {f.id}
                              </small>
                              <h3 className="flight-times">
                                {local(ls[0].departure)}
                                <span className="route-line">
                                  <span className="sr-only"> → </span>
                                  <PlaneIcon size={16} />
                                </span>
                                {local(ls.at(-1)!.arrival)}
                              </h3>
                              <p>
                                {ls[0].origin} → {ls.at(-1)!.destination} ·{" "}
                                {duration(ls[0].departure, ls.at(-1)!.arrival)}
                              </p>
                              <p>
                                {ls.length === 1
                                  ? "Direct"
                                  : `1 stop · ${ls[0].destination}`}{" "}
                                · {inv.seats} seats remaining
                              </p>
                            </div>
                            <div className="travel-price">
                              <small>From, per adult</small>
                              <strong>
                                {Number.isFinite(price)
                                  ? money(price)
                                  : "Sold out"}
                              </strong>
                              <small>Small personal bag included</small>
                              <button
                                className="primary"
                                disabled={!inv.seats || !Number.isFinite(price)}
                                onClick={() => pick(f.id)}
                              >
                                Select flight
                              </button>
                            </div>
                          </div>
                          <button
                            className="text-button"
                            onClick={() =>
                              setExpanded(expanded === f.id ? "" : f.id)
                            }
                          >
                            Flight details {expanded === f.id ? "−" : "+"}
                          </button>
                          {expanded === f.id && (
                            <div className="travel-details">
                              {ls.map((l, i) => (
                                <div key={l.id}>
                                  {i > 0 && (
                                    <p>
                                      <b>
                                        Connection in {l.origin}:{" "}
                                        {duration(
                                          ls[i - 1].arrival,
                                          l.departure,
                                        )}
                                      </b>
                                    </p>
                                  )}
                                  <p>
                                    {l.id} · {c.airports[l.origin]}{" "}
                                    {local(l.departure)} →{" "}
                                    {c.airports[l.destination]}{" "}
                                    {local(l.arrival)}
                                  </p>
                                </div>
                              ))}
                              <p>
                                Times are local to each airport.{" "}
                                {f.throughBaggage
                                  ? "Checked bags are transferred through on this ticket."
                                  : "Collect and recheck bags."}
                              </p>
                              <p>
                                Children aged 2–11: {money(f.childDiscount)} off
                                the base fare. Children must travel with an
                                adult.
                              </p>
                            </div>
                          )}
                        </article>
                      );
                    })}
                  </>
                ) : (
                  <>
                    <h2>Choose your transfer</h2>
                    {c.transfers
                      .filter((t) => t.airport === airport)
                      .map((t) => (
                        <article className="travel-card" key={t.id}>
                          <div className="travel-flight-row">
                            <div>
                              <h3 className="vehicle-heading">
                                <VehicleIcon kind={t.kind} /> {formatTransferTitle(t.kind)}
                              </h3>
                              <p>
                                {c.airports[t.airport]} ↔ Edinburgh hotels ·{" "}
                                {t.minutes} min
                              </p>
                              <p>
                                {t.seats} passengers · {t.bags} checked bags ·{" "}
                                {t.accessible
                                  ? "Accessible vehicle"
                                  : "Not wheelchair accessible"}
                              </p>
                              <p>
                                {t.starts}–{t.ends} UK time ·{" "}
                                {t.kind === "shuttle"
                                  ? "Every hour on the hour"
                                  : "Your choice of pickup time"}
                              </p>
                              <p>
                                Cancellation {money(t.cancelFee)} · changes{" "}
                                {money(t.changeFee)} + positive price difference
                              </p>
                              <p>
                                Northbridge Royal &amp; Northbridge Gardens ·
                                second hotel stop +{money(t.extraStop)} (+15
                                min)
                              </p>
                            </div>
                            <div className="travel-price">
                              <strong>{money(t.price)}</strong>
                              <small>
                                {t.perPerson ? "per passenger" : "per vehicle"}
                              </small>
                              <button
                                className="primary"
                                onClick={() => pick(t.id)}
                              >
                                Choose transfer
                              </button>
                            </div>
                          </div>
                        </article>
                      ))}
                  </>
                )}
              </section>
            </div>
          </>
        )}
        {c && selection && view === "passengers" && (
          <section className="travel-card">
            <button onClick={() => setView("search")}>← Back to options</button>
            <h2>{editing ? "Change reservation" : "Traveller details"}</h2>
            <p>{itinerary(selection)}</p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                run(review);
              }}
            >
              {selection.kind === "flight" ? (
                <fieldset>
                  <legend>Choose a fare</legend>
                  <div className="travel-fares">
                    {c.fares.map((f) => (
                      <label
                        key={f.id}
                        className={selection.fare === f.id ? "chosen" : ""}
                      >
                        <input
                          type="radio"
                          name="fare"
                          checked={selection.fare === f.id}
                          onChange={() => update({ fare: f.id })}
                        />
                        <b>{f.id}</b>
                        <p>+{money(f.supplement)} per person</p>
                        <p>
                          {f.cabin} cabin bag · {f.bags} checked bag
                        </p>
                        <p>
                          Extra cabin {money(f.cabinFee)} · checked{" "}
                          {money(f.bagFee)}
                        </p>
                        <p>
                          {f.cancelFee === null
                            ? "Non-refundable"
                            : `Cancellation ${money(f.cancelFee)} per person`}
                        </p>
                        <p>
                          Changes {money(f.changeFee)} per person + positive
                          fare difference
                        </p>
                      </label>
                    ))}
                  </div>
                </fieldset>
              ) : (
                <div className="travel-form-row">
                  <label>
                    Direction
                    <select
                      value={selection.direction}
                      onChange={(e) =>
                        update({
                          direction: e.target.value as "arrival" | "departure",
                        })
                      }
                    >
                      <option value="arrival">Airport to hotel</option>
                      <option value="departure">Hotel to airport</option>
                    </select>
                  </label>
                  <label>
                    Pickup (UK local time)
                    <input
                      type="datetime-local"
                      required
                      value={selection.pickup.slice(0, 16)}
                      onChange={(e) =>
                        update({ pickup: e.target.value + ":00+01:00" })
                      }
                    />
                  </label>
                  <label>
                    Hotel stops
                    <select
                      value={selection.hotels.join(",")}
                      onChange={(e) =>
                        update({ hotels: e.target.value.split(",") })
                      }
                    >
                      <option value="northbridge-royal">
                        Northbridge Royal
                      </option>
                      <option value="northbridge-gardens">
                        Northbridge Gardens
                      </option>
                      <option value="northbridge-royal,northbridge-gardens">
                        Royal and Gardens (+15 min)
                      </option>
                    </select>
                  </label>
                </div>
              )}
              {selection.passengers.map((p, i) => (
                <fieldset key={i}>
                  <legend>Passenger {i + 1}</legend>
                  <div className="travel-form-row">
                    <label>
                      Full name
                      <input
                        required
                        value={p.name}
                        disabled={!!editing && selection.kind === "flight"}
                        onChange={(e) =>
                          updatePerson(i, { name: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Date of birth
                      <input
                        required
                        type="date"
                        value={p.birthDate}
                        disabled={!!editing && selection.kind === "flight"}
                        onChange={(e) =>
                          updatePerson(i, { birthDate: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Cabin bags
                      <input
                        type="number"
                        min={0}
                        max={2}
                        value={p.cabin}
                        onChange={(e) =>
                          updatePerson(i, { cabin: Number(e.target.value) })
                        }
                      />
                    </label>
                    <label>
                      Checked bags
                      <input
                        type="number"
                        min={0}
                        max={3}
                        value={p.bags}
                        onChange={(e) =>
                          updatePerson(i, { bags: Number(e.target.value) })
                        }
                      />
                    </label>
                  </div>
                  <label>
                    <input
                      type="checkbox"
                      checked={p.assistance}
                      onChange={(e) =>
                        updatePerson(i, { assistance: e.target.checked })
                      }
                    />{" "}
                    Airport mobility assistance / accessible vehicle
                  </label>
                  {selection.passengers.length > 1 &&
                    !(editing && selection.kind === "flight") && (
                      <button
                        type="button"
                        onClick={() =>
                          update({
                            passengers: selection.passengers.filter(
                              (_, j) => i !== j,
                            ),
                          })
                        }
                      >
                        Remove passenger
                      </button>
                    )}
                </fieldset>
              ))}
              {!(editing && selection.kind === "flight") && (
                <button
                  type="button"
                  onClick={() =>
                    update({ passengers: [...selection.passengers, person()] })
                  }
                >
                  + Add passenger
                </button>
              )}
              <button className="primary" disabled={busy}>
                Review price
              </button>
            </form>
          </section>
        )}
        {c && q && view === "review" && (
          <section className="travel-card">
            <h2>Review your reservation</h2>
            <p>{itinerary(q.selection)}</p>
            {q.lines.map((l) => (
              <p className="travel-line" key={l.name}>
                <span>{l.name}</span>
                <b>{money(l.amount)}</b>
              </p>
            ))}
            <h3 className="travel-line">
              <span>New reservation value</span>
              {money(q.total)}
            </h3>
            {editing && <h3>Additional payment: {money(q.charge!)}</h3>}
            <p>Includes taxes and selected baggage.</p>
            <p>{c.notes}</p>
            <button onClick={() => setView("passengers")}>Edit details</button>
            <button
              disabled={busy}
              className="primary"
              onClick={() => run(confirm)}
            >
              {editing ? "Confirm change" : "Confirm booking"}
            </button>
            <button onClick={() => run(review)}>Refresh quote</button>
          </section>
        )}
        {c && view === "orders" && (
          <>
            <div className="travel-line">
              <h2>My travel bookings</h2>
              <button
                onClick={() => {
                  setEditing(undefined);
                  setView("search");
                }}
              >
                Find more {kind === "flight" ? "flights" : "transfers"}
              </button>
            </div>
            <p>
              Total paid, after refunds: <b>{money(data!.totalPaid)}</b>
            </p>
            {data!.orders
              .filter((o) => o.selection.kind === kind)
              .map((o) => (
                <article className="travel-card" key={o.id}>
                  <small>
                    {o.id} · {o.status}
                  </small>
                  <h3>{itinerary(o.selection)}</h3>
                  <p>{o.selection.passengers.map((p) => p.name).join(" · ")}</p>
                  <p>
                    Paid {money(o.paid)} · Refunded {money(o.refunded)}
                  </p>
                  <button onClick={() => receipt(o)}>
                    Download confirmation
                  </button>
                  {o.status === "confirmed" && (
                    <>
                      <button
                        onClick={() => {
                          setEditing(o);
                          setSelection(o.selection);
                          setView("passengers");
                        }}
                      >
                        Change details
                      </button>
                      <button
                        onClick={() => {
                          setEditing(o);
                          setView("search");
                        }}
                      >
                        Choose another{" "}
                        {kind === "flight" ? "flight" : "vehicle"}
                      </button>
                      <button
                        onClick={() => {
                          setCancel(o);
                          setCancelNames(o.lines.map((l) => l.name));
                        }}
                      >
                        Cancel reservation / passengers
                      </button>
                    </>
                  )}
                </article>
              ))}
          </>
        )}
        {cancel && (
          <div className="travel-overlay">
            <section
              role="dialog"
              aria-modal="true"
              aria-label="Cancel booking"
              className="travel-card"
            >
              <h2>Cancel booking</h2>
              <p>
                Refunds follow the booked fare or vehicle policy. Change fees
                already paid are not refunded.
              </p>
              {cancel.lines.map((l) => (
                <label className="travel-line" key={l.name}>
                  <span>
                    <input
                      type="checkbox"
                      checked={cancelNames.includes(l.name)}
                      disabled={cancel.selection.kind === "transfer"}
                      onChange={(e) =>
                        setCancelNames(
                          e.target.checked
                            ? [...cancelNames, l.name]
                            : cancelNames.filter((n) => n !== l.name),
                        )
                      }
                    />
                    {l.name}
                  </span>
                  <span>{money(l.amount)}</span>
                </label>
              ))}
              <button onClick={() => setCancel(undefined)}>Keep booking</button>
              <button
                disabled={busy || !cancelNames.length}
                className="primary"
                onClick={() =>
                  run(async () => {
                    await api({
                      action: "cancel",
                      orderId: cancel.id,
                      names: cancelNames,
                      requestId: crypto.randomUUID(),
                    });
                    setCancel(undefined);
                    setNotice(
                      "Cancellation completed. Refund recorded in your booking.",
                    );
                  })
                }
              >
                Confirm cancellation
              </button>
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
