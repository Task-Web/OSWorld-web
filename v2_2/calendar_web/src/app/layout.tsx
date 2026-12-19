import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Calendar",
  description: "Calendar app with backend state management",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
