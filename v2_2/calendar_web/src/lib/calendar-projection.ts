import { createDefaultCalendarState, type CalendarState } from "./calendar-data";

export function projectCalendarState(value: Record<string, unknown>): CalendarState {
  const defaults = createDefaultCalendarState();
  return Object.fromEntries(
    Object.keys(defaults).map((key) => [
      key,
      structuredClone(
        Object.prototype.hasOwnProperty.call(value, key)
          ? value[key]
          : defaults[key as keyof CalendarState]
      ),
    ])
  ) as unknown as CalendarState;
}
