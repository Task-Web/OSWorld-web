const paths = {
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 6v6l4 2',
  tag: 'M3 4h9l9 9-8 8-10-10z M8 8h.01',
  shield: 'M12 3l8 3v6c0 5-4 8-8 10-4-2-8-5-8-10V6z M8 12l3 3 5-6',
  car: 'M3 12l3-7h12l3 7v6H3z M3 12h18 M6 18v2m12-2v2 M7 15h1m8 0h1',
  headset: 'M4 14v-3a8 8 0 0 1 16 0v5a4 4 0 0 1-4 4h-3 M4 11h3v6H4a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1z M17 11h3v6h-3z',
  compass: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM15.5 8.5l-2 5-5 2 2-5z',
  city: 'M2 21h20 M4 21V7h7v14m0-18h8v18 M7 10v1m0 3v1m8-8v1m0 3v1m0 3v1',
  museum: 'M2 8l10-5 10 5z M5 11v6m5-6v6m4-6v6m5-6v6 M3 20h18',
  plane: 'M3 14l7-4V4a2 2 0 0 1 4 0v6l7 4v2l-7-2v4l2 2v1l-4-1-4 1v-1l2-2v-4l-7 2z',
  ticket: 'M3 6h18v4a2 2 0 0 0 0 4v4H3v-4a2 2 0 0 0 0-4z M15 8v1m0 3v1m0 3v1',
  dining: 'M4 3v5a3 3 0 0 0 6 0V3 M7 3v18 M18 3c-3 2-4 6-4 10h4m0-10v18',
};

export default function TravelIcon({ name, className }: { name: keyof typeof paths; className: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <path d={paths[name]} />
    </svg>
  );
}
