import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "TravelHub",
  description: "Compare hotels, group stays, flights and travel options with transparent pricing on TravelHub.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
