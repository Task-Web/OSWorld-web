import type { GroupState } from "./commerce";
export type Hotel = GroupState["catalog"]["hotels"][number];
export type Room = Hotel["rooms"][number];
export type Filters = {
  query: string;
  refundable: boolean;
  accessible: boolean;
  budget: number;
  rooms: number;
};
export function remaining(group: GroupState, hotel: Hotel, room: Room) {
  return Math.max(
    0,
    room.inventory -
      group.orders
        .filter((o) => o.status === "confirmed" && o.quote.hotelId === hotel.id)
        .flatMap((o) => o.quote.lines)
        .filter((l) => l.roomId === room.id).length,
  );
}
export function matchingRooms(
  group: GroupState,
  hotel: Hotel,
  filters: Filters,
) {
  return hotel.rooms.filter(
    (r) =>
      remaining(group, hotel, r) > 0 &&
      (!filters.refundable || !!r.refundableUntil) &&
      (!filters.accessible || (r.stepFree && r.walkInShower)) &&
      r.stayPrice + r.mandatoryFee <= filters.budget,
  );
}
export function searchHotels(
  group: GroupState,
  filters: Filters,
  sort: string,
) {
  const query = filters.query.trim().toLowerCase();
  return group.catalog.hotels
    .filter(
      (h) =>
        (!query ||
          group.catalog.city.toLowerCase().includes(query) ||
          h.name.toLowerCase().includes(query)) &&
        matchingRooms(group, h, filters).reduce(
          (n, r) => n + remaining(group, h, r),
          0,
        ) >= filters.rooms,
    )
    .sort((a, b) =>
      sort === "name"
        ? a.name.localeCompare(b.name)
        : Math.min(
            ...matchingRooms(group, a, filters).map(
              (r) => r.stayPrice + r.mandatoryFee,
            ),
          ) -
          Math.min(
            ...matchingRooms(group, b, filters).map(
              (r) => r.stayPrice + r.mandatoryFee,
            ),
          ),
    );
}
