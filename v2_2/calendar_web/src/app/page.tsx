import CalendarApp from "@/components/CalendarApp";
import SessionBoundary from "@/components/SessionBoundary";
export default function Home() { return <SessionBoundary><CalendarApp /></SessionBoundary>; }
