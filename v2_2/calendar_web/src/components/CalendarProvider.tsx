"use client";

import React, {
  createContext,
  useContext,
  useReducer,
  useEffect,
  useRef,
  useCallback,
  useState,
} from "react";
import { useCookieOverride } from "@/hooks/use-cookie-override";
import type { CalendarState } from "@/lib/calendar-data";
import { createDefaultCalendarState } from "@/lib/calendar-data";
import { calendarReducer, type CalendarAction } from "@/lib/calendar-actions";

interface CalendarContextValue {
  state: CalendarState;
  dispatch: (action: CalendarAction) => void;
  originalState: CalendarState;
}
const CalendarContext = createContext<CalendarContextValue | null>(null);
const initialState = createDefaultCalendarState();
const originalState = JSON.parse(JSON.stringify(initialState)) as CalendarState;

export function CalendarProvider({ children }: { children: React.ReactNode }) {
  const { ready } = useCookieOverride();
  const [calState, rawDispatch] = useReducer(calendarReducer, initialState);
  const [loaded, setLoaded] = useState(false);
  const initializedRef = useRef(false);
  const syncQueueRef = useRef(Promise.resolve());

  useEffect(() => {
    if (!ready || initializedRef.current) return;
    initializedRef.current = true;

    void (async () => {
      try {
        const response = await fetch((process.env.NEXT_PUBLIC_BASE_PATH || "") + "/api/calendar", { credentials: "include" });
        if (!response.ok) throw new Error("Failed to load calendar");
        const payload = await response.json();
        rawDispatch({ type: "REPLACE_STATE", payload: payload.calendar });
      } catch (error) {
        console.error("Failed to load calendar:", error);
      } finally {
        setLoaded(true);
      }
    })();
  }, [ready]);

  const dispatch = useCallback((action: CalendarAction) => {
    rawDispatch(action);
    if (action.type === "REPLACE_STATE") return;

    syncQueueRef.current = syncQueueRef.current
      .catch(() => undefined)
      .then(async () => {
        const response = await fetch((process.env.NEXT_PUBLIC_BASE_PATH || "") + "/api/calendar/actions", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(action),
        });
        if (!response.ok) throw new Error("Failed to save calendar action");
      })
      .catch((error) => {
        console.error("Failed to sync calendar:", error);
      });
  }, []);

  if (!ready || !loaded) return null;

  return (
    <CalendarContext.Provider value={{ state: calState, dispatch, originalState }}>
      {children}
    </CalendarContext.Provider>
  );
}

export function useCalendar() {
  const context = useContext(CalendarContext);
  if (!context) throw new Error("useCalendar must be used within CalendarProvider");
  return context;
}
