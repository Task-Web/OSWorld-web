import type { ReactNode } from 'react';

// The existing middleware generates a fresh CSP nonce for each document. Static
// HTML cannot carry that request's nonce, so this page must render dynamically.
export const dynamic = 'force-dynamic';

export default function GroupStaysLayout({ children }: { children: ReactNode }) {
  return children;
}
