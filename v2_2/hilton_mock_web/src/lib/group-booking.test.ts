import { describe, it, expect } from "vitest";
import fixture from "../../fixtures/group-stays.json";
import {
  readGroupState,
  quoteGroup,
  confirmGroup,
  cancelGroup,
  refundGroup,
  breakfastDays,
  type GroupSelection,
  type GroupGuest,
} from "./group-booking";
export const state = () =>
  readGroupState(structuredClone(fixture.data.groupBooking));
export function traveller(
  name: string,
  birthDate: string,
  arrival = "2027-05-14",
): GroupGuest {
  return {
    name,
    birthDate,
    arrival,
    departure: "2027-05-17",
    breakfastDates: breakfastDays(arrival, "2027-05-17"),
  };
}
export function selection(): GroupSelection {
  return {
    hotelId: "northbridge-royal",
    rooms: [
      {
        roomId: "accessible-twin",
        discountId: "senior",
        extraBed: false,
        guests: [
          traveller("Guohua Lin", "1945-02-18"),
          traveller("Meilan Chen", "1950-11-08"),
        ],
      },
      {
        roomId: "double",
        discountId: "veteran",
        extraBed: false,
        guests: [
          {
            ...traveller("Daniel Brooks", "1981-08-12"),
            credential: {
              type: "veteran",
              reference: "TEST-VETERAN-DANIEL",
              validUntil: "2028-12-31",
            },
          },
          traveller("Mia Brooks", "1983-12-03", "2027-05-15"),
        ],
      },
      {
        roomId: "twin",
        discountId: "",
        extraBed: false,
        guests: [
          traveller("Zoe Turner", "1998-09-20"),
          traveller("Iris Reed", "1996-06-09"),
        ],
      },
      {
        roomId: "family",
        discountId: "",
        extraBed: false,
        guests: [
          traveller("Hannah Parker", "1988-07-15"),
          traveller("Leo Parker", "2017-10-21"),
        ],
      },
    ],
  };
}
describe("group booking contract", () => {
  it("represents all eight travellers, staggered dates, 23 breakfasts and per-room discounts", () => {
    const q = quoteGroup(state(), selection());
    expect(q.total).toBe(421350);
    expect(q.lines.flatMap((l) => l.breakfastItems)).toHaveLength(23);
    expect(q.lines.reduce((n, l) => n + l.breakfast, 0)).toBe(38700);
    expect(q.lines.map((l) => l.discount)).toEqual([14400, 13950, 0, 0]);
    expect(q.lines[1].guests[1].breakfastDates).toEqual([
      "2027-05-16",
      "2027-05-17",
    ]);
    expect(q.lines[0].stepFree && q.lines[0].walkInShower).toBe(true);
    expect(q.lines[3].beds[1].type).toBe("sofa");
  });
  it("does not seed travellers, assignments or an answer", () => {
    expect(state().draft).toBeUndefined();
    expect(state().orders).toEqual([]);
  });
  it.each([
    [
      "discount on another room",
      (s: GroupSelection) => {
        s.rooms[2].discountId = "veteran";
      },
    ],
    [
      "expired credential",
      (s: GroupSelection) => {
        s.rooms[1].guests[0].credential!.validUntil = "2027-05-15";
      },
    ],
    [
      "missing credential",
      (s: GroupSelection) => {
        delete s.rooms[1].guests[0].credential;
      },
    ],
    [
      "younger senior",
      (s: GroupSelection) => {
        s.rooms[0].guests[0].birthDate = "1960-02-18";
      },
    ],
    [
      "discount guest only stays partly",
      (s: GroupSelection) => {
        s.rooms[1].guests[0].departure = "2027-05-16";
        s.rooms[1].guests[0].breakfastDates = [];
      },
    ],
    [
      "breakfast before arrival",
      (s: GroupSelection) => {
        s.rooms[1].guests[1].breakfastDates.push("2027-05-15");
      },
    ],
    [
      "duplicate breakfasts",
      (s: GroupSelection) => {
        s.rooms[0].guests[0].breakfastDates.push("2027-05-15");
      },
    ],
    [
      "duplicate traveller",
      (s: GroupSelection) => {
        s.rooms[2].guests[0] = s.rooms[0].guests[0];
      },
    ],
    [
      "invalid dates",
      (s: GroupSelection) => {
        s.rooms[0].guests[0].birthDate = "2027-02-30";
      },
    ],
    [
      "unaccompanied child",
      (s: GroupSelection) => {
        s.rooms[3].guests[0].arrival = "2027-05-15";
        s.rooms[3].guests[0].breakfastDates = [];
      },
    ],
    [
      "capacity",
      (s: GroupSelection) => {
        s.rooms[0].guests.push(traveller("Another Guest", "1990-01-01"));
      },
    ],
  ])("rejects %s", (_label, mutate) => {
    const s = selection();
    mutate(s);
    expect(() => quoteGroup(state(), s)).toThrow();
  });
  it("validates optional child beds, their charges and guarantee", () => {
    const s = state(),
      picked = selection();
    picked.rooms = [
      {
        ...picked.rooms[1],
        discountId: "",
        extraBed: true,
        guests: selection().rooms[3].guests,
      },
    ];
    const q = quoteGroup(s, picked);
    expect(q.total).toBe(110100);
    expect(q.lines[0].extraBedGuaranteed).toBe(true);
    picked.rooms[0].guests[1].birthDate = "1990-01-01";
    expect(() => quoteGroup(s, picked)).toThrow("Extra bed");
  });
  it("confirms idempotently, rejects key reuse and preserves quote snapshots", () => {
    const s = state(),
      a = selection(),
      q = quoteGroup(s, a),
      o = confirmGroup(s, a, "request-one", q.total);
    expect(confirmGroup(s, a, "request-one", q.total)).toBe(o);
    expect(s.orders).toHaveLength(1);
    a.rooms[0].guests[0].name = "Edited Name";
    expect(o.quote.lines[0].guests[0].name).toBe("Guohua Lin");
    expect(() => confirmGroup(s, a, "request-one", q.total)).toThrow("reused");
    expect(() => readGroupState(s)).not.toThrow();
  });
  it("blocks stale prices and duplicate active guests across different properties", () => {
    const s = state(),
      a = selection(),
      q = quoteGroup(s, a);
    expect(() => confirmGroup(s, a, "bad-price", q.total - 1)).toThrow(
      "Price changed",
    );
    expect(s.orders).toHaveLength(0);
    confirmGroup(s, a, "valid-price", q.total);
    a.hotelId = "northbridge-gardens";
    expect(() => quoteGroup(s, a)).toThrow("active reservation");
  });
  it("uses an exact Edinburgh deadline, includes breakfast, and retains non-refundable charges", () => {
    const s = state(),
      o = confirmGroup(s, selection(), "refund-boundary", 421350);
    expect(refundGroup(o, "2027-05-11T17:00:00Z")).toBe(226500);
    expect(refundGroup(o, "2027-05-11T17:00:01Z")).toBe(0);
    s.catalog.hotels[0].rooms[0].refundableUntil = null;
    expect(refundGroup(o, "2027-05-11T17:00:00Z")).toBe(226500);
    s.catalog.asOf = "2027-05-11T17:00:00Z";
    cancelGroup(s, o.id);
    expect(o.cancellation?.refunded).toBe(226500);
    expect(cancelGroup(s, o.id)).toBe(o);
    s.catalog.asOf = "2027-05-03T09:40:00Z";
    expect(() => quoteGroup(s, selection())).not.toThrow();
  });
  it("itemizes fees and extra beds with their own refund terms", () => {
    const s = state(),
      r = s.catalog.hotels[0].rooms[1];
    r.mandatoryFee = 1200;
    r.feeRefundableUntil = "2027-05-11T18:00:00+01:00";
    const a = selection();
    a.rooms = [
      {
        ...a.rooms[1],
        discountId: "",
        extraBed: true,
        guests: a.rooms[3].guests,
      },
    ];
    r.extraBed!.refundableUntil = r.feeRefundableUntil;
    const o = confirmGroup(s, a, "fees-one", quoteGroup(s, a).total);
    expect(refundGroup(o, s.catalog.asOf)).toBe(10200);
  });
  it("rejects invalid injected identities, references and stored totals", () => {
    let s = state();
    s.catalog.hotels.push(s.catalog.hotels[0]);
    expect(() => readGroupState(s)).toThrow("Duplicate");
    s = state();
    s.catalog.hotels[0].discounts[0].roomIds = ["missing"];
    expect(() => readGroupState(s)).toThrow("Unknown");
    s = state();
    confirmGroup(s, selection(), "injection-check", 421350);
    s.orders[0].quote.total++;
    expect(() => readGroupState(s)).toThrow("total");
    expect(() => readGroupState({ ...state(), secret: "no" })).toThrow();
  });
});
