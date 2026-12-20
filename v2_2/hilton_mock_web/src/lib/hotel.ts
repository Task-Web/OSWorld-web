import { quote, assertInventory, cancellationRefund } from "./hotel-commerce";
import type { Discount, Addon, Quote } from "./hotel-commerce";
import { defaultContent, type HotelContent } from "./hotel-content";
export type ImageAsset = { src: string; alt: string };
export type Room = {
  id: string;
  name: string;
  category: string;
  sleeps: number;
  price: number; // Display fallback only; booking uses calendar prices.
  calendar: Record<string, { price: number; inventory: number }>;
  image: ImageAsset;
  features: string[];
  description: string;
};
export type Rate = {
  id: string;
  name: string;
  factor: number;
  breakfast: boolean;
  refundable: boolean;
  noticeDays: number;
  cancellationPenalty: "full" | "first-night";
};
export type Occupancy = { adults: number; children: number };
export type Selection = { roomId: string; rateId: string; member: boolean };
export type HotelState = {
  schemaVersion: 2;
  asOf: string;
  catalog: {
    id: string;
    brand: string;
    loyaltyName: string;
    memberDiscountBps: number;
    discounts: Discount[];
    addons: Addon[];
    exchangeRates: { GBP: number; USD: number; EUR: number };
    policies: Record<string, string>;
    content: HotelContent;
    name: string;
    address: string;
    images: ImageAsset[];
    rooms: Room[];
    rates: Rate[];
    amenities: string[];
  };
  session: {
    arrival: string;
    departure: string;
    occupancy: Occupancy[];
    special: string[];
    promotion: string;
    groupCode: string;
    corporateCode: string;
    currency: "GBP" | "USD" | "EUR";
    selections: Selection[];
    addons: string[];
    comments: string;
    guest: Record<string, string>;
    page: string;
    filters: string[];
    member: boolean;
    cookieConsent: boolean;
  };
  bookings: {
    id: string;
    created: string;
    status: "confirmed" | "cancelled";
    total: number;
    quote: Quote;
    occupancy: Occupancy[];
    comments: string;
    refund?: number;
    cancelledAt?: string;
    arrival: string;
    departure: string;
    selections: Selection[];
    guest: Record<string, string>;
  }[];
};
export const PAGES = [
  "home",
  "rooms",
  "hotel-info",
  "offers",
  "gallery",
  "hotel-location",
  "dining",
  "book/rooms",
  "book/rates",
  "book/customize",
  "book/payment",
  "confirmation",
  "stays",
];
export function defaultHotel(images: ImageAsset[]): HotelState {
  images = images.filter((image) => !/exterior/i.test(image.alt));
  const pic = (term: string) =>
    images.find((i) => i.alt.toLowerCase().includes(term.toLowerCase())) ||
    images[0] || { src: "", alt: term };
  const names = [
    "Double Guest Room",
    "Queen Guest Room",
    "Double Accessible Guest Room",
    "Two Double Bed Accessible Guest Room",
    "King Accessible Guest Room",
    "King Guest Room",
    "Two Double Bed Guest Room",
    "King Deluxe Room",
    "Queen Accessible Guest Room",
    "Two Double Bed Deluxe Room",
    "King Executive Room",
    "Queen Executive Room",
    "King Junior Suite",
  ];
  const prices = [
    36200, 36200, 36200, 36200, 36200, 37500, 37900, 41500, 41500, 43200, 44700,
    44700, 49900,
  ];
  return {
    schemaVersion: 2,
    asOf: "2027-04-01T12:00:00Z",
    catalog: {
      id: "northbridge-edinburgh",
      content: structuredClone(defaultContent),
      brand: "Northbridge Hotels",
      loyaltyName: "Northbridge Circle",
      memberDiscountBps: 500,
      exchangeRates: { GBP: 1, USD: 1.3, EUR: 1.17 },
      name: "Northbridge Grand Edinburgh",
      address: "8 Lantern Square, Edinburgh, United Kingdom",
      discounts: [
        {
          id: "senior",
          label: "Senior rate",
          basisPoints: 1200,
          requires: "declaration",
          code: "",
          rateIds: ["flex", "breakfast"],
          terms:
            "At least one staying guest per discounted room must be aged 80 or older. Eligibility is self-declared; ID is checked at check-in.",
        },
        {
          id: "military",
          label: "Government and military rates",
          basisPoints: 1500,
          requires: "declaration",
          code: "",
          rateIds: ["flex"],
          terms:
            "A staying guest in each discounted room must be an active service member or veteran. Self-declaration; supporting ID required at check-in.",
        },
        {
          id: "aaa",
          label: "AAA rate",
          basisPoints: 700,
          requires: "declaration",
          code: "",
          rateIds: [],
          terms:
            "A staying guest in each room must hold current AAA or CAA membership.",
        },
        {
          id: "spring",
          label: "Spring city break",
          basisPoints: 1000,
          requires: "promotion",
          code: "SPRING10",
          rateIds: ["advance"],
          terms:
            "Use SPRING10 on Advance Purchase. Non-refundable. Discounts do not stack.",
        },
      ],
      addons: [
        {
          id: "early",
          name: "Early Check-In",
          description: "Check in at 12 pm.",
          price: 4453,
          unit: "stay",
          refundable: true,
        },
        {
          id: "late",
          name: "Late Check-Out",
          description: "Keep your room until 2 pm.",
          price: 4817,
          unit: "stay",
          refundable: true,
        },
        {
          id: "service-animal",
          name: "Traveling with a service animal",
          description: "Notify the hotel; no additional fee.",
          price: 0,
          unit: "stay",
          refundable: true,
        },
      ],
      policies: {
        "Fees and charges":
          "All GBP prices include taxes. Optional add-ons are itemized. Display currency conversions are approximate; reservations are billed in GBP.",
        "Families and kids":
          "Children count toward room capacity. Connecting rooms are subject to availability.",
        Parking: "No on-site parking. Public parking nearby.",
        Pets: "No pets. Service animals welcome.",
        Smoking: "This is a smoke-free property.",
        WiFi: "Complimentary WiFi in guest rooms and public areas.",
      },
      images,
      amenities: [
        "Free WiFi",
        "Non-smoking rooms",
        "On-site restaurant",
        "Connecting Rooms",
        "Digital Key",
        "Concierge",
        "Executive lounge",
        "Cribs",
        "Room service",
        "Meeting rooms",
        "Pets not allowed",
      ],
      rooms: names.map((name, i) => ({
        id: "room-" + i,
        name,
        category: name.includes("Accessible")
          ? "Accessible"
          : name.includes("Suite")
            ? "Suites"
            : name.includes("Executive")
              ? "Executive"
              : "Guest Rooms",
        sleeps: name.includes("Two Double") ? 4 : 2,
        price: prices[i],
        calendar: Object.fromEntries(
          Array.from({ length: 365 }, (_, day) => [
            new Date(Date.UTC(2027, 0, 1) + day * 86400000)
              .toISOString()
              .slice(0, 10),
            { price: prices[i], inventory: 4 },
          ]),
        ),
        image: pic(
          name.includes("Suite")
            ? "Junior Suite"
            : name.includes("Executive")
              ? "Executive King Room"
              : name.includes("Two Double")
                ? name.includes("Accessible")
                  ? "Two Beds Accessible"
                  : "Two Double Beds Guestroom"
                : name.includes("Accessible")
                  ? "Accessible Double Bedroom"
                  : name.includes("Queen")
                    ? "Queen Bedroom"
                    : name.includes("Deluxe")
                      ? "King Deluxe"
                      : name.includes("King")
                        ? "King Bedroom"
                        : "Guest Room",
        ),
        features: [
          "Workspace",
          ...(name.includes("Accessible")
            ? ["Mobility accessible", "Roll-in shower"]
            : []),
          ...(name.includes("Executive") || name.includes("Suite")
            ? ["Lounge access", "Mini refrigerator"]
            : []),
        ],
        description:
          "Relax in a spacious guest room with comfortable bedding, a work area and complimentary WiFi. Explore the room features below before choosing your stay.",
      })),
      rates: [
        {
          id: "flex",
          name: "Flexible Rate",
          factor: 1.2072,
          breakfast: false,
          refundable: true,
          cancellationPenalty: "first-night",
          noticeDays: 1,
        },
        {
          id: "semiflex",
          name: "Semi-Flex",
          factor: 1.1409,
          breakfast: false,
          refundable: true,
          cancellationPenalty: "first-night",
          noticeDays: 5,
        },
        {
          id: "advance",
          name: "Advance Purchase",
          factor: 1.0552,
          breakfast: false,
          refundable: false,
          cancellationPenalty: "full",
          noticeDays: 0,
        },
        {
          id: "breakfast",
          name: "Breakfast Included",
          factor: 1.3232,
          breakfast: true,
          refundable: true,
          cancellationPenalty: "first-night",
          noticeDays: 1,
        },
        {
          id: "semi-breakfast",
          name: "Semi-Flex Breakfast Included",
          factor: 1.2541,
          breakfast: true,
          refundable: true,
          cancellationPenalty: "first-night",
          noticeDays: 5,
        },
        {
          id: "advance-breakfast",
          name: "Advance Purchase Breakfast Included",
          factor: 1.1685,
          breakfast: true,
          refundable: false,
          cancellationPenalty: "full",
          noticeDays: 0,
        },
        {
          id: "points",
          name: "2X Points",
          factor: 1.221,
          breakfast: false,
          refundable: true,
          cancellationPenalty: "first-night",
          noticeDays: 1,
        },
      ],
    },
    session: {
      arrival: "2027-05-14",
      departure: "2027-05-17",
      occupancy: [{ adults: 2, children: 0 }],
      special: [],
      promotion: "",
      groupCode: "",
      corporateCode: "",
      currency: "GBP",
      selections: [],
      addons: [],
      comments: "",
      guest: {},
      page: "home",
      filters: [],
      member: false,
      cookieConsent: false,
    },
    bookings: [],
  };
}
export function nights(s: HotelState["session"]) {
  return Math.round(
    (Date.parse(s.departure) - Date.parse(s.arrival)) / 86400000,
  );
}
export function ratePrice(room: Room, rate: Rate, member = false) {
  return Math.round(room.price * rate.factor * (member ? 0.95 : 1));
}
export function total(s: HotelState) {
  return quote(s).total;
}

function obj(v: unknown): Record<string, unknown> {
  if (!v || typeof v !== "object" || Array.isArray(v))
    throw Error("Invalid action");
  return v as Record<string, unknown>;
}
function text(v: unknown, max = 200) {
  if (typeof v !== "string" || v.length > max) throw Error("Invalid text");
  return v;
}
function strings(v: unknown, allow: string[]) {
  if (
    !Array.isArray(v) ||
    v.some((x) => typeof x !== "string" || !allow.includes(x))
  )
    throw Error("Invalid selection");
  return [...new Set(v)] as string[];
}
function keys(o: Record<string, unknown>, allowed: string[]) {
  if (Object.keys(o).some((k) => !allowed.includes(k)))
    throw Error("Unknown field");
}
export function applyAction(current: HotelState, input: unknown): HotelState {
  const action = obj(input);
  const state = structuredClone(current);
  const s = state.session;
  const type = text(action.action, 32);
  const body = obj(action.payload ?? {});
  keys(action, ["action", "payload"]);
  switch (type) {
    case "stay": {
      keys(body, ["arrival", "departure", "occupancy"]);
      const arrival = text(body.arrival, 10),
        departure = text(body.departure, 10);
      for (const d of [arrival, departure])
        if (
          !/^\d{4}-\d{2}-\d{2}$/.test(d) ||
          !Number.isFinite(Date.parse(d)) ||
          new Date(d).toISOString().slice(0, 10) !== d
        )
          throw Error("Choose valid dates");
      const days = (Date.parse(departure) - Date.parse(arrival)) / 86400000;
      if (days < 1 || days > 30)
        throw Error("Choose a stay between 1 and 30 nights");
      if (arrival < state.asOf.slice(0, 10))
        throw Error("Check-in must not be in the past");
      if (
        !Array.isArray(body.occupancy) ||
        body.occupancy.length < 1 ||
        body.occupancy.length > 9
      )
        throw Error("Choose 1–9 rooms");
      s.occupancy = body.occupancy.map((v) => {
        const r = obj(v);
        keys(r, ["adults", "children"]);
        if (
          !Number.isInteger(r.adults) ||
          !Number.isInteger(r.children) ||
          (r.adults as number) < 1 ||
          (r.adults as number) > 4 ||
          (r.children as number) < 0 ||
          (r.children as number) > 3
        )
          throw Error("Invalid guest count");
        return { adults: r.adults as number, children: r.children as number };
      });
      s.arrival = arrival;
      s.departure = departure;
      s.selections = [];
      break;
    }
    case "special":
      keys(body, ["special", "promotion", "groupCode", "corporateCode"]);
      s.special = strings(
        body.special,
        state.catalog.discounts
          .filter((d) => d.requires === "declaration")
          .map((d) => d.label),
      );
      s.promotion = text(body.promotion, 60);
      s.groupCode = text(body.groupCode ?? "", 60);
      s.corporateCode = text(body.corporateCode ?? "", 60);
      break;
    case "currency":
      keys(body, ["currency"]);
      if (!["GBP", "USD", "EUR"].includes(String(body.currency)))
        throw Error("Invalid currency");
      s.currency = body.currency as typeof s.currency;
      break;
    case "room": {
      keys(body, ["roomId", "index"]);
      const index = Number(body.index);
      const room = state.catalog.rooms.find((r) => r.id === body.roomId);
      if (
        !room ||
        !Number.isInteger(index) ||
        index < 0 ||
        index >= s.occupancy.length ||
        index > s.selections.length
      )
        throw Error("Invalid room");
      const guests = s.occupancy[index];
      if (room.sleeps < guests.adults + guests.children)
        throw Error("This room cannot accommodate the selected guests");
      s.selections = s.selections.slice(0, index);
      s.selections.push({ roomId: room.id, rateId: "", member: false });
      assertInventory(state, s.selections);
      s.page = "book/rates";
      break;
    }
    case "rate": {
      keys(body, ["rateId", "member"]);
      if (
        !state.catalog.rates.some((r) => r.id === body.rateId) ||
        !s.selections.length ||
        typeof body.member !== "boolean"
      )
        throw Error("Choose a room first");
      s.selections[s.selections.length - 1].rateId = String(body.rateId);
      quote(state); // Require a published price on every night.
      s.member = body.member;
      s.selections[s.selections.length - 1].member = body.member;
      s.page =
        s.selections.length < s.occupancy.length
          ? "book/rooms"
          : "book/customize";
      break;
    }
    case "customize":
      keys(body, ["addons", "comments"]);
      s.addons = strings(
        body.addons,
        state.catalog.addons.map((a) => a.id),
      );
      s.comments = text(body.comments, 130);
      break;
    case "guest":
      keys(body, ["guest"]);
      {
        const g = obj(body.guest);
        keys(g, [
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
        ]);
        s.guest = {
          ...s.guest,
          ...Object.fromEntries(
            Object.entries(g).map(([k, v]) => [k, text(v, 160)]),
          ),
        };
      }
      break;
    case "navigate":
      keys(body, ["page"]);
      if (!PAGES.includes(String(body.page))) throw Error("Unknown page");
      s.page = String(body.page);
      break;
    case "filters":
      keys(body, ["filters"]);
      s.filters = strings(
        body.filters,
        state.catalog.rooms.map((r) => r.category),
      );
      break;
    case "consent":
      keys(body, []);
      s.cookieConsent = true;
      break;
    case "book": {
      keys(body, ["expectedTotal", "requestId"]);
      const id = text(body.requestId, 80);
      if (!/^[\w-]{8,80}$/.test(id)) throw Error("Invalid request ID");
      if (state.bookings.some((b) => b.id === id)) {
        if (
          state.bookings.find((b) => b.id === id)!.total !== body.expectedTotal
        )
          throw Error("Request ID already used for a different total");
        s.page = "confirmation";
        break;
      }
      if (
        s.selections.length !== s.occupancy.length ||
        s.selections.some((x) => !x.rateId)
      )
        throw Error("Complete all rooms and rates");
      if (
        !s.guest.firstName?.trim() ||
        !s.guest.lastName?.trim() ||
        !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.guest.email ?? "")
      )
        throw Error("Enter your guest details");
      if (s.arrival < state.asOf.slice(0, 10))
        throw Error("Check-in must not be in the past");
      assertInventory(state, s.selections);
      if (body.expectedTotal !== total(state))
        throw Error("Price changed. Review the total.");
      state.bookings.push({
        id,
        created: state.asOf,
        status: "confirmed",
        total: total(state),
        quote: quote(state),
        occupancy: structuredClone(s.occupancy),
        comments: s.comments,
        arrival: s.arrival,
        departure: s.departure,
        selections: structuredClone(s.selections),
        guest: structuredClone(s.guest),
      });
      s.page = "confirmation";
      break;
    }
    case "cancel":
      keys(body, ["id"]);
      {
        const b = state.bookings.find((b) => b.id === body.id);
        if (!b) throw Error("Reservation not found");
        if (b.status === "confirmed") {
          b.refund = cancellationRefund(b, state.asOf);
          b.cancelledAt = state.asOf;
          b.status = "cancelled";
        }
        s.page = "stays";
      }
      break;
    default:
      throw Error("Unknown action");
  }
  return state;
}
