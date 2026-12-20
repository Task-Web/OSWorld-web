import { describe, it, expect } from "vitest";
import { defaultGroup } from "./catalog";
import {
  searchHotels,
  matchingRooms,
  remaining,
  type Filters,
} from "./browse-model";
import { confirmGroup, cancelGroup, quoteGroup } from "./commerce";
const filters: Filters = {
  query: "Edinburgh",
  refundable: false,
  accessible: false,
  budget: 1000000,
  rooms: 1,
};
describe("Booking-style catalogue search", () => {
  it("searches by city or property and handles empty/no-result queries", () => {
    const g = defaultGroup();
    expect(searchHotels(g, filters, "price")).toHaveLength(2);
    expect(
      searchHotels(g, { ...filters, query: "Royal" }, "price")[0].name,
    ).toBe("Northbridge Royal");
    expect(searchHotels(g, { ...filters, query: "Paris" }, "price")).toEqual(
      [],
    );
    expect(searchHotels(g, { ...filters, query: "  " }, "price")).toHaveLength(
      2,
    );
  });
  it("applies price, accessibility and refund conditions to the same room", () => {
    const g = defaultGroup(),
      h = g.catalog.hotels[0];
    const f = { ...filters, accessible: true, refundable: true };
    const rooms = matchingRooms(g, h, f);
    expect(rooms.length).toBeGreaterThan(0);
    expect(
      rooms.every((r) => r.stepFree && r.walkInShower && r.refundableUntil),
    ).toBe(true);
    expect(matchingRooms(g, h, { ...f, budget: 1 })).toEqual([]);
    expect(searchHotels(g, { ...filters, rooms: 10 }, "price")).toEqual([]);
  });
  it("accounts for active reservations and restores stock after cancellation", () => {
    const g = defaultGroup(),
      h = g.catalog.hotels[0],
      r = h.rooms.find((r) => r.id === "single")!;
    const s = {
      hotelId: h.id,
      rooms: [
        {
          roomId: r.id,
          guests: [
            {
              name: "Test Guest",
              birthDate: "1980-01-01",
              arrival: g.catalog.checkIn,
              departure: g.catalog.checkOut,
              breakfastDates: [],
            },
          ],
          discountId: "",
          extraBed: false,
        },
      ],
    };
    const before = remaining(g, h, r),
      quote = quoteGroup(g, s),
      order = confirmGroup(g, s, "browse-stock", quote.total);
    expect(remaining(g, h, r)).toBe(before - 1);
    cancelGroup(g, order.id);
    expect(remaining(g, h, r)).toBe(before);
  });
});
