"use client";

import React from "react";
import { useCalendar } from "./CalendarProvider";
import { format, isSameDay, compareAsc } from "date-fns";
import clsx from "clsx";
import type { CalendarEvent } from "@/lib/calendar-data";

interface AgendaViewProps {
  onEventClick: (event: CalendarEvent) => void;
}

export default function AgendaView({ onEventClick }: AgendaViewProps) {
  const { state } = useCalendar();

  const visibleCalendars = state.calendars
    .filter((c) => c.visible)
    .map((c) => c.id);
  const events = state.events
    .filter((e) => visibleCalendars.includes(e.calendarId))
    .sort((a, b) => compareAsc(new Date(a.start), new Date(b.start)));

  const groupedEvents: Record<string, CalendarEvent[]> = events.reduce(
    (acc, event) => {
      const dateKey = format(new Date(event.start), "yyyy-MM-dd");
      if (!acc[dateKey]) acc[dateKey] = [];
      acc[dateKey].push(event);
      return acc;
    },
    {} as Record<string, CalendarEvent[]>
  );

  return (
    <div className="h-full overflow-y-auto bg-white p-4 max-w-4xl mx-auto">
      {Object.keys(groupedEvents).length === 0 ? (
        <div className="text-center text-gray-500 mt-10">
          No upcoming events found.
        </div>
      ) : (
        Object.keys(groupedEvents).map((dateKey) => {
          const date = new Date(dateKey);
          const dayEvents = groupedEvents[dateKey];
          const isToday = isSameDay(date, new Date());

          return (
            <div key={dateKey} className="flex gap-4 mb-6">
              <div className="w-24 flex-shrink-0 text-right pt-1">
                <div
                  className={clsx(
                    "text-xs font-medium uppercase",
                    isToday ? "text-primary" : "text-text-secondary"
                  )}
                >
                  {format(date, "EEE")}
                </div>
                <div
                  className={clsx(
                    "text-2xl font-normal",
                    isToday &&
                      "bg-primary text-white w-8 h-8 rounded-full flex items-center justify-center ml-auto"
                  )}
                >
                  {format(date, "d")}
                </div>
              </div>

              <div className="flex-1 space-y-2">
                {dayEvents.map((event) => (
                  <div
                    key={event.id}
                    onClick={() => onEventClick(event)}
                    className="flex items-center gap-4 p-3 rounded-lg hover:bg-gray-50 cursor-pointer border border-transparent hover:border-gray-200 transition-all"
                  >
                    <div
                      className={clsx(
                        "w-3 h-3 rounded-full flex-shrink-0",
                        event.color
                      )}
                    />
                    <div className="w-32 text-sm text-text-secondary">
                      {event.allDay
                        ? "All day"
                        : format(new Date(event.start), "h:mm a")}
                    </div>
                    <div className="flex-1">
                      <div className="font-medium text-text-primary">
                        {event.title || "(No title)"}
                      </div>
                      {event.location && (
                        <div className="text-xs text-text-secondary">
                          {event.location}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          );
        })
      )}
    </div>
  );
}
