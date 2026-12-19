import { v4 as uuidv4 } from "uuid";
import { addHours, startOfToday, addDays, subDays } from "date-fns";

export const generateId = () => uuidv4();

export interface CalendarUser {
  id: string;
  username: string;
  email: string;
  avatar: string;
}

export interface CalendarItem {
  id: string;
  name: string;
  color: string;
  textColor: string;
  visible: boolean;
  userId: string;
}

export interface CalendarEvent {
  id: string;
  calendarId: string;
  title: string;
  start: string;
  end: string;
  allDay: boolean;
  location: string;
  description: string;
  guests: string[];
  color: string;
  recurring: string;
  reminders: { type: string; minutes: number }[];
  originalEventId?: string;
}

export interface CalendarSettings {
  weekStart: number;
  defaultDuration: number;
}

export interface CalendarState {
  user: CalendarUser;
  calendars: CalendarItem[];
  events: CalendarEvent[];
  view: string;
  currentDate: string;
  sidebarOpen: boolean;
  settings: CalendarSettings;
}

export const MOCK_USER: CalendarUser = {
  id: "u1",
  username: "Demo User",
  email: "demo@example.com",
  avatar: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='100' height='100' viewBox='0 0 100 100'><rect width='100' height='100' rx='20' fill='%232563eb'/><text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' fill='%23ffffff' font-family='sans-serif' font-size='40' font-weight='600'>ME</text></svg>",
};

export const DEFAULT_CALENDARS: CalendarItem[] = [
  {
    id: "c1",
    name: "Personal",
    color: "bg-blue-500",
    textColor: "text-white",
    visible: true,
    userId: "u1",
  },
  {
    id: "c2",
    name: "Work",
    color: "bg-green-500",
    textColor: "text-white",
    visible: true,
    userId: "u1",
  },
  {
    id: "c3",
    name: "Family",
    color: "bg-purple-500",
    textColor: "text-white",
    visible: true,
    userId: "u1",
  },
  {
    id: "c4",
    name: "Holidays",
    color: "bg-yellow-500",
    textColor: "text-white",
    visible: true,
    userId: "u1",
  },
];

export const MOCK_GUEST_USERS = [
  {
    email: "alice@example.com",
    name: "Alice Smith",
    avatar: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='50' height='50' viewBox='0 0 50 50'><rect width='50' height='50' rx='10' fill='%230284c7'/><text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' fill='%23ffffff' font-family='sans-serif' font-size='20' font-weight='600'>A</text></svg>",
  },
  {
    email: "bob@example.com",
    name: "Bob Jones",
    avatar: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='50' height='50' viewBox='0 0 50 50'><rect width='50' height='50' rx='10' fill='%23059669'/><text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' fill='%23ffffff' font-family='sans-serif' font-size='20' font-weight='600'>B</text></svg>",
  },
  {
    email: "charlie@example.com",
    name: "Charlie Brown",
    avatar: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='50' height='50' viewBox='0 0 50 50'><rect width='50' height='50' rx='10' fill='%23d97706'/><text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' fill='%23ffffff' font-family='sans-serif' font-size='20' font-weight='600'>C</text></svg>",
  },
  {
    email: "david@example.com",
    name: "David Lee",
    avatar: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='50' height='50' viewBox='0 0 50 50'><rect width='50' height='50' rx='10' fill='%237c3aed'/><text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' fill='%23ffffff' font-family='sans-serif' font-size='20' font-weight='600'>D</text></svg>",
  },
  {
    email: "eve@example.com",
    name: "Eve Wilson",
    avatar: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='50' height='50' viewBox='0 0 50 50'><rect width='50' height='50' rx='10' fill='%23dc2626'/><text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' fill='%23ffffff' font-family='sans-serif' font-size='20' font-weight='600'>E</text></svg>",
  },
];

export function generateMockEvents(): CalendarEvent[] {
  const today = startOfToday();

  return [
    {
      id: generateId(),
      calendarId: "c2",
      title: "Team Standup",
      start: addHours(today, 10).toISOString(),
      end: addHours(today, 11).toISOString(),
      allDay: false,
      location: "Conference Room A",
      description: "Daily sync with the team",
      guests: ["alice@example.com", "bob@example.com"],
      color: "bg-green-500",
      recurring: "none",
      reminders: [{ type: "popup", minutes: 10 }],
    },
    {
      id: generateId(),
      calendarId: "c1",
      title: "Lunch with Sarah",
      start: addHours(today, 12).toISOString(),
      end: addHours(today, 13).toISOString(),
      allDay: false,
      location: "Downtown Cafe",
      description: "",
      guests: [],
      color: "bg-blue-500",
      recurring: "none",
      reminders: [],
    },
    {
      id: generateId(),
      calendarId: "c3",
      title: "Family Dinner",
      start: addHours(today, 19).toISOString(),
      end: addHours(today, 21).toISOString(),
      allDay: false,
      location: "Home",
      description: "Pizza night",
      guests: [],
      color: "bg-purple-500",
      recurring: "none",
      reminders: [],
    },
    {
      id: generateId(),
      calendarId: "c2",
      title: "Project Review",
      start: addDays(addHours(today, 14), 1).toISOString(),
      end: addDays(addHours(today, 16), 1).toISOString(),
      allDay: false,
      location: "Zoom",
      description: "Q3 Review",
      guests: [],
      color: "bg-green-500",
      recurring: "none",
      reminders: [],
    },
    {
      id: generateId(),
      calendarId: "c4",
      title: "Vacation",
      start: subDays(today, 2).toISOString(),
      end: today.toISOString(),
      allDay: true,
      location: "Hawaii",
      description: "Relaxing",
      guests: [],
      color: "bg-yellow-500",
      recurring: "none",
      reminders: [],
    },
  ];
}

export function createDefaultCalendarState(): CalendarState {
  return {
    user: { ...MOCK_USER },
    calendars: DEFAULT_CALENDARS.map((c) => ({ ...c })),
    events: generateMockEvents(),
    view: "month",
    currentDate: new Date().toISOString(),
    sidebarOpen: true,
    settings: {
      weekStart: 0,
      defaultDuration: 60,
    },
  };
}
