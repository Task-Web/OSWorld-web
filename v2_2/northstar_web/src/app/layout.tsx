import type { Metadata } from "next";
import "./globals.css";
import "./workbench.css";
export const metadata: Metadata = {title:"Northstar Workbench",description:"Procurement, finance and monthly close"};
export default function RootLayout({children}:{children:React.ReactNode}) { return <html lang="en"><body>{children}</body></html>; }
