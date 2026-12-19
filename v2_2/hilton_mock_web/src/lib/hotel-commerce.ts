import type { HotelState, Room, Rate, Selection } from "./hotel";

export type Discount = {
  id: string;
  label: string;
  basisPoints: number;
  requires: "declaration" | "promotion" | "groupCode" | "corporateCode";
  code: string;
  rateIds: string[];
  terms: string;
};
export type Addon = {
  id: string;
  name: string;
  description: string;
  price: number;
  unit: "stay" | "room" | "room-night";
  refundable: boolean;
};
export type RoomQuote = {
  roomId: string;
  roomName: string;
  rateId: string;
  rateName: string;
  breakfast: boolean;
  discount: string;
  discountBps: number;
  nights: { date: string; base: number; amount: number }[];
  total: number;
  freeCancellationBefore: string | null;
  cancellationPenalty: "full" | "first-night";
};
export type Quote = {
  currency: "GBP";
  rooms: RoomQuote[];
  addons: { id: string; name: string; amount: number; refundable: boolean }[];
  total: number;
};
export function dates(arrival: string, departure: string) {
  const count = (Date.parse(departure) - Date.parse(arrival)) / 86400000;
  if (!Number.isInteger(count) || count < 1 || count > 30)
    throw Error("Invalid stay dates");
  return Array.from({ length: count }, (_, i) =>
    new Date(Date.parse(arrival) + i * 86400000).toISOString().slice(0, 10),
  );
}
export function availability(state: HotelState, room: Room) {
  return Math.min(
    ...dates(state.session.arrival, state.session.departure).map((date) => {
      const stock = room.calendar[date]?.inventory ?? 0;
      const booked = state.bookings
        .filter(
          (b) =>
            b.status === "confirmed" && b.arrival <= date && b.departure > date,
        )
        .reduce(
          (n, b) => n + b.selections.filter((s) => s.roomId === room.id).length,
          0,
        );
      return Math.max(0, stock - booked);
    }),
  );
}
export function roomQuote(
  state: HotelState,
  room: Room,
  rate: Rate,
  member = false,
): RoomQuote {
  const c = state.catalog;
  const s = state.session;
  let basisPoints = member ? c.memberDiscountBps : 0;
  let discount = member && basisPoints ? c.loyaltyName : "Standard rate";
  for (const d of c.discounts) {
    const qualifies =
      d.requires === "declaration"
        ? s.special.includes(d.label)
        : s[d.requires].trim().toUpperCase() === d.code.toUpperCase();
    if (
      qualifies &&
      (!d.rateIds.length || d.rateIds.includes(rate.id)) &&
      d.basisPoints > basisPoints
    ) {
      basisPoints = d.basisPoints;
      discount = d.label;
    }
  }
  const lines = dates(s.arrival, s.departure).map((date) => {
    const day = room.calendar[date];
    if (!day) throw Error("No published price for " + date);
    const base = Math.round(day.price * rate.factor);
    return {
      date,
      base,
      amount: Math.round((base * (10000 - basisPoints)) / 10000),
    };
  });
  return {
    roomId: room.id,
    roomName: room.name,
    rateId: rate.id,
    rateName: rate.name,
    breakfast: rate.breakfast,
    discount,
    discountBps: basisPoints,
    nights: lines,
    total: lines.reduce((n, x) => n + x.amount, 0),
    freeCancellationBefore: rate.refundable
      ? new Date(
          Date.parse(s.arrival) - rate.noticeDays * 86400000,
        ).toISOString()
      : null,
    cancellationPenalty: rate.cancellationPenalty,
  };
}
export function addonTotal(state: HotelState, addon: Addon) {
  const multiplier =
    addon.unit === "stay"
      ? 1
      : state.session.occupancy.length *
        (addon.unit === "room-night"
          ? dates(state.session.arrival, state.session.departure).length
          : 1);
  return addon.price * multiplier;
}
export function quote(state: HotelState): Quote {
  const rooms = state.session.selections
    .filter((x) => x.rateId)
    .map((x) => {
      const room = state.catalog.rooms.find((r) => r.id === x.roomId);
      const rate = state.catalog.rates.find((r) => r.id === x.rateId);
      if (!room || !rate) throw Error("Unknown room or rate");
      return roomQuote(state, room, rate, x.member);
    });
  const addons = state.session.addons.map((id) => {
    const a = state.catalog.addons.find((x) => x.id === id);
    if (!a) throw Error("Unknown add-on");
    return {
      id,
      name: a.name,
      amount: addonTotal(state, a),
      refundable: a.refundable,
    };
  });
  return {
    currency: "GBP",
    rooms,
    addons,
    total:
      rooms.reduce((n, r) => n + r.total, 0) +
      addons.reduce((n, a) => n + a.amount, 0),
  };
}
export function assertInventory(state: HotelState, selections: Selection[]) {
  for (const room of state.catalog.rooms) {
    if (
      selections.filter((x) => x.roomId === room.id).length >
      availability(state, room)
    )
      throw Error("Not enough rooms available for these dates: " + room.name);
  }
}
export function cancellationRefund(
  booking: HotelState["bookings"][number],
  asOf: string,
) {
  return (
    booking.quote.rooms.reduce((sum, r) => {
      const free =
        r.freeCancellationBefore &&
        Date.parse(asOf) < Date.parse(r.freeCancellationBefore);
      const fee = free
        ? 0
        : r.cancellationPenalty === "full"
          ? r.total
          : (r.nights[0]?.amount ?? 0);
      return sum + r.total - fee;
    }, 0) +
    booking.quote.addons.reduce(
      (sum, a) => sum + (a.refundable ? a.amount : 0),
      0,
    )
  );
}
