import type { Metadata } from "next";
import DeveloperToolsMonitor from "@/components/DeveloperToolsMonitor";
import "./globals.css";

export const metadata: Metadata = {
  title: "Northbridge Hotels",
  description: "Book direct with Northbridge Hotels for flexible rates, accessible rooms and group stays.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">
        <DeveloperToolsMonitor />
        {children}
      </body>
    </html>
  );
}
