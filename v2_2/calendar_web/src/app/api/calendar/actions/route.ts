import { NextRequest } from "next/server";
import { createResponseWithCookie, getUserId } from "@/lib/cookies";
import { stateStore } from "@/lib/state-store";
import { calendarReducer, isCalendarState, type CalendarAction } from "@/lib/calendar-actions";
import type { CalendarEvent, CalendarItem } from "@/lib/calendar-data";
import { projectCalendarState } from "@/lib/calendar-projection";

const EVENT_FIELDS = new Set([
  "id", "calendarId", "title", "start", "end", "allDay", "location", "description",
  "guests", "color", "recurring", "reminders", "originalEventId",
]);
const CALENDAR_FIELDS = new Set(["id", "name", "color", "textColor", "visible", "userId"]);

function bad(detail: string, userId: string, status = 400) {
  return createResponseWithCookie({ detail }, userId, status);
}

function exactObject(value: unknown, fields: Set<string>) {
  return !!value && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value as Record<string, unknown>).every((key) => fields.has(key));
}

function validEvent(value: unknown): value is CalendarEvent {
  if (!exactObject(value, EVENT_FIELDS)) return false;
  const event = value as Record<string, unknown>;
  return ["id", "calendarId", "title", "start", "end", "location", "description", "color", "recurring"].every(
    (key) => typeof event[key] === "string"
  ) && typeof event.allDay === "boolean" &&
    Array.isArray(event.guests) && event.guests.every((item) => typeof item === "string") &&
    Array.isArray(event.reminders) && event.reminders.every((item) =>
      exactObject(item, new Set(["type", "minutes"])) &&
      typeof (item as Record<string, unknown>).type === "string" &&
      typeof (item as Record<string, unknown>).minutes === "number"
    ) && !Number.isNaN(Date.parse(event.start as string)) && !Number.isNaN(Date.parse(event.end as string));
}

function validCalendar(value: unknown): value is CalendarItem {
  if (!exactObject(value, CALENDAR_FIELDS)) return false;
  const calendar = value as Record<string, unknown>;
  return ["id", "name", "color", "textColor", "userId"].every((key) => typeof calendar[key] === "string") &&
    typeof calendar.visible === "boolean";
}

export async function POST(request: NextRequest) {
  const userId = await getUserId(request);
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return bad("Invalid JSON body", userId);
  }
  if (!exactObject(body, new Set(["type", "payload"]))) return bad("Unknown request field", userId);
  const input = body as Record<string, unknown>;
  if (typeof input.type !== "string") return bad("Action type is required", userId);
  const current = await stateStore.getState(userId);
  if (!isCalendarState(current.data)) return bad("Calendar is not initialized", userId, 409);
  const state = projectCalendarState(current.data as Record<string, unknown>);
  let action: CalendarAction;

  switch (input.type) {
    case "SET_VIEW":
      if (!["month", "week", "agenda"].includes(input.payload as string)) return bad("Invalid calendar view", userId);
      action = { type: input.type, payload: input.payload as string };
      break;
    case "SET_DATE":
      if (typeof input.payload !== "string" || Number.isNaN(Date.parse(input.payload))) return bad("Invalid date", userId);
      action = { type: input.type, payload: input.payload };
      break;
    case "TOGGLE_SIDEBAR":
      if (input.payload !== undefined) return bad("Sidebar toggle takes no payload", userId);
      action = { type: input.type };
      break;
    case "ADD_EVENT": {
      if (!validEvent(input.payload)) return bad("Invalid event", userId);
      const event = input.payload;
      if (state.events.some((item) => item.id === event.id) ||
          !state.calendars.some((calendar) => calendar.id === event.calendarId)) return bad("Invalid event", userId);
      action = { type: input.type, payload: event };
      break;
    }
    case "UPDATE_EVENT": {
      if (!validEvent(input.payload)) return bad("Invalid event", userId);
      const event = input.payload;
      if (!state.events.some((item) => item.id === event.id)) return bad("Event not found", userId, 404);
      action = { type: input.type, payload: event };
      break;
    }
    case "DELETE_EVENT":
      if (typeof input.payload !== "string" || !state.events.some((event) => event.id === input.payload)) return bad("Event not found", userId, 404);
      action = { type: input.type, payload: input.payload };
      break;
    case "MOVE_EVENT": {
      const payload = input.payload;
      if (!exactObject(payload, new Set(["eventId", "newStart"]))) return bad("Invalid move", userId);
      const move = payload as Record<string, unknown>;
      if (typeof move.eventId !== "string" || typeof move.newStart !== "string" ||
          Number.isNaN(Date.parse(move.newStart)) || !state.events.some((event) => event.id === move.eventId)) {
        return bad("Event not found", userId, 404);
      }
      action = { type: input.type, payload: { eventId: move.eventId, newStart: move.newStart } };
      break;
    }
    case "TOGGLE_CALENDAR":
    case "DELETE_CALENDAR":
      if (typeof input.payload !== "string" || !state.calendars.some((calendar) => calendar.id === input.payload)) return bad("Calendar not found", userId, 404);
      action = { type: input.type, payload: input.payload };
      break;
    case "ADD_CALENDAR": {
      if (!validCalendar(input.payload)) return bad("Invalid calendar", userId);
      const calendar = input.payload;
      if (state.calendars.some((item) => item.id === calendar.id)) return bad("Invalid calendar", userId);
      action = { type: input.type, payload: calendar };
      break;
    }
    default:
      return bad("Unknown calendar action", userId);
  }

  const next = calendarReducer(state, action);
  const changed = Object.fromEntries(
    Object.keys(next)
      .filter((key) => JSON.stringify(state[key as keyof typeof state]) !== JSON.stringify(next[key as keyof typeof next]))
      .map((key) => [key, next[key as keyof typeof next]])
  );
  await stateStore.patchState(userId, changed, "Calendar state update");
  return createResponseWithCookie({ user_id: userId, calendar: next }, userId);
}
