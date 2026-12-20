/** Pure transport commerce. Money is GBP pence; the caller owns persistence. */
import { createHash, randomUUID } from "node:crypto";
import { z } from "zod";
const integer = z.number().int().nonnegative();
const positive = z.number().int().positive();
const id = z.string().min(1).max(100);
const instant = z.string().datetime({ offset: true });
const clock = z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/);
const legSchema = z
  .object({
    id,
    origin: id,
    destination: id,
    departure: instant,
    arrival: instant,
    seats: positive,
  })
  .strict();
export const catalogSchema = z
  .object({
    currency: z.literal("GBP"),
    airports: z.record(z.string()),
    notes: z.string(),
    legs: z.array(legSchema).min(1),
    flights: z
      .array(
        z
          .object({
            id,
            airline: id,
            legs: z.array(id).min(1).max(2),
            tiers: z
              .array(z.object({ price: integer, seats: integer }).strict())
              .min(1),
            childDiscount: integer,
            minimumConnection: positive,
            throughBaggage: z.boolean(),
          })
          .strict(),
      )
      .min(1),
    fares: z
      .array(
        z
          .object({
            id,
            supplement: integer,
            cabin: integer,
            bags: integer,
            cabinFee: integer,
            bagFee: integer,
            cancelFee: integer.nullable(),
            changeFee: integer,
          })
          .strict(),
      )
      .min(1),
    transfers: z.array(
      z
        .object({
          id,
          airport: id,
          kind: z.enum(["shuttle", "car", "van", "accessible-van"]),
          seats: positive,
          bags: integer,
          accessible: z.boolean(),
          minutes: positive,
          price: integer,
          perPerson: z.boolean(),
          hotels: z.array(id).min(1),
          extraStop: integer,
          cancelFee: integer,
          changeFee: integer,
          starts: clock,
          ends: clock,
        })
        .strict(),
    ),
  })
  .strict();
export type Catalog = z.infer<typeof catalogSchema>;
const passenger = z
  .object({
    name: z.string().trim().min(2).max(120),
    birthDate: z.string().date(),
    cabin: integer.max(2),
    bags: integer.max(3),
    assistance: z.boolean(),
  })
  .strict();
const flightSelection = z
  .object({
    kind: z.literal("flight"),
    flight: id,
    fare: id,
    passengers: z.array(passenger).min(1).max(10),
  })
  .strict();
const transferSelection = z
  .object({
    kind: z.literal("transfer"),
    service: id,
    direction: z.enum(["arrival", "departure"]),
    pickup: instant,
    hotels: z.array(id).min(1).max(2),
    passengers: z.array(passenger).min(1).max(12),
  })
  .strict();
export const selectionSchema = z.discriminatedUnion("kind", [
  flightSelection,
  transferSelection,
]);
export type Selection = z.infer<typeof selectionSchema>;
const eventSchema = z
  .object({
    id,
    at: integer,
    flight: id,
    tier: integer,
    delta: z
      .number()
      .int()
      .refine((v) => v !== 0),
  })
  .strict();
export const registrationSchema = z
  .object({
    identity: id.regex(/^[\w-]+$/),
    catalog: catalogSchema,
    events: z.array(eventSchema).max(1000),
  })
  .strict();
export type Registration = z.infer<typeof registrationSchema>;
type Line = { name: string; amount: number; tier?: number };
export type Quote = {
  selection: Selection;
  lines: Line[];
  total: number;
  fingerprint: string;
};
export type Order = {
  id: string;
  selection: Selection;
  lines: Line[];
  paid: number;
  refunded: number;
  status: "confirmed" | "cancelled";
  createdAt: number;
};
export type State = {
  catalog: Catalog;
  events: Registration["events"];
  startedAt: number | null;
  finishedAt?: number;
  cursor: number;
  external: Record<string, number>;
  orders: Order[];
  journal: { type: string; at: number; data: unknown }[];
  requests: Record<string, { digest: string; order: Order }>;
};
export const digest = (v: unknown) =>
  createHash("sha256").update(JSON.stringify(v)).digest("hex");
const need = (v: unknown, message: string): void => {
  if (!v) throw Error(message);
};
const time = (s: string) => Date.parse(s);
const names = (s: Selection) =>
  s.passengers.map((p) => p.name.toLocaleLowerCase());
function note(s: State, type: string, at: number, data: unknown) {
  s.journal.push({ type, at, data });
}
export function createState(raw: unknown): State {
  const c = registrationSchema.parse(raw);
  for (const rows of [
    c.catalog.legs,
    c.catalog.flights,
    c.catalog.fares,
    c.catalog.transfers,
    c.events,
  ])
    need(
      new Set(rows.map((r) => r.id)).size === rows.length,
      "Duplicate catalogue ID",
    );
  for (const l of c.catalog.legs) {
    need(time(l.arrival) > time(l.departure), "Invalid flight duration");
    need(
      c.catalog.airports[l.origin] && c.catalog.airports[l.destination],
      "Unknown airport",
    );
  }
  for (const f of c.catalog.flights) {
    need(new Set(f.legs).size === f.legs.length, "Repeated leg");
    const legs = f.legs.map((x) => c.catalog.legs.find((l) => l.id === x));
    need(legs.every(Boolean), "Missing flight leg");
    for (let i = 1; i < legs.length; i++)
      need(
        legs[i - 1]!.destination === legs[i]!.origin &&
          time(legs[i]!.departure) - time(legs[i - 1]!.arrival) >=
            f.minimumConnection * 60000,
        "Invalid connection",
      );
    need(
      f.tiers.every((t, i) => !i || t.price >= f.tiers[i - 1].price),
      "Unsorted fares",
    );
  }
  for (const t of c.catalog.transfers)
    need(
      c.catalog.airports[t.airport] && t.starts <= t.ends,
      "Invalid transfer service",
    );
  let previous = -1;
  for (const e of c.events) {
    need(
      e.at >= previous &&
        c.catalog.flights.find((f) => f.id === e.flight)?.tiers[e.tier],
      "Invalid inventory event",
    );
    previous = e.at;
  }
  return {
    catalog: c.catalog,
    events: c.events,
    startedAt: null,
    cursor: 0,
    external: {},
    orders: [],
    journal: [],
    requests: {},
  };
}
function active(s: State) {
  return s.orders.filter((o) => o.status === "confirmed");
}
function flight(s: State, id: string) {
  const f = s.catalog.flights.find((f) => f.id === id);
  need(f, "Unknown flight");
  return f!;
}
function tierUsed(s: State, fid: string, tier: number) {
  return active(s)
    .filter((o) => o.selection.kind === "flight" && o.selection.flight === fid)
    .flatMap((o) => o.lines)
    .filter((l) => l.tier === tier).length;
}
function legUsed(s: State, lid: string) {
  const own = active(s)
    .filter(
      (o) =>
        o.selection.kind === "flight" &&
        flight(s, o.selection.flight).legs.includes(lid),
    )
    .reduce((n, o) => n + o.lines.length, 0);
  return (
    own +
    s.catalog.flights
      .filter((f) => f.legs.includes(lid))
      .reduce(
        (n, f) =>
          n +
          f.tiers.reduce((m, _, t) => m + (s.external[`${f.id}/${t}`] || 0), 0),
        0,
      )
  );
}
export function tick(s: State, now: number) {
  if (s.finishedAt !== undefined) return;
  if (s.startedAt === null) return;
  while (
    s.cursor < s.events.length &&
    s.startedAt + s.events[s.cursor].at * 1000 <= now
  ) {
    const e = s.events[s.cursor++],
      f = flight(s, e.flight),
      k = `${f.id}/${e.tier}`;
    const before = s.external[k] || 0;
    const spare = Math.min(
      f.tiers[e.tier].seats - tierUsed(s, f.id, e.tier) - before,
      ...f.legs.map(
        (id) => s.catalog.legs.find((l) => l.id === id)!.seats - legUsed(s, id),
      ),
    );
    // External purchases never displace confirmed tickets; returns only restore external purchases.
    s.external[k] =
      e.delta < 0
        ? before + Math.max(0, Math.min(-e.delta, spare))
        : Math.max(0, before - e.delta);
    note(s, "inventory", s.startedAt + e.at * 1000, {
      event: e.id,
      key: k,
      soldBefore: before,
      soldAfter: s.external[k],
    });
  }
}
export function available(s: State, fid: string) {
  const f = flight(s, fid),
    physical = Math.min(
      ...f.legs.map(
        (id) => s.catalog.legs.find((l) => l.id === id)!.seats - legUsed(s, id),
      ),
    );
  return {
    seats: Math.max(0, physical),
    tiers: f.tiers.map((t, i) => ({
      price: t.price,
      seats: Math.max(
        0,
        Math.min(
          physical,
          t.seats - tierUsed(s, fid, i) - (s.external[`${fid}/${i}`] || 0),
        ),
      ),
    })),
  };
}
function age(birth: string, date: string) {
  return (
    Number(date.slice(0, 4)) -
    Number(birth.slice(0, 4)) -
    Number(date.slice(5, 10) < birth.slice(5))
  );
}
export function quote(s: State, raw: unknown): Quote {
  const selection = selectionSchema.parse(raw),
    ns = names(selection);
  need(new Set(ns).size === ns.length, "Duplicate passenger");
  let lines: Line[];
  if (selection.kind === "flight") {
    const f = flight(s, selection.flight),
      fare = s.catalog.fares.find((x) => x.id === selection.fare);
    need(fare, "Unknown fare");
    const a = available(s, f.id),
      legs = f.legs.map((id) => s.catalog.legs.find((l) => l.id === id)!);
    need(a.seats >= ns.length, "Not enough seats on every flight leg");
    lines = selection.passengers.map((p) => {
      const years = age(p.birthDate, legs[0].departure);
      need(
        years >= 2 && years <= 120,
        "Passenger age must be between 2 and 120",
      );
      const t = a.tiers.findIndex((t) => t.seats > 0);
      need(t >= 0, "Fare sold out");
      a.tiers[t].seats--;
      const amount =
        Math.max(0, a.tiers[t].price - (years < 12 ? f.childDiscount : 0)) +
        fare!.supplement +
        Math.max(0, p.cabin - fare!.cabin) * fare!.cabinFee +
        Math.max(0, p.bags - fare!.bags) * fare!.bagFee;
      return { name: p.name, amount, tier: t };
    });
    need(
      selection.passengers.some(
        (p) => age(p.birthDate, legs[0].departure) >= 18,
      ),
      "Children need an adult on the booking",
    );
    for (const o of active(s))
      if (
        o.selection.kind === "flight" &&
        names(o.selection).some((n) => ns.includes(n))
      ) {
        const old = flight(s, o.selection.flight).legs.map(
          (id) => s.catalog.legs.find((l) => l.id === id)!,
        );
        need(
          time(legs[0].departure) >= time(old.at(-1)!.arrival) ||
            time(old[0].departure) >= time(legs.at(-1)!.arrival),
          "Passenger already booked on an overlapping flight",
        );
      }
  } else {
    const t = s.catalog.transfers.find((t) => t.id === selection.service);
    need(t, "Unknown transfer");
    const local = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Europe/London",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(new Date(selection.pickup));
    need(
      local >= t!.starts &&
        local <= t!.ends &&
        (t!.kind !== "shuttle" || local.endsWith(":00")),
      "No service at that pickup time",
    );
    need(
      new Set(selection.hotels).size === selection.hotels.length &&
        selection.hotels.every((h) => t!.hotels.includes(h)),
      "Unsupported hotel stop",
    );
    need(
      ns.length <= t!.seats &&
        selection.passengers.reduce((n, p) => n + p.bags, 0) <= t!.bags,
      "Vehicle capacity exceeded",
    );
    need(
      !selection.passengers.some((p) => p.assistance) || t!.accessible,
      "Accessible vehicle required",
    );
    const amount =
      t!.price * (t!.perPerson ? ns.length : 1) +
      (selection.hotels.length - 1) * t!.extraStop;
    lines = selection.passengers.map((p, i) => ({
      name: p.name,
      amount: Math.floor(amount / ns.length) + Number(i < amount % ns.length),
    }));
  }
  const total = lines.reduce((n, l) => n + l.amount, 0);
  return {
    selection,
    lines,
    total,
    fingerprint: digest({ selection, lines, total }),
  };
}
const actionSchema = z.discriminatedUnion("action", [
  z.object({ action: z.literal("quote"), selection: selectionSchema }).strict(),
  z
    .object({
      action: z.literal("confirm"),
      selection: selectionSchema,
      fingerprint: id,
      requestId: id,
    })
    .strict(),
  z
    .object({
      action: z.literal("cancel"),
      orderId: id,
      names: z.array(z.string()).min(1),
      requestId: id,
    })
    .strict(),
  z
    .object({
      action: z.literal("change-quote"),
      orderId: id,
      selection: selectionSchema,
    })
    .strict(),
  z
    .object({
      action: z.literal("change"),
      orderId: id,
      selection: selectionSchema,
      fingerprint: id,
      requestId: id,
    })
    .strict(),
]);
function getOrder(s: State, id: string) {
  const o = s.orders.find((o) => o.id === id);
  need(o, "Unknown order");
  return o!;
}
function changedQuote(s: State, oid: string, raw: unknown) {
  const old = getOrder(s, oid),
    sel = selectionSchema.parse(raw);
  need(
    old.status === "confirmed" && sel.kind === old.selection.kind,
    "Cannot change this order",
  );
  if (sel.kind === "flight")
    need(
      JSON.stringify([...names(sel)].sort()) ===
        JSON.stringify([...names(old.selection)].sort()),
      "Names cannot be transferred; cancel individual passengers instead",
    );
  if (sel.kind === "flight")
    need(
      sel.passengers.every((p) =>
        old.selection.passengers.some(
          (x) =>
            x.name.toLowerCase() === p.name.toLowerCase() &&
            x.birthDate === p.birthDate,
        ),
      ),
      "Passenger identity cannot change",
    );
  const temp = structuredClone(s);
  getOrder(temp, oid).status = "cancelled";
  const q = quote(temp, sel);
  const prior = old.selection;
  const fee =
    prior.kind === "flight"
      ? s.catalog.fares.find((f) => f.id === prior.fare)!.changeFee *
        old.lines.length
      : s.catalog.transfers.find((t) => t.id === prior.service)!.changeFee;
  const charge =
    Math.max(0, q.total - old.lines.reduce((n, l) => n + l.amount, 0)) + fee;
  return {
    ...q,
    charge,
    fingerprint: digest({ q, oid, charge, paid: old.paid }),
  };
}
/** Call on a transaction copy; throw rolls back all changes. Tick is committed separately by store. */
export function act(s: State, raw: unknown, now: number) {
  const a = actionSchema.parse(raw);
  if ("requestId" in a && s.requests[a.requestId]) {
    need(
      s.requests[a.requestId].digest === digest(a),
      "Request ID already used with different contents",
    );
    return { order: s.requests[a.requestId].order };
  }
  if (a.action === "quote") {
    const q = quote(s, a.selection);
    note(s, "quote", now, q);
    return { quote: q };
  }
  if (a.action === "change-quote") {
    const q = changedQuote(s, a.orderId, a.selection);
    note(s, "change-quote", now, q);
    return { quote: q };
  }
  let order: Order;
  if (a.action === "confirm") {
    const q = quote(s, a.selection);
    need(
      q.fingerprint === a.fingerprint,
      "Price or inventory changed. Review a new quote before confirming.",
    );
    order = {
      id: "SAT-" + randomUUID(),
      selection: q.selection,
      lines: q.lines,
      paid: q.total,
      refunded: 0,
      status: "confirmed",
      createdAt: now,
    };
    s.orders.push(order);
  } else if (a.action === "change") {
    const q = changedQuote(s, a.orderId, a.selection);
    need(q.fingerprint === a.fingerprint, "Change price changed; review again");
    order = getOrder(s, a.orderId);
    order.selection = q.selection;
    order.lines = q.lines;
    order.paid += q.charge;
  } else {
    order = getOrder(s, a.orderId);
    need(order.status === "confirmed", "Order already cancelled");
    need(
      new Set(a.names).size === a.names.length &&
        a.names.every((n) => order.lines.some((l) => l.name === n)),
      "Unknown or repeated passenger",
    );
    const selected = order.selection;
    if (selected.kind === "flight") {
      const fee = s.catalog.fares.find(
        (f) => f.id === selected.fare,
      )!.cancelFee;
      order.refunded += order.lines
        .filter((l) => a.names.includes(l.name))
        .reduce(
          (n, l) => n + (fee === null ? 0 : Math.max(0, l.amount - fee)),
          0,
        );
      order.lines = order.lines.filter((l) => !a.names.includes(l.name));
      order.selection.passengers = order.selection.passengers.filter(
        (p) => !a.names.includes(p.name),
      );
      if (order.lines.length) {
        const dep = s.catalog.legs.find(
          (l) =>
            l.id ===
            flight(
              s,
              (order.selection as z.infer<typeof flightSelection>).flight,
            ).legs[0],
        )!.departure;
        need(
          order.selection.passengers.some((p) => age(p.birthDate, dep) >= 18),
          "Cannot leave a child travelling alone",
        );
      }
    } else {
      need(
        a.names.length === order.lines.length,
        "For transfers change the passengers/vehicle or cancel the whole vehicle",
      );
      const fee = s.catalog.transfers.find(
        (t) => t.id === (selected as z.infer<typeof transferSelection>).service,
      )!.cancelFee;
      order.refunded += Math.max(
        0,
        order.lines.reduce((n, l) => n + l.amount, 0) - fee,
      );
      order.lines = [];
      order.selection.passengers = [];
    }
    if (!order.lines.length) order.status = "cancelled";
  }
  need(order.refunded <= order.paid, "Refund exceeds payment");
  note(s, a.action, now, { request: a, order: structuredClone(order) });
  s.requests[a.requestId] = {
    digest: digest(a),
    order: structuredClone(order),
  };
  return { order };
}
export function publicState(s: State) {
  return {
    catalog: s.catalog,
    inventory: Object.fromEntries(
      s.catalog.flights.map((f) => [f.id, available(s, f.id)]),
    ),
    orders: s.orders,
    totalPaid: s.orders.reduce((n, o) => n + o.paid - o.refunded, 0),
  };
}
