import { describe, it, expect } from "vitest";
import { applyAction, defaultHotel, total, ratePrice } from "./hotel";
const act = (
  s: ReturnType<typeof defaultHotel>,
  action: string,
  payload = {},
) => applyAction(s, { action, payload });
function selected() {
  let s = defaultHotel([]);
  s = act(s, "room", { roomId: "room-0", index: 0 });
  return act(s, "rate", { rateId: "flex", member: false });
}
describe("hotel interactions", () => {
  it("merges partial guest updates without losing previous fields", () => {
    let s = act(defaultHotel([]), "guest", {guest: {firstName: "Test"}});
    s = act(s, "guest", {guest: {lastName: "Guest"}});
    expect(s.session.guest).toEqual({firstName: "Test", lastName: "Guest"});
  });
  it("has 13 rooms and seven rate families", () => {
    const s = defaultHotel([]);
    expect(s.catalog.rooms).toHaveLength(13);
    expect(s.catalog.rates).toHaveLength(7);
  });
  it("does not mutate the supplied state", () => {
    const s = defaultHotel([]);
    act(s, "currency", { currency: "USD" });
    expect(s.session.currency).toBe("GBP");
  });
  it.each(["2027-02-30", "invalid", "2027-13-01"])(
    "rejects invalid date %s",
    (arrival) =>
      expect(() =>
        act(defaultHotel([]), "stay", {
          arrival,
          departure: "2027-05-17",
          occupancy: [{ adults: 2, children: 0 }],
        }),
      ).toThrow(),
  );
  it("resets room selections when stay changes", () => {
    const s = act(selected(), "stay", {
      arrival: "2027-05-15",
      departure: "2027-05-17",
      occupancy: [{ adults: 2, children: 0 }],
    });
    expect(s.session.selections).toEqual([]);
  });
  it("rejects over-capacity rooms", () => {
    let s = defaultHotel([]);
    s = act(s, "stay", {
      arrival: s.session.arrival,
      departure: s.session.departure,
      occupancy: [{ adults: 4, children: 0 }],
    });
    expect(() => act(s, "room", { roomId: "room-0", index: 0 })).toThrow(
      "accommodate",
    );
    expect(
      act(s, "room", { roomId: "room-6", index: 0 }).session.selections,
    ).toHaveLength(1);
  });
  it("keeps membership selection independent for each room", () => {
    let s = defaultHotel([]);
    s = act(s, "stay", {
      arrival: s.session.arrival,
      departure: s.session.departure,
      occupancy: [
        { adults: 2, children: 0 },
        { adults: 2, children: 0 },
      ],
    });
    s = act(s, "room", { roomId: "room-0", index: 0 });
    s = act(s, "rate", { rateId: "flex", member: true });
    expect(s.session.page).toBe("book/rooms");
    s = act(s, "room", { roomId: "room-5", index: 1 });
    s = act(s, "rate", { rateId: "flex", member: false });
    expect(total(s)).toBe(
      3 *
        (ratePrice(s.catalog.rooms[0], s.catalog.rates[0], true) +
          ratePrice(s.catalog.rooms[5], s.catalog.rates[0])),
    );
  });
  it("calculates extras once and rejects oversized comments", () => {
    const s = act(selected(), "customize", {
      addons: ["early", "late", "early"],
      comments: "Hello",
    });
    expect(total(s)).toBe(total(selected()) + 4453 + 4817);
    expect(() =>
      act(s, "customize", { addons: [], comments: "x".repeat(131) }),
    ).toThrow();
  });
  it("stores three separate special-rate codes", () => {
    const s = act(defaultHotel([]), "special", {
      special: ["AAA rate"],
      promotion: "P",
      groupCode: "G",
      corporateCode: "C",
    });
    expect(s.session.groupCode).toBe("G");
    expect(s.session.corporateCode).toBe("C");
  });
  it.each([
    ["guest", { guest: { password: "secret" } }],
    ["currency", { currency: "GBP", admin: true }],
    ["room", { roomId: "room-0", index: 0, evaluation: true }],
    ["unknown", {}],
  ])("rejects unknown fields or actions: %s", (action, payload) =>
    expect(() => act(defaultHotel([]), action as string, payload)).toThrow(),
  );
  it("requires rooms and guest details before booking", () => {
    expect(() =>
      act(defaultHotel([]), "book", {
        requestId: "test-booking",
        expectedTotal: 0,
      }),
    ).toThrow("rooms");
    expect(() =>
      act(selected(), "book", {
        requestId: "test-booking",
        expectedTotal: total(selected()),
      }),
    ).toThrow("guest");
  });
  it("books once, verifies totals, snapshots details and cancels", () => {
    let s = act(selected(), "guest", {
      guest: {
        firstName: "Test",
        lastName: "Guest",
        email: "test@example.invalid",
      },
    });
    expect(() =>
      act(s, "book", { requestId: "test-booking", expectedTotal: 1 }),
    ).toThrow("Price");
    const payload = { requestId: "test-booking", expectedTotal: total(s) };
    s = act(s, "book", payload);
    s = act(s, "book", payload);
    expect(s.bookings).toHaveLength(1);
    s = act(s, "guest", { guest: { firstName: "Changed" } });
    expect(s.bookings[0].guest.firstName).toBe("Test");
    s = act(s, "cancel", { id: "test-booking" });
    expect(s.bookings[0].status).toBe("cancelled");
  });
});
