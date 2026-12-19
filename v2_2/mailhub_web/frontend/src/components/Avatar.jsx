import React, { useState } from "react";

export default function Avatar({ src, name, alt = "", className }) {
  const [failed, setFailed] = useState(null);
  if (src && src !== failed) {
    return <img src={src} alt={alt} className={className} onError={() => setFailed(src)} />;
  }

  const initials = (name || "").trim().split(/\s+/).slice(0, 2)
    .map(word => Array.from(word)[0]).join("").toUpperCase();
  return (
    <span className={`${className} inline-flex shrink-0 items-center justify-center bg-slate-200 text-sm font-semibold text-slate-700`}
      role={alt ? "img" : undefined} aria-label={alt || undefined} aria-hidden={!alt}>
      {initials || "•"}
    </span>
  );
}
