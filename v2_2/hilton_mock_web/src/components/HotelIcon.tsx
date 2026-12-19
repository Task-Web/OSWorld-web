const paths = {
  chat: "M21 11a8 8 0 0 1-8 8H8l-5 3 1-6a8 8 0 0 1 7-13h2a8 8 0 0 1 8 8z M8 9h8m-8 4h5",
  suitcase: "M4 8h16v12H4z M9 8V4h6v4 M8 8v12m8-12v12",
  user: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21a8 8 0 0 1 16 0",
  wifi: "M2 8.5a16 16 0 0 1 20 0 M5.5 12a10.5 10.5 0 0 1 13 0 M9 15.5a5 5 0 0 1 6 0 M12 19h.01",
  smokeFree: "M3 3l18 18 M3 15h9m4 0h5v3h-2m-4 0H3v-3 M16 4c-2 4 4 3 2 7m2-8c-1 3 3 4 1 8",
  restaurant: "M4 3v5a3 3 0 0 0 6 0V3 M7 3v18 M18 3c-3 2-4 6-4 10h4m0-10v18",
  connecting: "M3 20V4h7v16z M14 20V4h7v16z M7 12h.1m9 0h.1",
  key: "M12 8a4 4 0 1 0-3 4l8 8h4v-4h-3v-3h-3z M7 7h.01",
  concierge: "M4 16a8 8 0 0 1 16 0z M2 20h20 M12 8V5m-2 0h4",
  lounge: "M6 12V7a3 3 0 0 1 3-3h6a3 3 0 0 1 3 3v5 M3 11h4v4h10v-4h4v8H3z M6 19v2m12-2v2",
  crib: "M3 7v14m18-14v14 M3 9h18v8H3z M7 9v8m5-8v8m5-8v8",
  service: "M3 7h13v8H3z M3 18h15l2-14h2 M6 21h.1m10 0h.1",
  meeting: "M3 5h18v12H3z M12 17v3m-4 2 4-2 4 2 M7 12l3-3 3 2 4-4",
  prohibited: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM5.6 5.6l12.8 12.8",
  parking: "M3 3h18v18H3z M10 17V7h3a3 3 0 0 1 0 6h-3",
  family: "M12 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM3 20v-2a6 6 0 0 1 12 0v2 M20 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM17 15a4 4 0 0 1 5 4",
  shuttle: "M3 5h15l3 5v7H3z M3 11h18m-12-6v6m5-6v6 M8 18a2 2 0 1 1-4 0m15 0a2 2 0 1 1-4 0",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 11v6m0-10h.01",
};

export function HotelIcon({ name, size = 24 }: { name: keyof typeof paths; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
      fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={paths[name]} />
    </svg>
  );
}

const amenities: [RegExp, keyof typeof paths][] = [
  [/pets not allowed|no pets|no (?:airport )?shuttle|no (?:on-site )?parking/i, "prohibited"],
  [/wi-?fi/i, "wifi"],
  [/non-smoking|no smoking|smoke-free/i, "smokeFree"],
  [/restaurant/i, "restaurant"],
  [/connecting rooms/i, "connecting"],
  [/digital key/i, "key"],
  [/concierge/i, "concierge"],
  [/lounge/i, "lounge"],
  [/crib/i, "crib"],
  [/room service/i, "service"],
  [/meeting rooms/i, "meeting"],
  [/parking/i, "parking"],
  [/family rooms/i, "family"],
  [/shuttle/i, "shuttle"],
];

export function AmenityIcon({ label }: { label: string }) {
  const match = amenities.find(([pattern]) => pattern.test(label));
  return <HotelIcon name={match?.[1] ?? "info"} />;
}
