import React from "react";

type IconProps = { size?: number; className?: string };

const base = (size: number, className?: string) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true as const,
  className,
});

export function BedIcon({ size = 18, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <path d="M3 7v11M3 14h18v4M21 14v-2a3 3 0 0 0-3-3h-7v5M7 11a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z" />
    </svg>
  );
}

export function PlaneIcon({ size = 18, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <path d="M17.8 19.2 16 11l3.5-3.5a2 2 0 0 0-2.8-2.8L13 8.2 4.8 6.4l-1.4 1.4 6.2 3.7-2.6 2.6-2.4-.5-1.1 1.1 3.3 1.9 1.9 3.3 1.1-1.1-.5-2.4 2.6-2.6 3.7 6.2 1.4-1.4Z" />
    </svg>
  );
}

export function CarIcon({ size = 18, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <path d="M5 17h14M6 17v2M18 17v2M4 13l1.5-5A2 2 0 0 1 7.4 6.5h9.2a2 2 0 0 1 1.9 1.5L20 13v4H4v-4Z" />
      <circle cx="7.5" cy="13.5" r="1" fill="currentColor" stroke="none" />
      <circle cx="16.5" cy="13.5" r="1" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function VehicleIcon({ kind }: { kind: "car" | "shuttle" | "van" | "accessible-van" }) {
  if (kind === "car") return <CarIcon size={24} />;
  if (kind === "shuttle") return (
    <svg {...base(24)}>
      <rect x="4" y="3" width="16" height="16" rx="3" />
      <path d="M4 12h16M12 3v9M7 16h1m8 0h1M6 19v2m12-2v2" />
    </svg>
  );
  return (
    <svg {...base(24)}>
      <path d="M2 17V6h13l6 6v5h-2m-6-11v6h8M7 17h7" />
      <circle cx="5" cy="17" r="2" /><circle cx="17" cy="17" r="2" />
      {kind === "accessible-van" ? <path d="M8 8v3h2l1 2M6 11a2 2 0 0 0 3 2" /> : <path d="M5 9h5v3H5z" />}
    </svg>
  );
}

export function BriefcaseIcon({ size = 17, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <rect x="3" y="7" width="18" height="13" rx="2" />
      <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18" />
    </svg>
  );
}

export function InfoIcon({ size = 17, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5M12 8h.01" />
    </svg>
  );
}

export function PinIcon({ size = 18, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <path d="M12 21s-6-5.3-6-10a6 6 0 1 1 12 0c0 4.7-6 10-6 10Z" />
      <circle cx="12" cy="11" r="2.2" />
    </svg>
  );
}

export function CalendarIcon({ size = 18, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <rect x="3" y="5" width="18" height="16" rx="2" />
      <path d="M16 3v4M8 3v4M3 10h18" />
    </svg>
  );
}

export function UserIcon({ size = 18, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <circle cx="12" cy="8" r="3.5" />
      <path d="M5 20a7 7 0 0 1 14 0" />
    </svg>
  );
}

export function ChevronDownIcon({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

export function HeartIcon({
  size = 18,
  filled = false,
  className,
}: IconProps & { filled?: boolean }) {
  return (
    <svg
      {...base(size, className)}
      fill={filled ? "currentColor" : "none"}
    >
      <path d="M12 20.5s-7.5-4.8-9.2-9.2A5.1 5.1 0 0 1 12 6.8a5.1 5.1 0 0 1 9.2 4.5c-1.7 4.4-9.2 9.2-9.2 9.2Z" />
    </svg>
  );
}

export function SortIcon({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <path d="M7 4v16M7 4 4 7M7 4l3 3M17 20V4M17 20l-3-3M17 20l3-3" />
    </svg>
  );
}

export function CheckIcon({ size = 14, className }: IconProps) {
  return (
    <svg {...base(size, className)}>
      <path d="m5 12.5 4.5 4.5L19 7.5" />
    </svg>
  );
}

export function EdinburghMapGraphic() {
  return (
    <svg
      className="map-svg"
      viewBox="0 0 260 160"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
    >
      <rect width="260" height="160" fill="#eef3e8" />
      {/* Princes Street Gardens & parkland */}
      <path d="M10 92 Q75 72 145 86 L150 116 Q72 112 8 122 Z" fill="#d4e8c9" />
      <path d="M168 18 L248 12 L252 62 L175 68 Z" fill="#dcecd2" />
      {/* Secondary street grid */}
      <g stroke="#ffffff" strokeWidth="4" strokeLinecap="round">
        <line x1="0" y1="42" x2="260" y2="32" />
        <line x1="0" y1="84" x2="260" y2="74" />
        <line x1="0" y1="132" x2="260" y2="122" />
        <line x1="56" y1="0" x2="48" y2="160" />
        <line x1="124" y1="0" x2="132" y2="160" />
        <line x1="196" y1="0" x2="188" y2="160" />
      </g>
      {/* Major road / North Bridge */}
      <path
        d="M-5 66 Q128 54 265 62"
        stroke="#f7e29c"
        strokeWidth="7"
        fill="none"
      />
      <path
        d="M148 -5 L154 165"
        stroke="#f7e29c"
        strokeWidth="6"
        fill="none"
      />
      {/* Subtle location pins */}
      <g transform="translate(152 46)">
        <circle r="7" fill="#003b95" stroke="#ffffff" strokeWidth="2" />
        <circle r="2.2" fill="#ffffff" />
      </g>
      <g transform="translate(76 112)">
        <circle r="7" fill="#006ce4" stroke="#ffffff" strokeWidth="2" />
        <circle r="2.2" fill="#ffffff" />
      </g>
    </svg>
  );
}
