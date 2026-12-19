import type { ReactNode } from "react";
import "./style.css";
export const metadata = {
  title: "StayAtlas · Stays, flights and transfers",
  description:
    "Compare independent hotels, flights and airport transfers with transparent GBP pricing and clear cancellation terms.",
};
export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        {children}
        <footer>
          <strong>stayatlas ↗</strong>
          <span>Independent rates. Clear choices.</span>
          <small>
            Independent stays, flights and airport transfers · Transparent GBP
            pricing
          </small>
        </footer>
      </body>
    </html>
  );
}
