import { z } from "zod";
import { PAGES, type HotelState } from "./hotel";

const text = z.string().max(2000);
const id = z.string().regex(/^[a-zA-Z0-9_-]{1,80}$/);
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
const image = z
  .object({
    src: z
      .string()
      .refine(
        (s) => s === "" || /^\/(?!\/)[^\\\s]*$/.test(s),
        "Use a local image path",
      ),
    alt: text,
  })
  .strict();
const occupancy = z
  .object({
    adults: z.number().int().min(1).max(4),
    children: z.number().int().min(0).max(3),
  })
  .strict();
const selection = z
  .object({ roomId: id, rateId: z.string().max(80), member: z.boolean() })
  .strict();
const guest = z
  .object(
    Object.fromEntries(
      [
        "firstName",
        "lastName",
        "email",
        "phone",
        "country",
        "address",
        "address2",
        "city",
        "postal",
        "state",
        "additional",
      ].map((k) => [k, z.string().max(160).optional()]),
    ),
  )
  .strict();
const night = z.object({ date, base: money, amount: money }).strict();
const roomQuote = z
  .object({
    roomId: id,
    roomName: text,
    rateId: id,
    rateName: text,
    breakfast: z.boolean(),
    discount: text,
    discountBps: z.number().int().min(0).max(10000),
    nights: z.array(night).min(1).max(30),
    total: money,
    freeCancellationBefore: instant.nullable(),
    cancellationPenalty: z.enum(["full", "first-night"]),
  })
  .strict();
const quote = z
  .object({
    currency: z.literal("GBP"),
    rooms: z.array(roomQuote).max(9),
    addons: z
      .array(
        z
          .object({ id, name: text, amount: money, refundable: z.boolean() })
          .strict(),
      )
      .max(30),
    total: money,
  })
  .strict();
export const hotelSchema = z
  .object({
    schemaVersion: z.literal(2),
    asOf: instant,
    catalog: z
      .object({
        id,
        brand: text.min(1),
        loyaltyName: text.min(1),
        name: text.min(1),
        address: text,
        content: z
          .object({
            headline: text,
            introduction: text,
            phone: text,
            checkIn: text,
            checkOut: text,
            benefits: z.array(text),
            diningIntroduction: text,
            dining: z.array(
              z
                .object({
                  name: text,
                  imageTerm: text,
                  hours: text,
                  description: text,
                })
                .strict(),
            ),
            location: text,
            transport: z.record(z.array(text)),
            accessibility: z.array(text),
          })
          .strict(),
        memberDiscountBps: z.number().int().min(0).max(10000),
        exchangeRates: z
          .object({
            GBP: z.literal(1),
            USD: z.number().positive().max(100),
            EUR: z.number().positive().max(100),
          })
          .strict(),
        policies: z
          .record(text)
          .refine(
            (v) => Object.keys(v).length > 0,
            "At least one policy required",
          ),
        images: z.array(image).max(100),
        amenities: z.array(text).max(100),
        rooms: z
          .array(
            z
              .object({
                id,
                name: text.min(1),
                category: text.min(1),
                sleeps: z.number().int().min(1).max(7),
                price: money,
                image,
                features: z.array(text).max(30),
                description: text,
                calendar: z.record(
                  date,
                  z
                    .object({
                      price: money,
                      inventory: z.number().int().min(0).max(1000),
                    })
                    .strict(),
                ),
              })
              .strict(),
          )
          .min(1)
          .max(100),
        rates: z
          .array(
            z
              .object({
                id,
                name: text.min(1),
                factor: z.number().positive().max(10),
                breakfast: z.boolean(),
                refundable: z.boolean(),
                noticeDays: z.number().int().min(0).max(365),
                cancellationPenalty: z.enum(["full", "first-night"]),
              })
              .strict(),
          )
          .min(1)
          .max(30),
        discounts: z
          .array(
            z
              .object({
                id,
                label: text.min(1),
                basisPoints: z.number().int().min(0).max(10000),
                requires: z.enum([
                  "declaration",
                  "promotion",
                  "groupCode",
                  "corporateCode",
                ]),
                code: z.string().max(60),
                rateIds: z.array(id).max(30),
                terms: text,
              })
              .strict(),
          )
          .max(30),
        addons: z
          .array(
            z
              .object({
                id,
                name: text.min(1),
                description: text,
                price: money,
                unit: z.enum(["stay", "room", "room-night"]),
                refundable: z.boolean(),
              })
              .strict(),
          )
          .max(30),
      })
      .strict(),
    session: z
      .object({
        arrival: date,
        departure: date,
        occupancy: z.array(occupancy).min(1).max(9),
        special: z.array(text).max(30),
        promotion: z.string().max(60),
        groupCode: z.string().max(60),
        corporateCode: z.string().max(60),
        currency: z.enum(["GBP", "USD", "EUR"]),
        selections: z.array(selection).max(9),
        addons: z.array(id).max(30),
        comments: z.string().max(130),
        guest,
        page: z.string().refine((p) => PAGES.includes(p), "Unknown page"),
        filters: z.array(text).max(30),
        member: z.boolean(),
        cookieConsent: z.boolean(),
      })
      .strict(),
    bookings: z
      .array(
        z
          .object({
            id,
            created: instant,
            status: z.enum(["confirmed", "cancelled"]),
            total: money,
            quote,
            occupancy: z.array(occupancy).min(1).max(9),
            comments: z.string().max(130),
            refund: money.optional(),
            cancelledAt: instant.optional(),
            arrival: date,
            departure: date,
            selections: z.array(selection).min(1).max(9),
            guest,
          })
          .strict(),
      )
      .max(1000),
  })
  .strict()
  .superRefine((s, ctx) => {
    const bad = (path: (string | number)[], message: string) =>
      ctx.addIssue({ code: z.ZodIssueCode.custom, path, message });
    for (const name of ["rooms", "rates", "discounts", "addons"] as const) {
      const ids = s.catalog[name].map((x) => x.id);
      if (new Set(ids).size !== ids.length)
        bad(["catalog", name], "Duplicate IDs");
    }
    if (
      new Set(s.catalog.discounts.map((d) => d.label)).size !==
      s.catalog.discounts.length
    )
      bad(["catalog", "discounts"], "Duplicate labels");
    for (const d of s.catalog.discounts) {
      if (d.requires !== "declaration" && !d.code.trim())
        bad(["catalog", "discounts"], "Code required");
      if (d.rateIds.some((r) => !s.catalog.rates.some((x) => x.id === r)))
        bad(["catalog", "discounts"], "Unknown rate");
    }
    for (const r of s.catalog.rates) {
      if (!r.refundable && r.cancellationPenalty !== "full")
        bad(
          ["catalog", "rates"],
          "Non-refundable rates require a full cancellation penalty",
        );
    }
    const days =
      (Date.parse(s.session.departure) - Date.parse(s.session.arrival)) /
      86400000;
    if (days < 1 || days > 30)
      bad(["session", "departure"], "Stay must be 1–30 nights");
    if (s.session.selections.length > s.session.occupancy.length)
      bad(["session", "selections"], "Too many selections");
    s.session.selections.forEach((x, i) => {
      const room = s.catalog.rooms.find((r) => r.id === x.roomId),
        occ = s.session.occupancy[i];
      if (
        !room ||
        (x.rateId && !s.catalog.rates.some((r) => r.id === x.rateId))
      )
        bad(["session", "selections", i], "Unknown room/rate");
      if (room && occ && room.sleeps < occ.adults + occ.children)
        bad(["session", "selections", i], "Room capacity exceeded");
      if (room && Number.isInteger(days) && days > 0 && days <= 30) {
        for (let n = 0; n < days; n++) {
          const date = new Date(Date.parse(s.session.arrival) + n * 86400000)
            .toISOString()
            .slice(0, 10);
          if (!room.calendar[date])
            bad(["session", "selections", i], "Missing nightly price");
        }
      }
    });
    if (
      s.session.special.some(
        (v) =>
          !s.catalog.discounts.some(
            (d) => d.requires === "declaration" && d.label === v,
          ),
      )
    )
      bad(["session", "special"], "Unknown eligibility");
    if (
      new Set(s.session.addons).size !== s.session.addons.length ||
      s.session.addons.some((v) => !s.catalog.addons.some((a) => a.id === v))
    )
      bad(["session", "addons"], "Unknown or duplicate add-on");
    if (new Set(s.bookings.map((b) => b.id)).size !== s.bookings.length)
      bad(["bookings"], "Duplicate booking IDs");
    for (const b of s.bookings) {
      if (
        b.quote.total !== b.total ||
        b.quote.total !==
          b.quote.rooms.reduce((n, r) => n + r.total, 0) +
            b.quote.addons.reduce((n, a) => n + a.amount, 0)
      )
        bad(["bookings"], "Inconsistent totals");
      if (
        b.quote.rooms.some(
          (r) => r.total !== r.nights.reduce((n, x) => n + x.amount, 0),
        )
      )
        bad(["bookings"], "Inconsistent room total");
      if ((b.refund ?? 0) > b.total) bad(["bookings"], "Refund exceeds total");
    }
  });
export function parseHotel(value: unknown): HotelState {
  const parsed = hotelSchema.safeParse(value);
  if (!parsed.success)
    throw Error(
      "Invalid hotel state: " +
        parsed.error.issues
          .slice(0, 4)
          .map((x) => x.path.join(".") + ": " + x.message)
          .join("; "),
    );
  return parsed.data as HotelState;
}
