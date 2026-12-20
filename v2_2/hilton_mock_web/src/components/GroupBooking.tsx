"use client";
import React, { useCallback, useEffect, useRef, useState } from "react";
import MarketPanel, { type MarketSummary } from "./MarketPanel";
import AmendBooking from "./AmendBooking";
import Link from "next/link";
import { useCookieOverride } from "@/hooks/use-cookie-override";
import {
  breakfastDays,
  type GroupState,
  type GroupSelection,
  type GroupGuest,
  type GroupQuote,
} from "@/lib/group-booking";
import { canPersistDraft } from "./group-draft-policy";
import styles from "./GroupBooking.module.css";

const money = (n: number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(
    n / 100,
  );
const policy = (value: string | null) =>
  value
    ? `Fully refundable through ${new Date(value).toLocaleString("en-GB", { timeZone: "Europe/London", dateStyle: "medium", timeStyle: "short" })} (Edinburgh time)`
    : "Non-refundable";
async function api(body?: unknown) {
  const res = await fetch(
    "/api/group-stays",
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : undefined,
  );
  const data = await res.json();
  if (!res.ok) throw Error(data.error || "Unable to update reservation");
  return data;
}
type GroupStateWithMarket = GroupState & { market?: MarketSummary };
export default function GroupBooking() {
  const { ready } = useCookieOverride();
  const [group, setGroup] = useState<GroupStateWithMarket>();
  const [draft, setDraft] = useState<GroupSelection>();
  const [quote, setQuote] = useState<GroupQuote>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [marketSyncTick, setMarketSyncTick] = useState(0);
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const requestId = useRef("");
  const guarded = useRef(false);
  const pendingDraftRef = useRef<GroupSelection | null>(null);
  const prevMarketPhaseRef = useRef<string | undefined>(undefined);
  const persistDraft = useCallback((next: GroupSelection) => {
    queue.current = queue.current
      .catch(() => {})
      .then(() => api({ action: "draft", selection: next }))
      .then(() => setError(""))
      .catch((e) => setError(`Draft not saved: ${e.message}`));
  }, []);
  useEffect(() => {
    if (!ready) return;
    void api()
      .then(({ group }) => {
        setGroup(group);
        setDraft(
          group.draft || { hotelId: group.catalog.hotels[0].id, rooms: [] },
        );
      })
      .catch((e) => setError(e.message));
  }, [ready]);
  useEffect(() => {
    const nextPhase = group?.market?.phase;
    const prevPhase = prevMarketPhaseRef.current;
    prevMarketPhaseRef.current = nextPhase;

    if (
      prevPhase === "ready" &&
      (nextPhase === "booking" || nextPhase === "replanning")
    ) {
      const pending = pendingDraftRef.current;
      pendingDraftRef.current = null;
      const serverDraft = group?.draft;
      if (serverDraft && serverDraft.rooms.length > 0) {
        setDraft(serverDraft);
      } else if (pending && canPersistDraft(group, pending)) {
        persistDraft(pending);
      }
    }
  }, [group, persistDraft]);
  function edit(next: GroupSelection) {
    setDraft(next);
    setQuote(undefined);
    setNotice("");
    setError("");
    requestId.current = "";
    if (!canPersistDraft(group, next)) {
      pendingDraftRef.current = group?.market?.phase === "ready" ? next : null;
      return;
    }
    pendingDraftRef.current = null;
    persistDraft(next);
  }
  async function act(action: "quote" | "confirm" | "cancel", id?: string) {
    if (action === "quote") {
      const marketPhase = group?.market?.phase;
      if (marketPhase === "ready") {
        setQuote(undefined);
        setError("");
        setNotice(
          "Start your booking session above when you are ready to request a live quote.",
        );
        return;
      }
      if (marketPhase === "submitted") {
        setQuote(undefined);
        setError("");
        setNotice("This group itinerary has already been submitted.");
        return;
      }
    }
    if (guarded.current) return;
    guarded.current = true;
    setBusy(true);
    setError("");
    try {
      await queue.current;
      if (action === "quote") {
        const data = await api({ action, selection: draft });
        setQuote(data.quote);
        if (data.group) {
          setGroup(data.group);
        } else if (group?.market) {
          setMarketSyncTick((t) => t + 1);
        }
        requestId.current = crypto.randomUUID();
      } else {
        const data = await api(
          action === "confirm"
            ? {
                action,
                selection: draft,
                requestId: requestId.current,
                expectedTotal: quote?.total,
              }
            : { action, id },
        );
        setGroup(data.group);
        setQuote(undefined);
        if (!data.group?.market && group?.market) {
          setMarketSyncTick((t) => t + 1);
        }
        if (action === "confirm") {
          setDraft({ hotelId: draft!.hotelId, rooms: [] });
          setNotice(`Reservation confirmed: ${data.order.id}`);
        } else
          setNotice(
            `Reservation cancelled. Refund: ${money(data.order.cancellation.refunded)}`,
          );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      guarded.current = false;
      setBusy(false);
    }
  }
  if (!group || !draft)
    return (
      <main className={styles.page}>
        <h1>Northbridge Hotels</h1>
        <p role="status">{error || "Loading your stay…"}</p>
      </main>
    );
  const c = group.catalog,
    hotel = c.hotels.find((h) => h.id === draft.hotelId) || c.hotels[0];
  const guest = (): GroupGuest => ({
    name: "",
    birthDate: "",
    arrival: c.checkIn,
    departure: c.checkOut,
    breakfastDates: [],
  });
  const roomEdit = (
    i: number,
    patch: Partial<GroupSelection["rooms"][number]>,
  ) =>
    edit({
      ...draft,
      rooms: draft.rooms.map((r, j) => (j === i ? { ...r, ...patch } : r)),
    });
  function guestEdit(i: number, j: number, patch: Partial<GroupGuest>) {
    const guests = draft!.rooms[i].guests.map((g, k) => {
      if (k !== j) return g;
      const next = { ...g, ...patch };
      if (patch.arrival !== undefined || patch.departure !== undefined)
        next.breakfastDates = next.breakfastDates.filter((d) =>
          breakfastDays(next.arrival, next.departure).includes(d),
        );
      return next;
    });
    roomEdit(i, { guests });
  }
  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <Link href="/" prefetch={false} className={styles.brand}>
          Northbridge Hotels<span>YOUR CITY, YOUR STAY</span>
        </Link>
        <a href="#reservations">Your group reservations</a>
      </header>
      <section className={styles.hero}>
        <span>STAY TOGETHER, BOOK WITH CONFIDENCE</span>
        <h1>A stay for everyone.</h1>
        <p>
          Choose your rooms, register each traveller and tailor breakfast to
          their stay.
        </p>
        <p>
          {c.city} · {c.checkIn} — {c.checkOut} · All prices in GBP, including
          taxes
        </p>
      </section>
      <main>
        <MarketPanel
          initialMarket={group.market}
          refreshSignal={marketSyncTick}
          onGroup={(g) => setGroup(g as GroupStateWithMarket)}
        />
        {error && (
          <p role="alert" className={styles.error}>
            {error}
          </p>
        )}
        {notice && (
          <p role="status" className={styles.notice}>
            {notice}
          </p>
        )}
        <fieldset disabled={busy} className={styles.editor}>
          <section className={styles.section}>
            <h2>01 / Choose your hotel</h2>
            <div className={styles.hotels}>
              {c.hotels.map((h) => (
                <button
                  type="button"
                  key={h.id}
                  aria-pressed={h.id === hotel.id}
                  onClick={() => edit({ hotelId: h.id, rooms: [] })}
                >
                  <h3>{h.name}</h3>
                  <p>{h.address}</p>
                  <p>{h.description}</p>
                </button>
              ))}
            </div>
          </section>
          <section className={styles.section}>
            <h2>02 / Rooms & policies</h2>
            <p>
              Rooms are charged for the full {c.checkIn}–{c.checkOut} stay, even
              when a guest arrives later. Guaranteed bed arrangements are listed
              below; unlisted accessibility features are not guaranteed.
            </p>
            <div className={styles.offers}>
              {hotel.rooms.map((r) => {
                const reserved = group.orders
                  .filter(
                    (o) =>
                      o.status === "confirmed" &&
                      o.quote.hotelId === hotel.id &&
                      o.quote.checkIn < c.checkOut &&
                      c.checkIn < o.quote.checkOut,
                  )
                  .flatMap((o) => o.quote.lines)
                  .filter((l) => l.roomId === r.id).length;
                const remaining =
                  r.inventory -
                  reserved -
                  draft.rooms.filter((x) => x.roomId === r.id).length;
                return (
                  <article key={r.id} className={styles.card}>
                    <h3>{r.name}</h3>
                    <p>
                      {r.beds
                        .map(
                          (b) =>
                            `${b.count} ${b.type} bed${b.count > 1 ? "s" : ""} (${b.capacity} person${b.capacity > 1 ? "s" : ""} each)`,
                        )
                        .join(" + ")}
                    </p>
                    <ul>
                      {r.features.map((f) => (
                        <li key={f}>{f}</li>
                      ))}
                    </ul>
                    <p>
                      Step-free route:{" "}
                      {r.stepFree ? "guaranteed" : "not guaranteed"} · Walk-in
                      shower: {r.walkInShower ? "guaranteed" : "not guaranteed"}
                    </p>
                    <p>Room: {policy(r.refundableUntil)}</p>
                    <p>Breakfast: {policy(r.breakfastRefundableUntil)}</p>
                    <p>
                      Mandatory fee: {money(r.mandatoryFee)} ·{" "}
                      {policy(r.feeRefundableUntil)}
                    </p>
                    {r.extraBed && (
                      <p>
                        Extra bed: {money(r.extraBed.price)} / stay · ages{" "}
                        {r.extraBed.minAge}–{r.extraBed.maxAge} ·{" "}
                        {r.extraBed.guaranteed
                          ? "guaranteed when selected"
                          : "request only"}{" "}
                        · {policy(r.extraBed.refundableUntil)}
                      </p>
                    )}
                    <strong>{money(r.stayPrice)} / room stay</strong>
                    <p>
                      {Math.max(0, remaining)} remaining · Up to {r.maxGuests}{" "}
                      {r.maxGuests === 1 ? "guest" : "guests"}
                    </p>
                    <button
                      disabled={remaining <= 0 || draft.rooms.length >= 10}
                      onClick={() =>
                        edit({
                          ...draft,
                          rooms: [
                            ...draft.rooms,
                            {
                              roomId: r.id,
                              guests: [guest()],
                              discountId: "",
                              extraBed: false,
                            },
                          ],
                        })
                      }
                    >
                      Add {r.name}
                    </button>
                  </article>
                );
              })}
            </div>
          </section>
          <section className={styles.section}>
            <h2>03 / Your travellers</h2>
            <p>
              Breakfast per morning: adult {money(c.breakfast.adult)}, child
              under {c.breakfast.childUnder} {money(c.breakfast.child)}. Select
              only the dates you need.
            </p>
            {!draft.rooms.length && <p>Select a room above to begin.</p>}
            {draft.rooms.map((selected, i) => {
              const offer = hotel.rooms.find((r) => r.id === selected.roomId)!;
              if (!offer) return null;
              return (
                <article key={i} className={styles.room}>
                  <div className={styles.row}>
                    <h3>
                      Room {i + 1} · {offer.name}
                    </h3>
                    <button
                      onClick={() =>
                        edit({
                          ...draft,
                          rooms: draft.rooms.filter((_, j) => j !== i),
                        })
                      }
                    >
                      Remove room {i + 1}
                    </button>
                  </div>
                  <label>
                    Room {i + 1} discount
                    <select
                      value={selected.discountId}
                      onChange={(e) =>
                        roomEdit(i, { discountId: e.target.value })
                      }
                    >
                      <option value="">Standard price</option>
                      {hotel.discounts
                        .filter((d) => d.roomIds.includes(offer.id))
                        .map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.label}
                          </option>
                        ))}
                    </select>
                  </label>
                  {selected.discountId && (
                    <p>
                      {
                        hotel.discounts.find(
                          (d) => d.id === selected.discountId,
                        )?.terms
                      }
                    </p>
                  )}
                  {offer.extraBed && (
                    <label>
                      <input
                        type="checkbox"
                        checked={selected.extraBed}
                        onChange={(e) =>
                          roomEdit(i, { extraBed: e.target.checked })
                        }
                      />{" "}
                      Add separate extra bed for room {i + 1} ·{" "}
                      {money(offer.extraBed.price)}
                    </label>
                  )}
                  {selected.guests.map((g, j) => (
                    <fieldset className={styles.guest} key={j}>
                      <legend>
                        Room {i + 1} · Guest {j + 1}
                      </legend>
                      <div className={styles.fields}>
                        <label>
                          Full name
                          <input
                            aria-label={`Room ${i + 1} guest ${j + 1} full name`}
                            value={g.name}
                            onChange={(e) =>
                              guestEdit(i, j, { name: e.target.value })
                            }
                          />
                        </label>
                        <label>
                          Date of birth
                          <input
                            aria-label={`Room ${i + 1} guest ${j + 1} date of birth`}
                            type="date"
                            value={g.birthDate}
                            onBlur={(e) =>
                              guestEdit(i, j, { birthDate: e.target.value })
                            }
                            onChange={(e) =>
                              guestEdit(i, j, { birthDate: e.target.value })
                            }
                          />
                        </label>
                        <label>
                          Arrival
                          <input
                            aria-label={`Room ${i + 1} guest ${j + 1} arrival`}
                            type="date"
                            min={c.checkIn}
                            max={c.checkOut}
                            value={g.arrival}
                            onBlur={(e) =>
                              guestEdit(i, j, { arrival: e.target.value })
                            }
                            onChange={(e) =>
                              guestEdit(i, j, { arrival: e.target.value })
                            }
                          />
                        </label>
                        <label>
                          Departure
                          <input
                            aria-label={`Room ${i + 1} guest ${j + 1} departure`}
                            type="date"
                            min={c.checkIn}
                            max={c.checkOut}
                            value={g.departure}
                            onBlur={(e) =>
                              guestEdit(i, j, { departure: e.target.value })
                            }
                            onChange={(e) =>
                              guestEdit(i, j, { departure: e.target.value })
                            }
                          />
                        </label>
                      </div>
                      <div className={styles.breakfast}>
                        Breakfast:{" "}
                        {breakfastDays(g.arrival, g.departure).map((d) => (
                          <label key={d}>
                            <input
                              type="checkbox"
                              aria-label={`Room ${i + 1} guest ${j + 1} breakfast ${d}`}
                              checked={g.breakfastDates.includes(d)}
                              onChange={(e) =>
                                guestEdit(i, j, {
                                  breakfastDates: e.target.checked
                                    ? [...g.breakfastDates, d].sort()
                                    : g.breakfastDates.filter((x) => x !== d),
                                })
                              }
                            />
                            {d}
                          </label>
                        ))}
                      </div>
                      <details>
                        <summary>Veteran eligibility (optional)</summary>
                        <p>
                          Self-declared supporting reference, not independent
                          verification. Credential must remain valid through
                          departure.
                        </p>
                        <label>
                          Credential reference
                          <input
                            aria-label={`Room ${i + 1} guest ${j + 1} credential reference`}
                            value={g.credential?.reference || ""}
                            onChange={(e) =>
                              guestEdit(i, j, {
                                credential: e.target.value
                                  ? {
                                      type: "veteran",
                                      reference: e.target.value,
                                      validUntil:
                                        g.credential?.validUntil || c.checkOut,
                                    }
                                  : undefined,
                              })
                            }
                          />
                        </label>
                        {g.credential && (
                          <label>
                            Valid through
                            <input
                              aria-label={`Room ${i + 1} guest ${j + 1} credential expiry`}
                              type="date"
                              value={g.credential.validUntil}
                              onBlur={(e) =>
                                guestEdit(i, j, {
                                  credential: {
                                    ...g.credential!,
                                    validUntil: e.target.value,
                                  },
                                })
                              }
                              onChange={(e) =>
                                guestEdit(i, j, {
                                  credential: {
                                    ...g.credential!,
                                    validUntil: e.target.value,
                                  },
                                })
                              }
                            />
                          </label>
                        )}
                      </details>
                      {selected.guests.length > 1 && (
                        <button
                          onClick={() =>
                            roomEdit(i, {
                              guests: selected.guests.filter((_, k) => k !== j),
                            })
                          }
                        >
                          Remove guest {j + 1} from room {i + 1}
                        </button>
                      )}
                    </fieldset>
                  ))}
                  <button
                    disabled={selected.guests.length >= offer.maxGuests}
                    onClick={() =>
                      roomEdit(i, { guests: [...selected.guests, guest()] })
                    }
                  >
                    Add guest to room {i + 1}
                  </button>
                </article>
              );
            })}
            <div className={styles.reviewRow}>
              <button
                className={styles.primary}
                disabled={!draft.rooms.length}
                onClick={() => void act("quote")}
              >
                Review total & cancellation terms
              </button>
              {group.market?.phase === "ready" && (
                <p className={styles.readyHint}>
                  Start your booking session above when you are ready to request
                  a live quote.
                </p>
              )}
            </div>
          </section>
        </fieldset>
        {quote && (
          <section className={styles.review}>
            <h2>Review your reservation · {quote.hotelName}</h2>
            {quote.lines.map((l, i) => (
              <div key={i}>
                <h3>
                  {l.name} · {l.guests.map((g) => g.name).join(", ")}
                </h3>
                {l.guests.map((g) => (
                  <p key={g.name}>
                    {g.name}: {g.arrival} — {g.departure} · Breakfast:{" "}
                    {g.breakfastDates.join(", ") || "none"}
                  </p>
                ))}
                <p>
                  Room {money(l.base)} − discount {money(l.discount)} (
                  {l.discountId || "none"})
                </p>
                {l.charges.map((x) => (
                  <p key={x.kind}>
                    {x.kind}: {money(x.amount)} · {policy(x.refundableUntil)}
                  </p>
                ))}
                <p>Room total: {money(l.total)}</p>
              </div>
            ))}
            <h2>Total {money(quote.total)}</h2>
            <button
              className={styles.primary}
              disabled={busy}
              onClick={() => void act("confirm")}
            >
              Confirm reservation
            </button>
          </section>
        )}
        <section id="reservations" className={styles.section}>
          <h2>Your group reservations</h2>
          {!group.orders.length && <p>No reservations yet.</p>}
          {[...group.orders].reverse().map((o) => (
            <article key={o.id} className={styles.card}>
              <h3>
                {o.quote.hotelName} · {o.status}
              </h3>
              <p>Confirmation {o.id}</p>
              <AmendBooking order={o} market={group.market} />
              <p>
                {o.quote.checkIn} — {o.quote.checkOut} · {money(o.quote.total)}
              </p>
              {o.quote.lines.map((l, i) => (
                <details key={i}>
                  <summary>
                    {l.name} · {l.guests.map((g) => g.name).join(", ")} ·{" "}
                    {money(l.total)}
                  </summary>
                  {l.guests.map((g) => (
                    <p key={g.name}>
                      {g.name} · {g.arrival} — {g.departure} · Breakfast{" "}
                      {g.breakfastDates.join(", ") || "none"}
                    </p>
                  ))}
                  {l.charges.map((x) => (
                    <p key={x.kind}>
                      {x.kind} {money(x.amount)} · {policy(x.refundableUntil)}
                    </p>
                  ))}
                </details>
              ))}
              {o.cancellation ? (
                <p>
                  Refund {money(o.cancellation.refunded)} · Retained{" "}
                  {money(o.cancellation.retained)}
                </p>
              ) : group.market?.groupCredit ? (
                <p>Review cancellation and group-credit effects in the coordination panel above.</p>
              ) : (
                <button
                  disabled={busy}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Cancel this reservation under its saved refund terms?",
                      )
                    )
                      void act("cancel", o.id);
                  }}
                >
                  Cancel {o.id}
                </button>
              )}
            </article>
          ))}
        </section>
      </main>
      <footer>
        Northbridge Hotels · Direct group reservations · All prices include
        taxes
      </footer>
    </div>
  );
}
