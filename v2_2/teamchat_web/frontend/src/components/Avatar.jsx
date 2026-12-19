import { useState } from 'react';

const COLORS = ['#355C7D', '#665078', '#386B62', '#875A3B', '#5D6480', '#795569'];

function fallbackImage(name) {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const initials = Array.from(
    (Array.from(words[0] || '')[0] || '') + (words.length > 1 ? Array.from(words.at(-1))[0] : '')
  ).join('').toUpperCase().replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
  const hash = Array.from(name).reduce((value, char) => (value * 31 + char.codePointAt(0)) >>> 0, 0);
  const content = initials
    ? `<text x="32" y="33" text-anchor="middle" dominant-baseline="central" font-family="Arial, sans-serif" font-size="24" font-weight="600" fill="white">${initials}</text>`
    : '<circle cx="32" cy="23" r="10" fill="white"/><path d="M13 56a19 19 0 0 1 38 0" fill="white"/>';
  return `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64"><path fill="${COLORS[hash % COLORS.length]}" d="M0 0h64v64H0z"/>${content}</svg>`)}`;
}

// Keep an ordinary image element so existing avatar sizing and accessible names
// work in every view. The fallback is local, including when an image request fails.
export default function Avatar({ src, alt = '', ...props }) {
  const [failedSource, setFailedSource] = useState(null);
  const source = typeof src === 'string' ? src.trim() : '';
  const fallback = fallbackImage(alt || '');
  const showSource = source && failedSource !== source;

  return (
    <img
      {...props}
      src={showSource ? source : fallback}
      alt={alt}
      onError={() => {
        if (showSource) setFailedSource(source);
      }}
    />
  );
}
