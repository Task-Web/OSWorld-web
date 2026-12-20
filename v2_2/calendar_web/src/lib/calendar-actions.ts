import { addMinutes, differenceInMinutes } from "date-fns";
import type { CalendarEvent, CalendarItem, CalendarState } from "./calendar-data";

export type CalendarAction =
  | { type: "SET_VIEW"; payload: string }
  | { type: "SET_DATE"; payload: string }
  | { type: "TOGGLE_SIDEBAR" }
  | { type: "ADD_EVENT"; payload: CalendarEvent }
  | { type: "UPDATE_EVENT"; payload: CalendarEvent }
  | { type: "DELETE_EVENT"; payload: string }
  | { type: "MOVE_EVENT"; payload: { eventId: string; newStart: string } }
  | { type: "TOGGLE_CALENDAR"; payload: string }
  | { type: "ADD_CALENDAR"; payload: CalendarItem }
  | { type: "DELETE_CALENDAR"; payload: string }
  | { type: "REPLACE_STATE"; payload: CalendarState };

export function calendarReducer(state: CalendarState, action: CalendarAction): CalendarState {
  switch (action.type) {
    case "SET_VIEW":
      return { ...state, view: action.payload };
    case "SET_DATE":
      return { ...state, currentDate: action.payload };
    case "TOGGLE_SIDEBAR":
      return { ...state, sidebarOpen: !state.sidebarOpen };
    case "ADD_EVENT":
      return { ...state, events: [...state.events, action.payload] };
    case "UPDATE_EVENT":
      return { ...state, events: state.events.map((event) => event.id === action.payload.id ? action.payload : event) };
    case "DELETE_EVENT":
      return { ...state, events: state.events.filter((event) => event.id !== action.payload) };
    case "MOVE_EVENT": {
      const event = state.events.find((item) => item.id === action.payload.eventId);
      if (!event) return state;
      const duration = differenceInMinutes(new Date(event.end), new Date(event.start));
      const start = new Date(action.payload.newStart);
      const end = addMinutes(start, duration);
      return {
        ...state,
        events: state.events.map((item) =>
          item.id === event.id ? { ...item, start: start.toISOString(), end: end.toISOString() } : item
        ),
      };
    }
    case "TOGGLE_CALENDAR":
      return { ...state, calendars: state.calendars.map((calendar) => calendar.id === action.payload ? { ...calendar, visible: !calendar.visible } : calendar) };
    case "ADD_CALENDAR":
      return { ...state, calendars: [...state.calendars, action.payload] };
    case "DELETE_CALENDAR":
      return { ...state, calendars: state.calendars.filter((calendar) => calendar.id !== action.payload) };
    case "REPLACE_STATE":
      return { ...action.payload };
  }
}

export function isCalendarState(data: unknown): data is CalendarState {
  return !!data && typeof data === "object" &&
    Array.isArray((data as CalendarState).events) &&
    Array.isArray((data as CalendarState).calendars) &&
    !!(data as CalendarState).user && typeof (data as CalendarState).user === "object";
}
