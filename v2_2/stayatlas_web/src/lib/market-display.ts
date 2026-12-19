const PHASE_LABELS: Record<string, string> = {
  ready: "Ready to book",
  booking: "Booking open",
  replanning: "Revision open",
  submitted: "Itinerary submitted",
};

const PHASE_FALLBACK_MESSAGES: Record<string, string> = {
  ready: "Booking session not started.",
  booking: "Booking session open.",
  replanning: "Initial review complete.",
  submitted: "Final itinerary submitted.",
};

const LEGACY_LEAK_RE = /teamchat|external inventory is now frozen/i;

export const QUOTE_HOLD_POLICY_TEXT =
  "Reviewing a quote temporarily holds its selected rooms for 3 minutes (up to 5 rooms held at one time under this group reference). Confirmed reservations retain their original booked terms.";

export function deskHoldKey(
  hold?: { expiresAt?: number; fingerprint?: string } | null,
): string {
  if (!hold) return "";
  return `${hold.expiresAt ?? ""}:${hold.fingerprint ?? ""}`;
}

export function deskCancelPreviewKey(
  preview?: { id?: string; token?: string } | null,
): string {
  if (!preview) return "";
  return `${preview.id ?? ""}:${preview.token ?? ""}`;
}

export function shouldAutoOpenDesk(
  prev: { holdKey: string; cancelPreviewKey: string },
  next: { holdKey: string; cancelPreviewKey: string },
): boolean {
  const hasNewHold = Boolean(next.holdKey) && next.holdKey !== prev.holdKey;
  const hasNewCancelPreview =
    Boolean(next.cancelPreviewKey) &&
    next.cancelPreviewKey !== prev.cancelPreviewKey;
  return hasNewHold || hasNewCancelPreview;
}

export type TransportResponseClassification =
  | { kind: "ok" }
  | { kind: "unavailable" }
  | { kind: "error"; message: string };

export function classifyTransportResponse(
  ok: boolean,
  isGet: boolean,
  payload: { available?: boolean; error?: string } | null | undefined,
): TransportResponseClassification {
  if (!ok) {
    return {
      kind: "error",
      message: payload?.error || "Unable to load travel",
    };
  }
  if (isGet && payload && payload.available === false) {
    return { kind: "unavailable" };
  }
  return { kind: "ok" };
}

export function phaseLabel(phase: string): string {
  return PHASE_LABELS[phase] || phase;
}

export function sanitizeMarketMessage(phase: string, message?: string): string {
  const trimmed = (message || "").trim();
  if (!trimmed || LEGACY_LEAK_RE.test(trimmed)) {
    return PHASE_FALLBACK_MESSAGES[phase] || "Group booking desk active.";
  }
  return trimmed;
}

export function formatPropertyCount(count: number): string {
  return `${count} ${count === 1 ? "property" : "properties"} found`;
}

export function formatFlightOptionCount(count: number): string {
  return `${count} flight ${count === 1 ? "option" : "options"}`;
}

export type PropertyPhoto = {
  id: string;
  label: string;
};

const PHOTO_BY_ID: Record<string, PropertyPhoto> = {
  exterior: { id: "exterior", label: "Building exterior" },
  double: { id: "double", label: "Double bedroom" },
  suite: { id: "suite", label: "Suite seating area" },
  accessible: { id: "accessible", label: "Accessible bedroom" },
  lounge: { id: "lounge", label: "Lounge" },
  breakfast: { id: "breakfast", label: "Breakfast service" },
};

const ROYAL_PHOTO_ORDER = [
  "double",
  "lounge",
  "breakfast",
  "suite",
  "accessible",
  "exterior",
];

const GARDENS_PHOTO_ORDER = [
  "exterior",
  "suite",
  "accessible",
  "breakfast",
  "lounge",
  "double",
];

export function propertyGalleryFor(hotelId: string): PropertyPhoto[] {
  const order = /gardens/i.test(hotelId)
    ? GARDENS_PHOTO_ORDER
    : ROYAL_PHOTO_ORDER;
  return order.map((id) => PHOTO_BY_ID[id]);
}

export function formatBedLabel(type: string, count: number): string {
  return `${count} ${type} bed${count === 1 ? "" : "s"}`;
}

export function formatRoomAvailability(left: number): string {
  if (left <= 0) return "Sold out";
  if (left === 1) return "Only 1 room left";
  return `${left} rooms left`;
}

export function filterPropertyAmenities(features: string[]): string[] {
  const unique = new Set(features);
  if (unique.has("En-suite bathroom")) unique.delete("Private en-suite bathroom");
  return [...unique].filter((f) => !/booking fee|non-refundable/i.test(f));
}

export function formatTransferTitle(kind: string): string {
  return kind
    .split(/[-_\s]+/)
    .filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(" ");
}

export function formatDisplayDate(iso: string): string {
  const parsed = Date.parse(`${iso}T12:00:00Z`);
  if (!Number.isFinite(parsed)) return iso;
  return new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(parsed));
}

export type CalendarDay = {
  iso: string;
  day: number;
  inRange: boolean;
  isEdge: boolean;
} | null;

export function buildStayCalendar(
  checkIn: string,
  checkOut: string,
): { monthLabel: string; days: CalendarDay[] } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(checkIn);
  if (!match) return null;
  const year = Number(match[1]);
  const monthIndex = Number(match[2]) - 1;
  const firstOfMonth = new Date(Date.UTC(year, monthIndex, 1));
  const monthLabel = new Intl.DateTimeFormat("en-GB", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(firstOfMonth);
  // Monday-first grid (0 = Mon ... 6 = Sun)
  const leadingBlanks = (firstOfMonth.getUTCDay() + 6) % 7;
  const daysInMonth = new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate();
  const days: CalendarDay[] = [];
  for (let i = 0; i < leadingBlanks; i++) days.push(null);
  for (let d = 1; d <= daysInMonth; d++) {
    const iso = `${year}-${String(monthIndex + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const isEdge = iso === checkIn || iso === checkOut;
    const inRange = iso >= checkIn && iso <= checkOut;
    days.push({ iso, day: d, inRange, isEdge });
  }
  return { monthLabel, days };
}
