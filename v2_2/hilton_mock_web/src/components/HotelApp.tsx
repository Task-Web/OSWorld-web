"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AmenityIcon, HotelIcon } from "./HotelIcon";
import {
  defaultHotel,
  HotelState,
  ImageAsset,
  Occupancy,
  Rate,
  Room,
  nights,
  total,
} from "@/lib/hotel";

const NAV = [
  ["home", "Home"],
  ["rooms", "Rooms"],
  ["hotel-info", "Hotel Info"],
  ["offers", "Offers"],
  ["gallery", "Gallery"],
  ["hotel-location", "Location"],
  ["dining", "Dining"],
];
import {
  roomQuote,
  quote,
  availability,
  addonTotal,
  cancellationRefund,
} from "@/lib/hotel-commerce";
const countLabel = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`;
const fmtDate = (d: string) =>
  new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
const imgMatch = (images: ImageAsset[], term: string) =>
  images.find((i) => i.alt.toLowerCase().includes(term.toLowerCase())) ||
  images[0];
function Photo({
  image,
  className = "",
  onClick,
}: {
  image?: ImageAsset;
  className?: string;
  onClick?: () => void;
}) {
  return image?.src ? (
    <img
      className={className}
      src={image.src}
      alt={image.alt}
      onClick={onClick}
    />
  ) : (
    <div className={"photo-placeholder " + className}>Hotel photography</div>
  );
}
function Modal({
  title,
  children,
  footer,
  close,
  wide = false,
}: {
  title: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  close: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el && !el.open) {
      el.showModal();
    }
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = before;
      if (el?.open && typeof el.close === "function") {
        el.close();
      }
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={wide ? "modal wide" : "modal"}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <header>
        <h2>{title}</h2>
        <button
          type="button"
          className="icon"
          aria-label="Close modal"
          onClick={close}
        >
          ×
        </button>
      </header>
      <div className="modal-body">{children}</div>
      {footer && <div className="modal-footer">{footer}</div>}
    </dialog>
  );
}
function Check({
  label,
  checked,
  onChange,
  disabled = false,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>{label}</span>
    </label>
  );
}
function Calendar({
  arrival,
  departure,
  onChange,
}: {
  arrival: string;
  departure: string;
  onChange: (a: string, d: string) => void;
}) {
  const [month, setMonth] = useState(new Date(arrival + "T12:00:00Z"));
  const [start, setStart] = useState(arrival);
  const [end, setEnd] = useState(departure);
  const [target, setTarget] = useState<"arrival" | "departure">("arrival");
  function pick(d: string) {
    if (target === "arrival") {
      setStart(d);
      setEnd("");
      setTarget("departure");
    } else if (d > start) {
      setEnd(d);
      setTarget("arrival");
    }
  }
  return (
    <>
      <div className="calendar-nav">
        <button
          className="icon"
          aria-label="Previous month"
          onClick={() =>
            setMonth(
              new Date(
                Date.UTC(month.getUTCFullYear(), month.getUTCMonth() - 1, 1),
              ),
            )
          }
        >
          ‹
        </button>
        <span>
          Select your {target === "arrival" ? "check-in" : "check-out"} date
        </span>
        <button
          className="icon"
          aria-label="Next month"
          onClick={() =>
            setMonth(
              new Date(
                Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + 1, 1),
              ),
            )
          }
        >
          ›
        </button>
      </div>
      <div className="calendars">
        {[0, 1].map((offset) => {
          const m = new Date(
            Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + offset, 1),
          );
          const max = new Date(
            Date.UTC(m.getUTCFullYear(), m.getUTCMonth() + 1, 0),
          ).getUTCDate();
          return (
            <section key={offset}>
              <h3>
                {m.toLocaleDateString("en-GB", {
                  month: "long",
                  year: "numeric",
                  timeZone: "UTC",
                })}
              </h3>
              <div className="calendar-grid">
                {"SMTWTFS".split("").map((x, i) => (
                  <span key={"d" + i}>{x}</span>
                ))}
                {Array.from({ length: m.getUTCDay() }, (_, i) => (
                  <span key={"e" + i} />
                ))}
                {Array.from({ length: max }, (_, i) => {
                  const d = `${m.getUTCFullYear()}-${String(m.getUTCMonth() + 1).padStart(2, "0")}-${String(i + 1).padStart(2, "0")}`;
                  return (
                    <button
                      className={
                        d === start || d === end
                          ? "selected"
                          : d > start && d < end
                            ? "range"
                            : ""
                      }
                      key={d}
                      aria-label={"Choose " + d}
                      onClick={() => pick(d)}
                    >
                      {i + 1}
                    </button>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
      <div className="date-fields">
        <label>
          Check-in
          <input
            type="date"
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
        </label>
        <label>
          Check-out
          <input
            type="date"
            value={end}
            min={start}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
      </div>
      <button
        className="primary"
        disabled={!start || end <= start}
        onClick={() => onChange(start, end)}
      >
        Done
      </button>
    </>
  );
}

export default function HotelApp({ page: initialPage }: { page: string }) {
  const [hotel, setHotel] = useState<HotelState>(defaultHotel([]));
  const [ready, setReady] = useState(false);
  const [page, setPage] = useState(initialPage);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [modal, setModal] = useState("");
  const [room, setRoom] = useState<Room>();
  const [rate, setRate] = useState<Rate>();
  const [slide, setSlide] = useState(0);
  const [galleryTab, setGalleryTab] = useState("All");
  const [roomTab, setRoomTab] = useState("All");
  const [policy, setPolicy] = useState("Fees and charges");
  const [guests, setGuests] = useState<Occupancy[]>(hotel.session.occupancy);
  const [special, setSpecial] = useState<string[]>([]);
  const [promotion, setPromotion] = useState("");
  const [groupCode, setGroupCode] = useState("");
  const [corporateCode, setCorporateCode] = useState("");
  const [rateMember, setRateMember] = useState(false);
  const [compare, setCompare] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const [offerFilter, setOfferFilter] = useState("All");
  const [more, setMore] = useState(false);
  const [notice, setNotice] = useState("");
  const [cancelId, setCancelId] = useState("");
  const [editIndex, setEditIndex] = useState<number | null>(null);
  const queue = useRef(Promise.resolve());
  const stateRef = useRef(hotel);
  const requestId = useRef("");
  const submittingRef = useRef(false);
  const [submitting, setSubmitting] = useState(false);
  const s = hotel.session,
    c = hotel.catalog;
  const SPECIAL = c.discounts
    .filter((d) => d.requires === "declaration")
    .map((d) => d.label);
  const OFFER_IMAGE_TERMS: Record<string, string> = {
    senior: "Executive lounge",
    military: "King Deluxe",
    aaa: "fireside lounge",
    spring: "Junior Suite",
  };
  const OFFERS = c.discounts.map((d) => [
    d.label,
    "Discount",
    d.terms,
    OFFER_IMAGE_TERMS[d.id] || "lobby",
  ]);
  const priced = quote(hotel);
  const average = (r: Room, rate: Rate, member = false) =>
    roomQuote(hotel, r, rate, member).total / nights(s);
  useEffect(() => {
    document.title = c.name + " | " + c.brand;
  }, [c.name, c.brand]);
  useEffect(() => {
    const u = new URL(location.href);
    const cookie = u.searchParams.get("cookie");
    fetch(
      "/api/hotel" + (cookie ? "?cookie=" + encodeURIComponent(cookie) : ""),
      { credentials: "include" },
    )
      .then((r) => r.json())
      .then((data) => {
        if (!data.hotel) throw Error(data.error || "Unable to load hotel");
        setHotel(data.hotel);
        stateRef.current = data.hotel;
        setReady(true);
        if (cookie) {
          u.searchParams.delete("cookie");
          history.replaceState({}, "", u.pathname + u.search);
        }
      })
      .catch((e) => setError(e.message));
    const pop = () => setPage(location.pathname.slice(1) || "home");
    addEventListener("popstate", pop);
    return () => removeEventListener("popstate", pop);
  }, []);
  async function action(action: string, payload: Record<string, unknown> = {}) {
    let result: HotelState | undefined;
    const next = queue.current.then(async () => {
      setBusy(true);
      setError("");
      try {
        const r = await fetch("/api/hotel", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action, payload }),
        });
        const data = await r.json();
        if (!r.ok) throw Error(data.error || "Unable to save");
        result = data.hotel;
        stateRef.current = data.hotel;
        setHotel(data.hotel);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Unable to save");
      } finally {
        setBusy(false);
      }
    });
    queue.current = next;
    await next;
    return result;
  }
  function show(p: string) {
    setPage(p);
    history.pushState({}, "", p === "home" ? "/" : "/" + p);
    setModal("");
    setError("");
    window.scrollTo(0, 0);
  }
  async function nav(p: string) {
    if (await action("navigate", { page: p })) show(p);
  }
  function open(name: string) {
    setModal(name);
    setMore(false);
    if (name === "guests") setGuests(structuredClone(s.occupancy));
    if (name === "special") {
      setSpecial([...s.special]);
      setPromotion(s.promotion);
      setGroupCode(s.groupCode);
      setCorporateCode(s.corporateCode);
    }
  }
  const money = (p: number, decimals = false) =>
    new Intl.NumberFormat("en-GB", {
      style: "currency",
      currency: s.currency,
      minimumFractionDigits: decimals ? 2 : 0,
      maximumFractionDigits: decimals ? 2 : 0,
    }).format((p / 100) * c.exchangeRates[s.currency]);
  const currentIndex = Math.min(
    s.selections.filter((x) => x.rateId).length,
    s.occupancy.length - 1,
  );
  const selectedRoom = c.rooms.find(
    (r) => r.id === s.selections.at(-1)?.roomId,
  );
  const booking = page.startsWith("book/");
  const step =
    ["book/rooms", "book/rates", "book/customize", "book/payment"].indexOf(
      page,
    ) + 1;
  async function chooseRoom(r: Room, confirmed = false) {
    if (r.category === "Accessible" && !confirmed) {
      setRoom(r);
      open("accessible-warning");
      return;
    }
    const updated = await action("room", {
      roomId: r.id,
      index: booking ? (editIndex ?? currentIndex) : 0,
    });
    if (updated) {
      setEditIndex(null);
      show(updated.session.page);
    }
  }
  async function chooseRate(r: Rate, member = false) {
    const updated = await action("rate", { rateId: r.id, member });
    if (updated) show(updated.session.page);
  }
  function roomCard(r: Room) {
    const stock = availability(hotel, r);
    const from = stock
      ? Math.min(...c.rates.map((rate) => average(r, rate)))
      : null;
    return (
      <article className="room-card" key={r.id}>
        <Photo image={r.image} />
        <div className="room-content">
          <h3>{r.name}</h3>
          <button
            className="link"
            onClick={() => {
              setRoom(r);
              open("room");
            }}
          >
            View room details
          </button>
          <ul className="highlights">
            <li>Sleeps {r.sleeps}</li>
            {r.features.map((feature, index) => <li key={index}>{feature}</li>)}
          </ul>
          <button
            className="primary"
            disabled={busy || !stock}
            onClick={() => chooseRoom(r)}
          >
            {stock
              ? (booking ? "Book" : "Explore Rates") +
                " From " +
                money(from!, true)
              : "Sold out for these dates"}
          </button>
          <p className="muted">{countLabel(stock, "room")} available for the full stay</p>
          {comparing && (
            <Check
              label={"Compare " + r.name}
              checked={compare.includes(r.id)}
              disabled={compare.length >= 2 && !compare.includes(r.id)}
              onChange={(v) =>
                setCompare(
                  v ? [...compare, r.id] : compare.filter((id) => id !== r.id),
                )
              }
            />
          )}
        </div>
      </article>
    );
  }
  const Currency = () => (
    <label className="currency">
      Select currency
      <select
        value={s.currency}
        onChange={(e) => void action("currency", { currency: e.target.value })}
      >
        <option value="GBP">GBP - British Pound</option>
        <option value="USD">USD - US Dollar</option>
        <option value="EUR">EUR - Euro</option>
      </select>
    </label>
  );
  const Summary = () => (
    <aside className="summary">
      <Photo image={imgMatch(c.images, "lobby")} />
      <h3>{c.name}</h3>
      <p>{c.address}</p>
      <button className="link" onClick={() => open("hotel-details")}>
        Hotel details
      </button>
      <section>
        <h2>Reservation summary</h2>
        <small>*Average price per night</small>
        {s.selections.map((x, i) => {
          const r = c.rooms.find((r) => r.id === x.roomId),
            rate = c.rates.find((r) => r.id === x.rateId);
          return (
            <div className="summary-room" key={i}>
              <strong>
                Room {i + 1} · {r?.name}
              </strong>
              <p>{rate?.name || "Select a rate"}</p>
              <p>
                {countLabel(nights(s), "night")}{" "}
                {r && rate && "× " + money(average(r, rate, x.member), true)}
              </p>
              <button
                className="link"
                onClick={() => {
                  setEditIndex(i);
                  void nav("book/rooms");
                }}
              >
                Change room
              </button>
            </div>
          );
        })}
        <div className="line">
          <span>Total room charges</span>
          <strong>
            {money(
              priced.rooms.reduce((n, r) => n + r.total, 0),
              true,
            )}
          </strong>
        </div>
        <div className="line">
          <span>Total add-ons</span>
          <span>
            {money(
              priced.addons.reduce((n, a) => n + a.amount, 0),
              true,
            )}
          </span>
        </div>
        <div className="line">
          <span>Taxes and charges</span>
          <span>Included</span>
        </div>
        <div className="line grand">
          <strong>Total for stay</strong>
          <strong>{money(total(hotel), true)}</strong>
        </div>
      </section>
    </aside>
  );
  const policyText = c.policies;
  const chatLauncher = (
    <button
      className="chat-launcher"
      aria-label="Chat with us"
      onClick={() => open("chat")}
    >
      <HotelIcon name="chat" size={22} />
    </button>
  );

  return (
    <>
      <header className="site-header">
        <div className="utility">
          <button
            type="button"
            className="icon"
            aria-label="Open menu"
            onClick={() => open("menu")}
          >
            ☰
          </button>
          <div className="utility-actions">
            <Link className="text-button" href="/group-stays" prefetch={false}>
              Group stays
            </Link>
            <button
              type="button"
              className="text-button"
              onClick={() => open("language")}
            >
              Language: English <span aria-hidden="true">⌄</span>
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => nav("stays")}
            >
              Your Stays <HotelIcon name="suitcase" size={17} />
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => open("join")}
            >
              Join
            </button>
            <span aria-hidden="true">|</span>
            <button
              type="button"
              className="text-button"
              onClick={() => open("signin")}
            >
              Sign In <HotelIcon name="user" size={17} />
            </button>
          </div>
        </div>
        <div className={"brand-row " + (booking ? "compact" : "")}>
          <button className="brand" onClick={() => nav("home")}>
            {c.brand}
            <span>YOUR CITY, YOUR STAY</span>
          </button>
          {!booking && (
            <nav aria-label="Hotel navigation">
              {NAV.map(([id, label]) => (
                <a
                  className={page === id ? "active" : ""}
                  key={id}
                  href={id === "home" ? "/" : "/" + id}
                  onClick={(e) => {
                    e.preventDefault();
                    void nav(id);
                  }}
                >
                  {label}
                </a>
              ))}
            </nav>
          )}
        </div>
      </header>
      <div className="stay-bar">
        {booking ? (
          <div className="stay-label">
            <strong>Your stay</strong>
            <span>♧　{c.name}</span>
            <span>
              ▦　{fmtDate(s.arrival)} – {fmtDate(s.departure)} ({countLabel(nights(s), "night")})
            </span>
            <span>
              ♙　{s.occupancy.length} room{s.occupancy.length > 1 ? "s" : ""}
            </span>
            <button className="link" onClick={() => open("dates")}>
              Edit stay
            </button>
          </div>
        ) : (
          <>
            <div>
              <h1>{c.name}</h1>
              <button
                className="link address"
                onClick={() => nav("hotel-location")}
              >
                {c.address} ↗
              </button>
            </div>
            <div className="stay-controls">
              <button
                className="dates-button"
                aria-label="Change dates"
                onClick={() => open("dates")}
              >
                {[s.arrival, s.departure].map((d) => (
                  <span key={d}>
                    <b>{d.slice(-2)}</b>
                    <small>
                      {new Date(d + "T12:00Z")
                        .toLocaleDateString("en-GB", {
                          month: "short",
                          timeZone: "UTC",
                        })
                        .toUpperCase()}
                      <br />
                      {new Date(d + "T12:00Z")
                        .toLocaleDateString("en-GB", {
                          weekday: "short",
                          timeZone: "UTC",
                        })
                        .toUpperCase()}
                    </small>
                  </span>
                ))}
              </button>
              <button onClick={() => open("guests")}>
                {s.occupancy.length} room{s.occupancy.length > 1 ? "s" : ""},{" "}
                {countLabel(s.occupancy.reduce((n, r) => n + r.adults + r.children, 0), "guest")}
              </button>
              <button onClick={() => open("special")}>Special rates</button>
              <button
                className="primary"
                disabled={!ready || busy}
                onClick={() => nav("book/rooms")}
              >
                Check prices
              </button>
            </div>
          </>
        )}
      </div>
      {error && (
        <div role="alert" className="error">
          {error}
          <button className="link" onClick={() => setError("")}>
            Dismiss
          </button>
        </div>
      )}
      {!ready && (
        <p role="status" className="loading">
          Loading hotel…
        </p>
      )}
      {page === "home" && (
        <>
          <div className="promo">
            Explore more with {c.loyaltyName}{" "}
            <button onClick={() => nav("offers")}>View Offer Details</button>
          </div>
          <div className="hero">
            <Photo
              className="hero-side"
              image={
                c.images[
                  (slide + c.images.length - 1) % Math.max(c.images.length, 1)
                ]
              }
            />
            <Photo
              className="hero-main"
              image={c.images[slide % Math.max(c.images.length, 1)]}
            />
            <Photo
              className="hero-side"
              image={c.images[(slide + 1) % Math.max(c.images.length, 1)]}
            />
            <button
              type="button"
              className="hero-prev"
              aria-label="Previous slide"
              onClick={() => {
                if (c.images.length)
                  setSlide((slide + c.images.length - 1) % c.images.length);
              }}
            >
              ‹
            </button>
            <button
              type="button"
              className="hero-next"
              aria-label="Next slide"
              onClick={() => {
                if (c.images.length) setSlide((slide + 1) % c.images.length);
              }}
            >
              ›
            </button>
            <button
              type="button"
              className="gallery-counter"
              onClick={() => nav("gallery")}
            >
              <span aria-hidden="true">▧</span> View gallery{" "}
              {c.images.length ? slide + 1 : 0} / {c.images.length}
            </button>
          </div>
          <main className="property-main">
            <div className="contact-row">
              <span>
                ●●●●◐　4.1　
                <button className="link" onClick={() => open("reviews")}>
                  Read Reviews
                </button>
              </span>
              <span>
                Call　
                <button className="link" onClick={() => open("contact")}>
                  {c.content.phone}
                </button>
              </span>
              <span>
                Check-in {c.content.checkIn} → Check-out {c.content.checkOut}
              </span>
            </div>
            <div className="intro">
              <h2>{c.content.headline}</h2>
              <p>{c.content.introduction}</p>
            </div>
            <h2>Our amenities</h2>
            <div className="amenities">
              {c.amenities.map((a) => (
                <span key={a}>
                  <AmenityIcon label={a} />
                  {a}
                </span>
              ))}
            </div>
            <button className="outline" onClick={() => nav("hotel-info")}>
              All Amenities
            </button>
            <section className="benefits">
              <h2>{c.loyaltyName} member benefits</h2>
              <div className="amenities">
                {c.content.benefits.map((a) => (
                  <span key={a}>✓　{a}</span>
                ))}
              </div>
            </section>
            <h2>Hotel policies</h2>
            <div className="tabs">
              {Object.keys(policyText).map((t) => (
                <button
                  key={t}
                  className={policy === t ? "active" : ""}
                  onClick={() => setPolicy(t)}
                >
                  {t}
                </button>
              ))}
            </div>
            <p className="policy-body">
              {policyText[policy] ?? Object.values(policyText)[0]}
            </p>
            <button className="link" onClick={() => nav("hotel-info")}>
              All Policies
            </button>
            <section className="feature">
              <Photo image={imgMatch(c.images, "bar")} />
              <div>
                <h2>Dining and drinks</h2>
                <p>
                  {c.content.diningIntroduction}
                </p>
                <button className="primary" onClick={() => nav("dining")}>
                  Explore Dining
                </button>
              </div>
            </section>
            <section className="feature reverse">
              <Photo
                image={
                  c.images.find((i) => /meeting|group/i.test(i.alt)) ||
                  imgMatch(c.images, "Junior")
                }
              />
              <div>
                <h2>Gather your group</h2>
                <p>
                  Bring everyone together in Edinburgh. Explore room blocks,
                  meeting spaces and event options.
                </p>
                <button className="outline" onClick={() => open("groups")}>
                  Plan a group stay
                </button>
              </div>
            </section>
            <h2>Frequently asked questions</h2>
            {[
              "What is the cancellation policy?",
              "Are accessible rooms available?",
              "Is breakfast included?",
              "What time is check-in?",
            ].map((q, i) => (
              <details key={q}>
                <summary>{q}</summary>
                <p>
                  {
                    [
                      "Cancellation depends on the rate you choose. Read the rate details before booking.",
                      "Accessible rooms have their own room descriptions and features.",
                      c.rates.some(r => r.breakfast) ? "Breakfast is included only in rates marked Breakfast Included." : "The published rates do not include breakfast.",
                      "Check-in begins at " + c.content.checkIn + " and check-out is at " + c.content.checkOut + ".",
                    ][i]
                  }
                </p>
              </details>
            ))}
          </main>
        </>
      )}
      {(page === "rooms" || page === "book/rooms") && (
        <main className="property-main">
          <div className="heading-row">
            <div>
              {booking && (
                <p>
                  Step 1 of 4 · Room {(editIndex ?? currentIndex) + 1} of{" "}
                  {s.occupancy.length}
                </p>
              )}
              <h2 className={booking ? "step-heading" : ""}>
                {booking ? "Select a Room" : "Rooms and suites"}
              </h2>
            </div>
          </div>
          <p>
            Your stay includes　{c.amenities.slice(0,3).join(" · ")}
          </p>
          {!booking ? (
            <div className="tabs">
              {["All", ...new Set(c.rooms.map((r) => r.category))].map((t) => (
                <button
                  className={roomTab === t ? "active" : ""}
                  key={t}
                  onClick={() => {
                    setRoomTab(t);
                    void action("filters", {
                      filters: t === "All" ? [] : [t],
                    });
                  }}
                >
                  {t}
                </button>
              ))}
            </div>
          ) : (
            <div className="filter-row">
              <button onClick={() => open("room-filters")}>
                ☷ Room Filters
              </button>
              <button onClick={() => open("special")}>Special rates</button>
              <Check
                label="Compare 2 rooms"
                checked={comparing}
                onChange={(v) => {
                  setComparing(v);
                  setCompare([]);
                }}
              />
            </div>
          )}
          <div className="price-toolbar">
            <p>
              {countLabel(c.rooms.length, "room")} · Average price per night
              <br />
              <small>Prices include taxes</small>
            </p>
            <Currency />
          </div>
          <div className="room-grid">
            {c.rooms
              .filter(
                (r) =>
                  (roomTab === "All" || r.category === roomTab) &&
                  (!s.filters.length || s.filters.includes(r.category)),
              )
              .map(roomCard)}
          </div>
          {comparing && (
            <div className="compare-bar">
              {compare.length} of 2 rooms selected{" "}
              <button
                disabled={compare.length !== 2}
                className="primary"
                onClick={() => open("compare")}
              >
                Compare rooms
              </button>
              <button
                onClick={() => {
                  setComparing(false);
                  setCompare([]);
                }}
              >
                Stop comparing
              </button>
            </div>
          )}
        </main>
      )}
      {page === "hotel-info" && (
        <main className="property-main">
          <h2>Hotel information</h2>
          <p>Everything you need for your stay.</p>
          <h2>Our amenities</h2>
          <div className="info-grid amenity-cards">
            {c.amenities.map((item) => (
              <section key={item}>
                <AmenityIcon label={item} /> {item}
              </section>
            ))}
          </div>
          <button className="outline" onClick={() => open("accessibility")}>
            Accessible Features
          </button>
          <h2>For your stay</h2>
          <div className="info-grid">
            {Object.entries(c.policies).map(([title, body]) => (
              <section key={title}>
                <h3>{title}</h3>
                <p>{body}</p>
              </section>
            ))}
          </div>
          <h2>Our policies</h2>
          {["Cancellation", "Check-in/Check-out", "Payment"].map((t) => (
            <details key={t}>
              <summary>{t}</summary>
              <p>
                {t === "Cancellation"
                  ? "Cancellation deadlines depend on the selected rate. See the rate details for exact conditions."
                  : t === "Payment"
                    ? "Reservations are guaranteed at booking under the selected rate’s payment and cancellation terms."
                    : "Check-in " +
                      c.content.checkIn +
                      " · Check-out " +
                      c.content.checkOut +
                      ". Optional add-ons appear during booking."}
              </p>
            </details>
          ))}
        </main>
      )}
      {page === "gallery" && (
        <main className="property-main">
          <h2>Gallery</h2>
          <div className="tabs">
            {["All", "Hotel", "Rooms", "Dining", "Amenities"].map((x) => (
              <button
                className={galleryTab === x ? "active" : ""}
                key={x}
                onClick={() => setGalleryTab(x)}
              >
                {x}
              </button>
            ))}
          </div>
          <div className="gallery-grid">
            {c.images
              .filter(
                (i) =>
                  galleryTab === "All" ||
                  (galleryTab === "Rooms"
                    ? /room|bed|suite/i
                    : galleryTab === "Dining"
                      ? /bar|breakfast/i
                      : galleryTab === "Hotel"
                        ? /exterior|lobby/i
                        : /lounge|bathroom/i
                  ).test(i.alt),
              )
              .map((im, i) => (
                <button
                  key={im.src + i}
                  onClick={() => {
                    setSlide(c.images.indexOf(im));
                    open("gallery");
                  }}
                >
                  <Photo image={im} />
                  <span>{im.alt}</span>
                </button>
              ))}
          </div>
        </main>
      )}
      {page === "offers" && (
        <main className="property-main">
          <h2>Special Offers</h2>
          <div className="heading-row">
            <p>Explore offers for your next stay</p>
            <button onClick={() => open("offer-filters")}>
              ☷ Offer Filters {offerFilter !== "All" ? "(1)" : ""}
            </button>
          </div>
          <div className="offer-grid">
            {OFFERS.filter(
              (o) => offerFilter === "All" || o[1] === offerFilter,
            ).map(([name, tag, desc, image]) => (
              <article key={name}>
                <Photo image={imgMatch(c.images, image)} />
                <div>
                  <h3>{name}</h3>
                  <p>{desc}</p>
                  <span className="tag">{tag}</span>
                  <button
                    className="outline"
                    onClick={() => {
                      setNotice(name);
                      open("offer");
                    }}
                  >
                    View Details
                  </button>
                </div>
              </article>
            ))}
          </div>
        </main>
      )}
      {page === "dining" && (
        <main className="property-main">
          <section className="feature">
            <Photo
              image={
                c.images.find((i) => /restaurant|evening/i.test(i.alt)) ||
                imgMatch(c.images, "bar")
              }
            />
            <div>
              <h2>Dining and drinks</h2>
              <p>{c.content.diningIntroduction}</p>
            </div>
          </section>
          {c.content.dining.map(
            ({ name, imageTerm: term, hours, description }) => (
              <section className="feature" key={name}>
                <Photo image={imgMatch(c.images, term)} />
                <div>
                  <h2>{name}</h2>
                  <details>
                    <summary>Hours</summary>
                    <p>{hours}</p>
                  </details>
                  <p>{description}</p>
                  <button
                    className="outline"
                    onClick={() => {
                      setNotice(name);
                      open("dining");
                    }}
                  >
                    View dining details
                  </button>
                </div>
              </section>
            ),
          )}
        </main>
      )}
      {page === "hotel-location" && (
        <main className="property-main">
          <h2>Location and transportation</h2>
          <p>{c.content.location}</p>
          <section className="location-panel">
            <Photo
              image={
                c.images.find((i) =>
                  /lantern square|courtyard|edinburgh/i.test(i.alt),
                ) || imgMatch(c.images, "lobby")
              }
            />
            <div>
              <h3>{c.name}</h3>
              <p>{c.address}</p>
              <p>{c.content.location}</p>
              <button className="outline" onClick={() => open("directions")}>
                View directions
              </button>
            </div>
          </section>
          <div className="info-grid">
            {Object.entries(c.content.transport).map(([title, items]) => (
              <section key={title}>
                <h3>{title}</h3>
                {items.map((item) => (
                  <p key={item}>{item.replace(/\bEdinburgh airport\b/g, "Edinburgh Airport")}</p>
                ))}
              </section>
            ))}
          </div>
        </main>
      )}
      {["book/rates", "book/customize", "book/payment"].includes(page) && (
        <main className="booking-main">
          <div className="booking-content">
            <p>Step {step} of 4</p>
            <h2 className="step-heading">
              {step === 2
                ? "Select a Rate"
                : step === 3
                  ? "Customize Your Stay"
                  : "Payment and Guest Details"}
            </h2>
            <div className="progress-track">
              <span style={{ width: `${step * 25}%` }} />
            </div>
            {!selectedRoom ||
            (s.selections.some((x) => !x.rateId) && step > 2) ? (
              <div className="empty">
                <p>Choose your room and rate to continue.</p>
                <button className="primary" onClick={() => nav("book/rooms")}>
                  Select a Room
                </button>
              </div>
            ) : (
              <>
                {step === 2 && (
                  <>
                    <div className="price-toolbar">
                      <button onClick={() => open("special")}>
                        Special rates
                      </button>
                      <Currency />
                    </div>
                    <p>Prices shown are average per night. Taxes included.</p>
                    {s.special.length > 0 && (
                      <p className="notice">
                        Selected eligibility: {s.special.join(", ")}. Best
                        eligible discount applies per room; discounts do not
                        stack.
                      </p>
                    )}
                    {c.rates.map((r) => (
                      <article className="rate-card" key={r.id}>
                        <h3>{r.name}</h3>
                        <p>
                          {r.refundable
                            ? "Pay when you stay"
                            : "No cancellations. Pay now."}
                        </p>
                        <p>
                          {r.refundable
                            ? "Free cancellation before 00:00 UTC on " +
                              fmtDate(
                                new Date(
                                  Date.parse(s.arrival) -
                                    r.noticeDays * 86400000,
                                )
                                  .toISOString()
                                  .slice(0, 10),
                              ) +
                              ". "
                            : ""}
                          {r.breakfast
                            ? "Includes breakfast daily."
                            : "Room only."}
                        </p>
                        {[false, true].map((member) => (
                          <div
                            className={"rate-line " + (member ? "member" : "")}
                            key={String(member)}
                          >
                            <div>
                              <strong>
                                {
                                  roomQuote(hotel, selectedRoom!, r, member)
                                    .discount
                                }
                              </strong>
                              <strong className="price">
                                {money(average(selectedRoom!, r, member), true)}
                              </strong>
                            </div>
                            <button
                              className="link"
                              aria-label={
                                "Rate details for " +
                                r.name +
                                (member ? " Member" : "")
                              }
                              onClick={() => {
                                setRate(r);
                                setRateMember(member);
                                open("rate");
                              }}
                            >
                              Rate details
                            </button>
                            <button
                              className="primary"
                              aria-label={
                                "Select " + r.name + (member ? " Member" : "")
                              }
                              disabled={busy}
                              onClick={() => chooseRate(r, member)}
                            >
                              Select
                            </button>
                          </div>
                        ))}
                      </article>
                    ))}
                  </>
                )}
                {step === 3 && (
                  <>
                    <div className="heading-row">
                      <p>Add-on prices include taxes</p>
                      <button
                        className="link"
                        onClick={() => nav("book/payment")}
                      >
                        Skip to Payment →
                      </button>
                    </div>
                    <h3>Extra Time</h3>
                    {c.addons
                      .map((a) => [
                        a.id,
                        a.name,
                        a.description,
                        addonTotal(hotel, a),
                      ])
                      .map(([id, name, desc, cost]) => (
                        <div className="addon" key={id}>
                          <div>
                            <Check
                              label={String(name)}
                              checked={s.addons.includes(String(id))}
                              onChange={(v) =>
                                void action("customize", {
                                  addons: v
                                    ? [...s.addons, id]
                                    : s.addons.filter((x) => x !== id),
                                  comments: s.comments,
                                })
                              }
                            />
                            <p>{desc}</p>
                          </div>
                          <strong>{money(Number(cost), true)}</strong>
                        </div>
                      ))}
                    <h3>Special requests</h3>
                    <label>
                      Additional comments
                      <textarea
                        maxLength={130}
                        defaultValue={s.comments}
                        onBlur={(e) =>
                          void action("customize", {
                            addons: stateRef.current.session.addons,
                            comments: e.target.value,
                          })
                        }
                      />
                    </label>
                    <p>The hotel cannot guarantee additional requests.</p>
                    <button
                      className="primary"
                      onClick={() => nav("book/payment")}
                    >
                      Continue to Payment
                    </button>
                  </>
                )}
                {step === 4 && (
                  <>
                    <div className="line grand">
                      <h3>Total for stay</h3>
                      <strong>{money(total(hotel), true)}</strong>
                    </div>
                    <button className="link" onClick={() => open("price")}>
                      Show price details
                    </button>
                    <h3>Guarantee and cancellation policy</h3>
                    <p>
                      Review the conditions for each selected rate before
                      continuing.
                    </p>
                    {priced.rooms.map((r, i) => (
                      <p key={i}>
                        {r.roomName}:{" "}
                        {r.breakfast ? "Breakfast included." : "Room only."}{" "}
                        {r.freeCancellationBefore
                          ? "Free cancellation before " +
                            r.freeCancellationBefore +
                            "; then "
                          : ""}
                        {r.cancellationPenalty === "full"
                          ? "full room charge."
                          : "first-night charge."}
                      </p>
                    ))}
                    <form
                      onSubmit={async (e) => {
                        e.preventDefault();
                        if (submittingRef.current) return;
                        const guest = Object.fromEntries(
                          new FormData(e.currentTarget),
                        );
                        submittingRef.current = true;
                        setSubmitting(true);
                        try {
                          if (!requestId.current)
                            requestId.current = crypto.randomUUID();
                          await queue.current;
                          if (!(await action("guest", { guest }))) return;
                          const updated = await action("book", {
                            expectedTotal: total(stateRef.current),
                            requestId: requestId.current,
                          });
                          if (updated) {
                            requestId.current = "";
                            show("confirmation");
                          }
                        } finally {
                          submittingRef.current = false;
                          setSubmitting(false);
                        }
                      }}
                    >
                      <h3>Payment</h3>
                      <div className="notice">
                        Your corporate payment profile on file will be used to
                        guarantee this reservation.
                      </div>
                      <div className="form-grid">
                        <label>
                          Card number
                          <input
                            disabled
                            value="•••• •••• •••• 4242"
                            readOnly
                          />
                        </label>
                        <label>
                          Cardholder name
                          <input
                            disabled
                            value="NORTHBRIDGE ACCOUNT"
                            readOnly
                          />
                        </label>
                        <label>
                          Month
                          <select disabled defaultValue="12">
                            <option>12</option>
                          </select>
                        </label>
                        <label>
                          Year
                          <select disabled defaultValue="2030">
                            <option>2030</option>
                          </select>
                        </label>
                      </div>
                      <h3>Guest information</h3>
                      <p>
                        Enter the primary guest details for this reservation.
                      </p>
                      <div className="form-grid">
                        {[
                          ["firstName", "First name"],
                          ["lastName", "Last name"],
                          ["email", "Email"],
                          ["phone", "Phone"],
                          ["country", "Country/Region"],
                          ["address", "Address"],
                          ["address2", "Address 2 (Optional)"],
                          ["postal", "ZIP / Postal code"],
                          ["city", "City"],
                          ["state", "State / County"],
                        ].map(([key, label]) => (
                          <label key={key}>
                            {label}
                            <input
                              maxLength={160}
                              name={key}
                              type={key === "email" ? "email" : "text"}
                              required={[
                                "firstName",
                                "lastName",
                                "email",
                              ].includes(key)}
                              defaultValue={s.guest[key] || ""}
                              onBlur={(e) =>
                                void action("guest", {
                                  guest: { [key]: e.target.value },
                                })
                              }
                            />
                          </label>
                        ))}
                      </div>
                      <details>
                        <summary>Add guest names</summary>
                        <label>
                          Additional guests
                          <input
                            name="additional"
                            maxLength={160}
                            defaultValue={s.guest.additional || ""}
                            onBlur={(e) =>
                              void action("guest", {
                                guest: { additional: e.target.value },
                              })
                            }
                          />
                        </label>
                      </details>
                      <h3>Consent and privacy</h3>
                      <p>
                        By confirming, you agree to the rate conditions,
                        cancellation terms and Northbridge Hotels booking
                        policies.
                      </p>
                      <button
                        className="primary large"
                        disabled={submitting}
                        type="submit"
                      >
                        Book Reservation
                      </button>
                    </form>
                  </>
                )}
              </>
            )}
          </div>
          <Summary />
        </main>
      )}
      {(page === "confirmation" || (page === "stays" && ready)) && (
        <main className="property-main">
          <h2>
            {page === "confirmation" ? "Your stay is confirmed" : "Your Stays"}
          </h2>
          <p>
            Manage your upcoming reservations and review cancellation terms
            below.
          </p>
          {!hotel.bookings.length ? (
            <div className="empty stays-empty">
              <HotelIcon name="suitcase" size={32} />
              <h3>No individual stays booked yet</h3>
              <p>Your confirmation and cancellation terms will appear here after you book a room.</p>
              <div className="stay-links">
                <button className="primary" onClick={() => nav("book/rooms")}>
                  Find a Room
                </button>
                <Link href="/group-stays" prefetch={false}>View group stays</Link>
                <button className="link" onClick={() => open("signin")}>Sign In</button>
              </div>
            </div>
          ) : (
            hotel.bookings
              .slice()
              .reverse()
              .map((b) => (
                <article className="reservation" key={b.id}>
                  <Photo image={imgMatch(c.images, "lobby")} />
                  <div>
                    <span className="tag">{b.status}</span>
                    <h3>{c.name}</h3>
                    <p>
                      {fmtDate(b.arrival)} – {fmtDate(b.departure)}
                    </p>
                    <p>
                      {countLabel(b.selections.length, "room")} · {b.guest.firstName}{" "}
                      {b.guest.lastName}
                    </p>
                    <p>Confirmation: {b.id}</p>
                    <strong>{money(b.total, true)}</strong>
                    {b.status === "cancelled" && (
                      <p>Refund: {money(b.refund ?? 0, true)}</p>
                    )}
                    {b.quote.rooms.map((r, i) => (
                      <p key={i}>
                        {r.roomName} · {r.rateName} · {r.discount} ·{" "}
                        {r.breakfast ? "Breakfast included" : "Room only"}
                      </p>
                    ))}
                    <p>
                      {b.status === "confirmed" && (
                        <button
                          onClick={() => {
                            setCancelId(b.id);
                            open("cancel");
                          }}
                        >
                          Cancel reservation
                        </button>
                      )}
                    </p>
                  </div>
                </article>
              ))
          )}
          {page === "stays" && chatLauncher}
        </main>
      )}
      <footer>
        <h2>How can we help?</h2>
        <button className="link" onClick={() => open("help")}>
          Help Center
        </button>
        <div className="footer-links">
          {[
            "Northbridge Circle Discount Terms",
            "Global Privacy Statement",
            "Web Accessibility",
            "Site Usage Agreement",
            "Cookie Preferences",
          ].map((t) => (
            <button
              className="link"
              key={t}
              onClick={() => {
                setNotice(t);
                open("legal");
              }}
            >
              {t}
            </button>
          ))}
        </div>
        <small>© 2027 Northbridge Hotels. All rights reserved.</small>
      </footer>
      {page !== "stays" && chatLauncher}
      {ready && !s.cookieConsent && (
        <div className="cookie-banner">
          <p>
            Northbridge Hotels uses essential cookies to keep your stay
            selections and preferences.
          </p>
          <button onClick={() => void action("consent")}>Dismiss</button>
          <button className="primary" onClick={() => void action("consent")}>
            Allow cookies
          </button>
        </div>
      )}
      {modal && (
        <Modal
          key={modal}
          title={
            modal === "dates"
              ? "Select your dates"
              : modal === "guests"
                ? "Rooms and guests"
                : modal === "special"
                  ? "Special rates"
                  : modal === "room"
                    ? room?.name || "Room details"
                    : modal === "rate"
                      ? rate?.name || "Rate details"
                      : modal === "gallery"
                        ? "Gallery"
                        : modal === "compare"
                          ? "Compare 2 Rooms"
                          : modal === "room-filters"
                            ? "Room Filters"
                            : modal === "offer-filters"
                              ? "Offer Filters"
                              : modal === "accessible-warning"
                                ? "This room is designed for guests with disabilities"
                                : modal === "accessibility"
                                  ? "Accessible features"
                                  : modal === "offer"
                                    ? notice
                                    : modal === "cancel"
                                      ? "Cancel reservation?"
                                      : modal === "price"
                                        ? "Price details"
                                        : modal === "menu"
                                          ? "Explore the hotel"
                                          : modal === "signin"
                                            ? "Sign In"
                                            : modal === "join"
                                              ? "Join Northbridge Circle"
                                              : modal === "language"
                                                ? "Language"
                                                : modal === "directions"
                                                  ? "Directions & location"
                                                  : modal === "contact"
                                                    ? "Contact the hotel"
                                                    : modal === "help"
                                                      ? "Help Center"
                                                      : modal === "dining"
                                                        ? notice ||
                                                          "Dining details"
                                                        : modal === "groups"
                                                          ? "Group stays & events"
                                                          : modal === "reviews"
                                                            ? "Guest reviews"
                                                            : modal === "chat"
                                                              ? "How can we help?"
                                                              : modal === "legal"
                                                                ? notice
                                                                : "Hotel information"
          }
          close={() => setModal("")}
          wide={[
            "dates",
            "room",
            "gallery",
            "compare",
            "accessibility",
          ].includes(modal)}
          footer={
            modal === "special" ? (
              <div className="modal-actions">
                <button
                  type="button"
                  className="primary"
                  onClick={async () => {
                    if (
                      await action("special", {
                        special,
                        promotion,
                        groupCode,
                        corporateCode,
                      })
                    )
                      setModal("");
                  }}
                >
                  Done
                </button>
                <button type="button" onClick={() => setModal("")}>
                  Cancel
                </button>
              </div>
            ) : modal === "guests" ? (
              <div className="modal-actions">
                <button
                  type="button"
                  className="primary"
                  onClick={async () => {
                    if (
                      await action("stay", {
                        arrival: s.arrival,
                        departure: s.departure,
                        occupancy: guests,
                      })
                    )
                      setModal("");
                  }}
                >
                  Done
                </button>
                <button type="button" onClick={() => setModal("")}>
                  Cancel
                </button>
              </div>
            ) : modal === "room-filters" ? (
              <div className="modal-actions">
                <button
                  type="button"
                  onClick={() => void action("filters", { filters: [] })}
                >
                  Reset filters
                </button>
                <button
                  type="button"
                  className="primary"
                  onClick={() => setModal("")}
                >
                  Apply filters
                </button>
              </div>
            ) : modal === "language" ? (
              <div className="modal-actions">
                <button
                  type="button"
                  className="primary"
                  onClick={() => setModal("")}
                >
                  Done
                </button>
              </div>
            ) : ["signin", "join"].includes(modal) ? (
              <div className="modal-actions">
                <button
                  type="button"
                  className="primary"
                  onClick={() => setModal("")}
                >
                  Continue as guest
                </button>
              </div>
            ) : undefined
          }
        >
          {modal === "dates" && (
            <Calendar
              arrival={s.arrival}
              departure={s.departure}
              onChange={async (arrival, departure) => {
                if (
                  await action("stay", {
                    arrival,
                    departure,
                    occupancy: s.occupancy,
                  })
                )
                  setModal("");
              }}
            />
          )}
          {modal === "guests" && (
            <>
              <div className="guest-head">
                <span>Rooms</span>
                <span>Adults (18+)</span>
                <span>Kids</span>
              </div>
              {guests.map((g, i) => (
                <div className="guest-row" key={i}>
                  <strong>
                    Room {i + 1}
                    {guests.length > 1 && (
                      <button
                        className="link"
                        onClick={() =>
                          setGuests(guests.filter((_, j) => j !== i))
                        }
                      >
                        Remove
                      </button>
                    )}
                  </strong>
                  {(["adults", "children"] as const).map((k) => (
                    <div className="stepper" key={k}>
                      <button
                        aria-label={`Remove ${k} from room ${i + 1}`}
                        disabled={g[k] <= (k === "adults" ? 1 : 0)}
                        onClick={() =>
                          setGuests(
                            guests.map((v, j) =>
                              j === i ? { ...v, [k]: v[k] - 1 } : v,
                            ),
                          )
                        }
                      >
                        −
                      </button>
                      <span>{g[k]}</span>
                      <button
                        aria-label={`Add ${k} to room ${i + 1}`}
                        disabled={g[k] >= (k === "adults" ? 4 : 3)}
                        onClick={() =>
                          setGuests(
                            guests.map((v, j) =>
                              j === i ? { ...v, [k]: v[k] + 1 } : v,
                            ),
                          )
                        }
                      >
                        +
                      </button>
                    </div>
                  ))}
                </div>
              ))}
              <button
                type="button"
                className="outline"
                disabled={guests.length >= 9}
                onClick={() =>
                  setGuests([...guests, { adults: 1, children: 0 }])
                }
              >
                Add room
              </button>
            </>
          )}
          {modal === "special" && (
            <div className="special-rates-form">
              <div className="special-checks">
                {SPECIAL.map((label) => (
                  <Check
                    key={label}
                    label={label}
                    checked={special.includes(label)}
                    onChange={(v) =>
                      setSpecial(
                        v
                          ? [...special, label]
                          : special.filter((x) => x !== label),
                      )
                    }
                  />
                ))}
              </div>
              <div className="special-terms">
                {c.discounts.map((d) => (
                  <p className="muted" key={d.id}>
                    <strong>
                      {d.label} ({d.basisPoints / 100}%):{" "}
                    </strong>
                    {d.terms}
                  </p>
                ))}
              </div>
              <div className="special-codes-grid">
                <label>
                  Promotion code
                  <input
                    maxLength={60}
                    value={promotion}
                    onChange={(e) => setPromotion(e.target.value)}
                  />
                </label>
                <label>
                  Group code
                  <input
                    maxLength={60}
                    value={groupCode}
                    onChange={(e) => setGroupCode(e.target.value)}
                  />
                </label>
                <label>
                  Corporate account
                  <input
                    maxLength={60}
                    value={corporateCode}
                    onChange={(e) => setCorporateCode(e.target.value)}
                  />
                </label>
              </div>
              <p className="muted">
                By selecting an eligibility, you declare that a qualifying guest
                stays in each discounted room. Supporting ID is verified at
                check-in. The best eligible discount is used; discounts never
                stack.
              </p>
            </div>
          )}
          {modal === "gallery" && (
            <>
              <Photo className="lightbox-image" image={c.images[slide]} />
              <div className="carousel-controls">
                <button
                  aria-label="Previous image"
                  onClick={() =>
                    setSlide((slide + c.images.length - 1) % c.images.length)
                  }
                >
                  ‹
                </button>
                <span>
                  {slide + 1} / {c.images.length}　{c.images[slide]?.alt}
                </span>
                <button
                  aria-label="Next image"
                  onClick={() => setSlide((slide + 1) % c.images.length)}
                >
                  ›
                </button>
              </div>
              <button className="primary" onClick={() => nav("rooms")}>
                Find a Room
              </button>
            </>
          )}
          {modal === "room" && room && (
            <>
              <Photo className="lightbox-image" image={room.image} />
              <p>{room.description}</p>
              <button className="link" onClick={() => setMore(!more)}>
                {more ? "Read less" : "Read more"}
              </button>
              {more && (
                <p>
                  Guest comforts include a work desk, television, private
                  bathroom and complimentary WiFi. Room layouts may vary
                  slightly by floor.
                </p>
              )}
              <h3>Room highlights</h3>
              <div className="amenities">
                <span>Sleeps {room.sleeps}</span>
                {room.features.map((f) => (
                  <span key={f}>✓ {f}</span>
                ))}
              </div>
              <h3>Hotel amenities</h3>
              <p>{c.amenities.join(" · ")}</p>
              <button className="primary" onClick={() => chooseRoom(room)}>
                {availability(hotel, room)
                  ? "Explore Rates From " +
                    money(
                      Math.min(...c.rates.map((rate) => average(room, rate))),
                      true,
                    )
                  : "Sold out"}
              </button>
            </>
          )}
          {modal === "rate" && rate && selectedRoom && (
            <>
              <p>
                {rate.breakfast ? "Includes breakfast daily." : "Room only."}{" "}
                {rate.refundable
                  ? "Flexible cancellation applies."
                  : "No cancellations. Pay now."}
              </p>
              <h3>{selectedRoom.name}</h3>
              {s.occupancy[currentIndex] && <p>{countLabel(s.occupancy[currentIndex].adults, "adult")}</p>}
              <hr />
              <p>
                {roomQuote(hotel, selectedRoom, rate, rateMember).discount} ·
                Taxes included
              </p>
              {roomQuote(hotel, selectedRoom, rate, rateMember).nights.map(
                (line) => (
                  <div className="line" key={line.date}>
                    <span>{fmtDate(line.date)}</span>
                    <span>{money(line.amount, true)}</span>
                  </div>
                ),
              )}
              <div className="line grand">
                <strong>Total for room</strong>
                <strong>
                  {money(
                    roomQuote(hotel, selectedRoom, rate, rateMember).total,
                    true,
                  )}
                </strong>
              </div>
              <h3>Guarantee policy</h3>
              <p>
                A valid payment guarantee is required at booking under the
                selected rate terms.
              </p>
              <h3>Cancellation policy</h3>
              <p>
                {rate.refundable
                  ? "Free cancellation strictly before " +
                    roomQuote(hotel, selectedRoom, rate, rateMember)
                      .freeCancellationBefore +
                    ". After that: "
                  : "Non-refundable: "}
                {rate.cancellationPenalty === "full"
                  ? "full room charge."
                  : "first night charged."}
              </p>
              <button
                className="primary"
                onClick={() => chooseRate(rate, rateMember)}
              >
                Select
              </button>
            </>
          )}
          {modal === "compare" && (
            <div className="comparison">
              {compare.map((id) => {
                const r = c.rooms.find((r) => r.id === id)!;
                return (
                  <section key={id}>
                    <Photo image={r.image} />
                    <h3>{r.name}</h3>
                    <p>Sleeps {r.sleeps}</p>
                    {r.features.map((f) => (
                      <p key={f}>{f}</p>
                    ))}
                    <strong>
                      {availability(hotel, r)
                        ? "From " +
                          money(
                            Math.min(
                              ...c.rates.map((rate) => average(r, rate)),
                            ),
                            true,
                          )
                        : "Sold out"}
                    </strong>
                    <p>
                      <button className="primary" onClick={() => chooseRoom(r)}>
                        Select room
                      </button>
                    </p>
                  </section>
                );
              })}
            </div>
          )}
          {modal === "room-filters" && (
            <>
              <h3>Room Type</h3>
              {[...new Set(c.rooms.map((r) => r.category))].map((f) => (
                <Check
                  key={f}
                  label={f}
                  checked={s.filters.includes(f)}
                  onChange={(v) =>
                    void action("filters", {
                      filters: v
                        ? [...s.filters, f]
                        : s.filters.filter((x) => x !== f),
                    })
                  }
                />
              ))}
            </>
          )}
          {modal === "offer-filters" && (
            <>
              {["All", "Discount", "Earn Points", "Kids and family"].map(
                (f) => (
                  <label className="check" key={f}>
                    <input
                      type="radio"
                      name="offer"
                      checked={offerFilter === f}
                      onChange={() => setOfferFilter(f)}
                    />
                    {f}
                  </label>
                ),
              )}
              <button className="primary" onClick={() => setModal("")}>
                Done
              </button>
            </>
          )}
          {modal === "accessible-warning" && (
            <>
              <p>
                If you need these features, or no other rooms are available,
                please proceed. Otherwise, choose another room.
              </p>
              <div className="modal-actions">
                <button
                  className="primary"
                  onClick={() => room && chooseRoom(room, true)}
                >
                  Continue
                </button>
                <button onClick={() => setModal("")}>
                  Choose a different room
                </button>
              </div>
            </>
          )}
          {modal === "accessibility" && (
            <>
              <p>
                Explore the room-specific details as well as the hotel’s shared
                facilities.
              </p>
              <h3>Available features include</h3>
              <div className="amenities">
                {c.content.accessibility.map((x) => (
                  <p key={x}>✓ {x}</p>
                ))}
              </div>
              <p>
                Contact the hotel front desk ahead of arrival if you require
                additional accessibility arrangements.
              </p>
            </>
          )}
          {modal === "offer" && (
            <>
              <p>{c.discounts.find((d) => d.label === notice)?.terms}</p>
              <Photo
                className="lightbox-image"
                image={imgMatch(
                  c.images,
                  OFFERS.find((o) => o[0] === notice)?.[3] || "Exterior",
                )}
              />
              <p>
                Explore this offer for your selected stay. Availability,
                eligibility and cancellation terms are shown with each rate.
              </p>
              <details>
                <summary>Terms and conditions</summary>
                <p>
                  Subject to availability and rate eligibility. Discounts cannot
                  be combined with other promotional rates.
                </p>
              </details>
              <button className="primary" onClick={() => nav("book/rooms")}>
                Check availability
              </button>
            </>
          )}
          {modal === "cancel" && (
            <>
              <p>
                Cancel this reservation? Estimated refund:{" "}
                {money(
                  cancellationRefund(
                    hotel.bookings.find((b) => b.id === cancelId)!,
                    hotel.asOf,
                  ),
                  true,
                )}{" "}
                (based on the policy saved at booking).
              </p>
              <button
                className="primary"
                onClick={async () => {
                  if (await action("cancel", { id: cancelId })) show("stays");
                }}
              >
                Confirm cancellation
              </button>
              <button onClick={() => setModal("")}>Keep reservation</button>
            </>
          )}
          {modal === "price" && (
            <>
              <div className="line grand">
                <strong>Total for stay</strong>
                <strong>{money(total(hotel), true)}</strong>
              </div>
              <p>
                Room charges, taxes and selected add-ons are included in this
                GBP total.
              </p>
            </>
          )}
          {modal === "menu" && (
            <div className="menu-links">
              {NAV.map(([id, label]) => (
                <button key={id} onClick={() => nav(id)}>
                  {label} →
                </button>
              ))}
              <button onClick={() => nav("stays")}>Your Stays →</button>
            </div>
          )}
          {modal === "language" && (
            <>
              <p>
                Choose your preferred display language for Northbridge Hotels.
              </p>
              <label className="check">
                <input type="radio" name="site-language" checked readOnly />
                <span>English (United Kingdom) — Active</span>
              </label>
              <p className="muted">
                Display currency can be selected on the Rooms and Rates pages.
                All reservations are billed in GBP.
              </p>
            </>
          )}
          {["signin", "join"].includes(modal) && (
            <div className="modal-form">
              <p>
                {modal === "join"
                  ? "Northbridge Circle online enrolment is temporarily unavailable. You can browse rates and complete reservations as a guest."
                  : "Northbridge Circle online sign-in is temporarily unavailable. You can browse rates and complete reservations as a guest."}
              </p>
              <label>
                Email or Member number
                <input
                  disabled
                  placeholder="Sign-in temporarily unavailable"
                />
              </label>
              <label>
                Password
                <input disabled type="password" placeholder="Unavailable" />
              </label>
            </div>
          )}
          {[
            "hotel-details",
            "directions",
            "contact",
            "help",
            "legal",
            "dining",
            "groups",
            "reviews",
            "chat",
          ].includes(modal) && (
            <>
              <Photo
                className="detail-thumb"
                image={imgMatch(
                  c.images,
                  modal === "dining"
                    ? "bar"
                    : modal === "groups"
                      ? "meeting"
                      : "lobby",
                )}
              />
              <h3>{c.name}</h3>
              <p>{c.address}</p>
              <p>
                {modal === "directions"
                  ? "A short walk from Waverley Station and the Royal Mile. Contact the concierge desk for tailored travel directions."
                  : modal === "reviews"
                    ? "Guest rating 4.1 out of 5 based on verified stays at this property."
                    : modal === "chat"
                      ? "Live chat is currently offline. Browse hotel information, rooms and policies or contact the front desk by phone."
                      : modal === "groups"
                        ? "Reserve multiple rooms, tailored breakfasts and flexible group rates for your stay in Edinburgh."
                        : "Please contact the hotel front desk or concierge for assistance with dining reservations, events and policy enquiries."}
              </p>
              <div className="modal-actions">
                {modal === "groups" && (
                  <Link
                    className="primary button-link"
                    href="/group-stays"
                    prefetch={false}
                  >
                    Explore group stays
                  </Link>
                )}
                <button
                  type="button"
                  className={modal === "groups" ? "outline" : "primary"}
                  onClick={() => nav("hotel-info")}
                >
                  Hotel information
                </button>
              </div>
            </>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </Modal>
      )}
    </>
  );
}
