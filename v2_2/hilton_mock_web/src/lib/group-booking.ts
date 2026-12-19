import { z } from "zod";

// Additive domain: legacy data.hotel remains unchanged. All money is GBP pence.
const id = z.string().regex(/^[a-zA-Z0-9_-]{1,100}$/);
const text = z.string().max(2000);
const money = z.number().int().min(0).max(100_000_000);
const date = z
  .string()
  .regex(/^\d{4}-\d{2}-\d{2}$/)
  .refine(
    (v) =>
      Number.isFinite(Date.parse(v)) &&
      new Date(v).toISOString().slice(0, 10) === v,
    "Invalid date",
  );
const instant = z.string().datetime({ offset: true });
const cutoff = instant.nullable();
const credential = z
  .object({
    type: z.literal("veteran"),
    reference: z.string().trim().min(1).max(100),
    validUntil: date,
  })
  .strict();
const guestSchema = z
  .object({
    name: z.string().trim().max(120),
    birthDate: z.union([date, z.literal("")]),
    arrival: z.union([date, z.literal("")]),
    departure: z.union([date, z.literal("")]),
    breakfastDates: z.array(date).max(31),
    credential: credential.optional(),
  })
  .strict();
export const selectionSchema = z
  .object({
    hotelId: id,
    rooms: z
      .array(
        z
          .object({
            roomId: id,
            guests: z.array(guestSchema).min(1).max(10),
            discountId: z.string().max(100),
            extraBed: z.boolean(),
          })
          .strict(),
      )
      .max(10),
  })
  .strict();
const offerSchema = z
  .object({
    id,
    name: text,
    beds: z
      .array(
        z
          .object({
            type: z.enum(["single", "double", "sofa"]),
            count: z.number().int().min(1).max(10),
            capacity: z.number().int().min(1).max(2),
          })
          .strict(),
      )
      .min(1),
    features: z.array(text).max(30),
    stepFree: z.boolean(),
    walkInShower: z.boolean(),
    maxGuests: z.number().int().min(1).max(10),
    inventory: z.number().int().min(0).max(100),
    stayPrice: money,
    refundableUntil: cutoff,
    breakfastRefundableUntil: cutoff,
    mandatoryFee: money,
    feeRefundableUntil: cutoff,
    extraBed: z
      .object({
        price: money,
        minAge: z.number().int().min(0).max(120),
        maxAge: z.number().int().min(0).max(120),
        guaranteed: z.boolean(),
        refundableUntil: cutoff,
      })
      .strict()
      .nullable(),
  })
  .strict();
const discountSchema = z
  .object({
    id,
    label: text,
    kind: z.enum(["senior", "veteran"]),
    minAge: z.number().int().min(0).max(120),
    basisPoints: z.number().int().min(0).max(10000),
    roomIds: z.array(id).min(1),
    maxRoomsPerGuest: z.number().int().min(1).max(10),
    terms: text,
  })
  .strict();
export const catalogSchema = z
  .object({
    version: z.literal(1),
    currency: z.literal("GBP"),
    city: text,
    checkIn: date,
    checkOut: date,
    asOf: instant,
    breakfast: z
      .object({
        adult: money,
        child: money,
        childUnder: z.number().int().min(1).max(18),
      })
      .strict(),
    hotels: z
      .array(
        z
          .object({
            id,
            name: text,
            description: text,
            address: text,
            rooms: z.array(offerSchema).min(1).max(50),
            discounts: z.array(discountSchema).max(20),
          })
          .strict(),
      )
      .min(1)
      .max(20),
  })
  .strict();
const chargeSchema = z
  .object({
    kind: z.enum(["room", "breakfast", "extra-bed", "fee"]),
    amount: money,
    refundableUntil: cutoff,
  })
  .strict();
const lineSchema = z
  .object({
    roomId: id,
    name: text,
    beds: offerSchema.shape.beds,
    features: z.array(text),
    stepFree: z.boolean(),
    walkInShower: z.boolean(),
    guests: z.array(guestSchema),
    extraBed: z.boolean(),
    extraBedGuaranteed: z.boolean(),
    base: money,
    discount: money,
    discountId: z.string(),
    qualifyingGuest: z.string().nullable(),
    breakfast: money,
    breakfastItems: z.array(
      z.object({ guest: text, date, amount: money }).strict(),
    ),
    charges: z.array(chargeSchema),
    total: money,
  })
  .strict();
const quoteSchema = z
  .object({
    currency: z.literal("GBP"),
    hotelId: id,
    hotelName: text,
    checkIn: date,
    checkOut: date,
    lines: z.array(lineSchema).min(1).max(10),
    total: money,
  })
  .strict();
const orderSchema = z
  .object({
    id,
    requestId: id,
    selectionKey: z.string().max(100000),
    status: z.enum(["confirmed", "cancelled"]),
    createdAt: instant,
    quote: quoteSchema,
    cancellation: z
      .object({ refunded: money, retained: money, effectiveAt: instant })
      .strict()
      .optional(),
  })
  .strict();
export const groupSchema = z
  .object({
    catalog: catalogSchema,
    orders: z.array(orderSchema).max(1000),
    draft: selectionSchema.optional(),
  })
  .strict();
export type GroupState = z.infer<typeof groupSchema>;
export type GroupSelection = z.infer<typeof selectionSchema>;
export type GroupGuest = z.infer<typeof guestSchema>;
export type GroupQuote = z.infer<typeof quoteSchema>;
export type GroupOrder = z.infer<typeof orderSchema>;
export function requireValue(value: unknown, message: string): asserts value {
  if (!value) throw Error(message);
}
export function ageOn(birth: string, day: string) {
  return (
    Number(day.slice(0, 4)) -
    Number(birth.slice(0, 4)) -
    (day.slice(5) < birth.slice(5) ? 1 : 0)
  );
}
export function breakfastDays(arrival: string, departure: string): string[] {
  if (!date.safeParse(arrival).success || !date.safeParse(departure).success)
    return [];
  const days = [];
  for (
    let t = Date.parse(arrival) + 86400000;
    t <= Date.parse(departure) && days.length < 31;
    t += 86400000
  )
    days.push(new Date(t).toISOString().slice(0, 10));
  return days;
}
const personKey = (g: GroupGuest) =>
  g.name.trim().replace(/\s+/g, " ").toLocaleLowerCase("en-GB");
function unique(values: string[], label: string) {
  requireValue(new Set(values).size === values.length, `Duplicate ${label}`);
}
export function readGroupState(raw: unknown): GroupState {
  const s = groupSchema.parse(raw),
    c = s.catalog;
  requireValue(
    c.checkIn < c.checkOut &&
      breakfastDays(c.checkIn, c.checkOut).length <= 30 &&
      Date.parse(c.checkOut) - Date.parse(c.checkIn) <= 30 * 86400000,
    "Stay must be 1–30 nights",
  );
  unique(
    c.hotels.map((h) => h.id),
    "hotel ID",
  );
  for (const h of c.hotels) {
    unique(
      h.rooms.map((r) => r.id),
      "room ID",
    );
    unique(
      h.discounts.map((d) => d.id),
      "discount ID",
    );
    for (const d of h.discounts)
      requireValue(
        d.roomIds.every((id) => h.rooms.some((r) => r.id === id)),
        "Unknown discounted room",
      );
    for (const r of h.rooms) {
      requireValue(
        !r.extraBed || r.extraBed.minAge <= r.extraBed.maxAge,
        "Invalid extra-bed age range",
      );
      for (const until of [
        r.refundableUntil,
        r.breakfastRefundableUntil,
        r.feeRefundableUntil,
        r.extraBed?.refundableUntil,
      ])
        requireValue(
          !until || Date.parse(until) < Date.parse(c.checkOut),
          "Refund deadline after stay",
        );
    }
  }
  unique(
    s.orders.map((o) => o.id),
    "order ID",
  );
  unique(
    s.orders.map((o) => o.requestId),
    "request ID",
  );
  for (const o of s.orders) {
    requireValue(
      o.quote.total === o.quote.lines.reduce((n, l) => n + l.total, 0),
      "Inconsistent order total",
    );
    for (const l of o.quote.lines) {
      requireValue(
        l.discount <= l.base &&
          l.total === l.charges.reduce((n, x) => n + x.amount, 0),
        "Inconsistent charges",
      );
      requireValue(
        l.breakfast === l.breakfastItems.reduce((n, x) => n + x.amount, 0),
        "Inconsistent breakfast total",
      );
    }
    requireValue(
      o.status === "cancelled" ? !!o.cancellation : !o.cancellation,
      "Invalid cancellation state",
    );
    if (o.cancellation)
      requireValue(
        o.cancellation.refunded + o.cancellation.retained === o.quote.total,
        "Invalid refund total",
      );
  }
  return s;
}

export function quoteGroup(s: GroupState, raw: unknown): GroupQuote {
  const selection = selectionSchema.parse(raw),
    c = s.catalog;
  const hotel = c.hotels.find((h) => h.id === selection.hotelId);
  requireValue(hotel, "Unknown hotel");
  requireValue(selection.rooms.length, "Select at least one room");
  requireValue(
    Date.parse(c.asOf) < Date.parse(c.checkIn),
    "Booking window is closed",
  );
  const active = s.orders.filter((o) => o.status === "confirmed");
  const existing = active
    .flatMap((o) => o.quote.lines)
    .flatMap((l) => l.guests);
  const names = new Set<string>(),
    counts = new Map<string, number>();
  const lines = selection.rooms.map((selected) => {
    const r = hotel.rooms.find((r) => r.id === selected.roomId);
    requireValue(r, "Unknown room");
    counts.set(r.id, (counts.get(r.id) || 0) + 1);
    const reserved = active
      .filter(
        (o) =>
          o.quote.hotelId === hotel.id &&
          o.quote.checkIn < c.checkOut &&
          c.checkIn < o.quote.checkOut,
      )
      .flatMap((o) => o.quote.lines)
      .filter((l) => l.roomId === r.id).length;
    requireValue(
      reserved + counts.get(r.id)! <= r.inventory,
      `${r.name} is sold out`,
    );
    requireValue(
      selected.guests.length <= r.maxGuests,
      `${r.name}: capacity exceeded`,
    );
    const breakfastItems: z.infer<typeof lineSchema>["breakfastItems"] = [];
    for (const g of selected.guests) {
      requireValue(
        g.name.length >= 2 &&
          date.safeParse(g.birthDate).success &&
          date.safeParse(g.arrival).success &&
          date.safeParse(g.departure).success,
        "Enter every guest's name, birth date and stay dates",
      );
      requireValue(
        g.arrival >= c.checkIn &&
          g.departure <= c.checkOut &&
          g.arrival < g.departure,
        "Guest stay is outside room dates",
      );
      requireValue(
        g.birthDate <= g.arrival && ageOn(g.birthDate, g.arrival) <= 120,
        "Invalid guest age",
      );
      const key = personKey(g);
      requireValue(!names.has(key), `${g.name} is assigned twice`);
      names.add(key);
      requireValue(
        !existing.some(
          (old) =>
            personKey(old) === key &&
            old.arrival < g.departure &&
            g.arrival < old.departure,
        ),
        `${g.name} already has an active reservation`,
      );
      unique(g.breakfastDates, "breakfast date");
      requireValue(
        g.breakfastDates.every((d) =>
          breakfastDays(g.arrival, g.departure).includes(d),
        ),
        `Breakfast must follow an overnight stay for ${g.name}`,
      );
      for (const day of g.breakfastDates)
        breakfastItems.push({
          guest: g.name,
          date: day,
          amount:
            ageOn(g.birthDate, day) < c.breakfast.childUnder
              ? c.breakfast.child
              : c.breakfast.adult,
        });
      if (ageOn(g.birthDate, g.arrival) < 18)
        requireValue(
          selected.guests.some(
            (a) =>
              ageOn(a.birthDate, a.arrival) >= 18 &&
              a.arrival <= g.arrival &&
              a.departure >= g.departure,
          ),
          "A child needs an adult for their entire stay",
        );
    }
    requireValue(
      selected.guests.some((g) => ageOn(g.birthDate, g.arrival) >= 18),
      "Each room needs an adult",
    );
    if (selected.extraBed)
      requireValue(
        r.extraBed &&
          selected.guests.some((g) => {
            const age = ageOn(g.birthDate, g.arrival);
            return age >= r.extraBed!.minAge && age <= r.extraBed!.maxAge;
          }),
        "Extra bed is not available for these guests",
      );
    const capacity =
      r.beds.reduce((n, b) => n + b.count * b.capacity, 0) +
      (selected.extraBed && r.extraBed?.guaranteed ? 1 : 0);
    requireValue(
      selected.guests.length <= capacity,
      "Insufficient guaranteed sleeping capacity",
    );
    let discount = 0,
      qualifyingGuest: string | null = null;
    if (selected.discountId) {
      const d = hotel.discounts.find((d) => d.id === selected.discountId);
      requireValue(
        d && d.roomIds.includes(r.id),
        "Discount is not valid for this room",
      );
      const guest = selected.guests.find((g) => {
        const eligible =
          d.kind === "senior"
            ? ageOn(g.birthDate, g.arrival) >= d.minAge
            : g.credential?.type === "veteran" &&
              g.credential.validUntil >= g.departure;
        const used = active
          .filter(
            (o) =>
              o.quote.hotelId === hotel.id &&
              o.quote.checkIn < c.checkOut &&
              c.checkIn < o.quote.checkOut,
          )
          .flatMap((o) => o.quote.lines)
          .filter(
            (l) => l.discountId === d.id && l.qualifyingGuest === personKey(g),
          ).length;
        return (
          eligible &&
          g.arrival === c.checkIn &&
          g.departure === c.checkOut &&
          used < d.maxRoomsPerGuest
        );
      });
      requireValue(
        guest,
        "A qualifying guest must occupy this room throughout the discounted stay",
      );
      qualifyingGuest = personKey(guest);
      discount = Math.round((r.stayPrice * d.basisPoints) / 10000);
    }
    const breakfast = breakfastItems.reduce((n, x) => n + x.amount, 0);
    const charges: z.infer<typeof chargeSchema>[] = [
      {
        kind: "room",
        amount: r.stayPrice - discount,
        refundableUntil: r.refundableUntil,
      },
      {
        kind: "breakfast",
        amount: breakfast,
        refundableUntil: r.breakfastRefundableUntil,
      },
      {
        kind: "fee",
        amount: r.mandatoryFee,
        refundableUntil: r.feeRefundableUntil,
      },
    ];
    if (selected.extraBed && r.extraBed)
      charges.push({
        kind: "extra-bed",
        amount: r.extraBed.price,
        refundableUntil: r.extraBed.refundableUntil,
      });
    return {
      roomId: r.id,
      name: r.name,
      beds: r.beds,
      features: r.features,
      stepFree: r.stepFree,
      walkInShower: r.walkInShower,
      guests: selected.guests,
      extraBed: selected.extraBed,
      extraBedGuaranteed: !!(selected.extraBed && r.extraBed?.guaranteed),
      base: r.stayPrice,
      discount,
      discountId: selected.discountId,
      qualifyingGuest,
      breakfast,
      breakfastItems,
      charges,
      total: charges.reduce((n, x) => n + x.amount, 0),
    };
  });
  return structuredClone({
    currency: c.currency,
    hotelId: hotel.id,
    hotelName: hotel.name,
    checkIn: c.checkIn,
    checkOut: c.checkOut,
    lines,
    total: lines.reduce((n, l) => n + l.total, 0),
  });
}
export function refundGroup(order: GroupOrder, asOf: string) {
  instant.parse(asOf);
  return order.quote.lines
    .flatMap((l) => l.charges)
    .reduce(
      (n, x) =>
        n +
        (x.refundableUntil && Date.parse(asOf) <= Date.parse(x.refundableUntil)
          ? x.amount
          : 0),
      0,
    );
}
export function confirmGroup(
  s: GroupState,
  raw: unknown,
  requestId: string,
  expectedTotal: number,
) {
  id.parse(requestId);
  const selection = selectionSchema.parse(raw),
    selectionKey = JSON.stringify(selection);
  const prior = s.orders.find((o) => o.requestId === requestId);
  if (prior) {
    requireValue(
      prior.selectionKey === selectionKey &&
        prior.quote.total === expectedTotal,
      "Request ID reused with different booking",
    );
    return prior;
  }
  const quote = quoteGroup(s, selection);
  requireValue(
    quote.total === expectedTotal,
    "Price changed; review a new quote",
  );
  const order: GroupOrder = {
    id: "NB-" + crypto.randomUUID(),
    requestId,
    selectionKey,
    createdAt: s.catalog.asOf,
    status: "confirmed",
    quote,
  };
  s.orders.push(order);
  delete s.draft;
  return order;
}
export function cancelGroup(s: GroupState, id: string) {
  const order = s.orders.find((o) => o.id === id);
  requireValue(order, "Unknown order");
  if (order.status === "cancelled") return order;
  const refunded = refundGroup(order, s.catalog.asOf);
  order.status = "cancelled";
  order.cancellation = {
    refunded,
    retained: order.quote.total - refunded,
    effectiveAt: s.catalog.asOf,
  };
  return order;
}
