import { describe, it, expect } from "vitest";
import city from "../../fixtures/city-break.json";
import limited from "../../fixtures/limited-suite.json";
import { parseHotel } from "./hotel-schema";
import { applyAction, total, type HotelState } from "./hotel";
import {
  availability,
  quote,
  roomQuote,
  cancellationRefund,
} from "./hotel-commerce";
const act = (s: ReturnType<typeof parseHotel>, action: string, payload = {}) =>
  applyAction(s, { action, payload });
function select(
  f: { data: { hotel: unknown } } = city,
  roomId = "city-king",
  rateId = "flex",
) {
  let s = parseHotel(f.data.hotel);
  s = act(s, "room", { roomId, index: 0 });
  return act(s, "rate", { rateId, member: false });
}
function book(s = select(), requestId = "fixture-booking") {
  s = act(s, "guest", {
    guest: {
      firstName: "Alex",
      lastName: "Example",
      email: "alex@example.invalid",
    },
  });
  return act(s, "book", { expectedTotal: total(s), requestId });
}
describe("injected commerce", () => {
  it("accepts two genuinely different fixtures", () => {
    const a = parseHotel(city.data.hotel),
      b = parseHotel(limited.data.hotel);
    expect(a.catalog.name).not.toBe(b.catalog.name);
    expect(availability(b, b.catalog.rooms[0])).toBe(0);
    expect(availability(b, b.catalog.rooms[1])).toBe(1);
    expect(total(select())).toBe(36000);
    expect(total(select(limited, "family-suite"))).toBe(93000);
  });
  it("uses each nightly price rather than the display fallback", () => {
    const s = select();
    s.catalog.rooms[0].price = 1;
    expect(quote(s).rooms[0].nights.map((n) => n.amount)).toEqual([
      10000, 12000, 14000,
    ]);
    expect(total(s)).toBe(36000);
  });
  it("enforces declared eligibility, rate restrictions and non-stacking", () => {
    let s = select();
    s = act(s, "special", {
      special: ["Senior rate", "Government and military rates"],
      promotion: "SPRING10",
    });
    expect(total(s)).toBe(30600); // veteran 15%, not 27%
    expect(
      roomQuote(s, s.catalog.rooms[0], s.catalog.rates[0], true).discount,
    ).toBe("Government and military rates");
    s = act(s, "rate", { rateId: "advance", member: false });
    expect(total(s)).toBe(29160); // 0.9 advance factor then 10% promo
    s = act(s, "special", { special: [], promotion: "WRONG" });
    expect(total(s)).toBe(32400);
  });
  it("computes add-ons by configured units and deduplicates selections", () => {
    let s = select(limited, "family-suite");
    s = act(s, "customize", {
      addons: ["early", "early"],
      comments: "No extra request",
    });
    expect(total(s)).toBe(93000 + 6000 * 3);
    expect(quote(s).addons).toHaveLength(1);
  });
  it("rejects sold-out rooms and missing nightly inventory", () => {
    const s = parseHotel(limited.data.hotel);
    expect(() => act(s, "room", { roomId: "city-king", index: 0 })).toThrow(
      "available",
    );
    delete s.catalog.rooms[1].calendar["2027-06-05"];
    expect(() => act(s, "room", { roomId: "family-suite", index: 0 })).toThrow(
      "available",
    );
  });
  it("checks multiple selections of the same room against inventory", () => {
    let s = parseHotel(limited.data.hotel);
    s = act(s, "stay", {
      arrival: s.session.arrival,
      departure: s.session.departure,
      occupancy: [
        { adults: 2, children: 0 },
        { adults: 2, children: 0 },
      ],
    });
    s = act(s, "room", { roomId: "family-suite", index: 0 });
    s = act(s, "rate", { rateId: "flex", member: false });
    expect(() => act(s, "room", { roomId: "family-suite", index: 1 })).toThrow(
      "available",
    );
  });
  it("rechecks stock at booking and releases it only on cancellation", () => {
    let s = book(select(limited, "family-suite"));
    expect(availability(s, s.catalog.rooms[1])).toBe(0);
    expect(() =>
      act(s, "book", { expectedTotal: total(s), requestId: "second-booking" }),
    ).toThrow("available");
    s = act(s, "cancel", { id: "fixture-booking" });
    expect(availability(s, s.catalog.rooms[1])).toBe(1);
    expect(act(s, "cancel", { id: "fixture-booking" })).toEqual(s);
  });
  it("snapshots policy/price/occupancy; later catalog edits do not change refunds", () => {
    const s = book();
    const b = s.bookings[0];
    s.catalog.rates[0].cancellationPenalty = "full";
    expect(b.quote.rooms[0].cancellationPenalty).toBe("first-night");
    expect(cancellationRefund(b, "2027-05-12T23:59:59Z")).toBe(36000);
    expect(cancellationRefund(b, "2027-05-13T00:00:00Z")).toBe(26000);
    expect(b.occupancy).toEqual([{ adults: 2, children: 0 }]);
  });
  it("never refunds a non-refundable room charge", () => {
    const b = book(select(city, "city-king", "advance")).bookings[0];
    expect(cancellationRefund(b, "2027-04-01T00:00:00Z")).toBe(0);
  });
  it("records a cancelled booking and refund using the scenario clock", () => {
    const s = book();
    s.asOf = "2027-05-13T12:00:00Z";
    const result = act(s, "cancel", { id: "fixture-booking" });
    expect(result.bookings[0].refund).toBe(26000);
    expect(result.bookings[0].cancelledAt).toBe(s.asOf);
    expect(() => parseHotel(result)).not.toThrow();
  });
  it("rejects duplicate IDs, unknown fields, unsafe images and negative money", () => {
    const cases = [
      (s: HotelState) => s.catalog.rooms.push(s.catalog.rooms[0]),
      (s: HotelState) => (s.catalog.rooms[0].calendar["2027-05-14"].price = -1),
      (s: HotelState) =>
        (s.catalog.rooms[0].image.src = "https://external.invalid/pixel"),
      (s: HotelState) =>
        Object.assign(s.catalog, { evaluatorSecret: "hidden" }),
      (s: HotelState) => (s.catalog.discounts[0].rateIds = ["unknown"]),
      (s: HotelState) =>
        (s.session.selections = [
          { roomId: "missing", rateId: "flex", member: false },
        ]),
    ];
    for (const change of cases) {
      const s = parseHotel(city.data.hotel);
      change(s);
      expect(() => parseHotel(s)).toThrow("Invalid hotel state");
    }
  });
});
