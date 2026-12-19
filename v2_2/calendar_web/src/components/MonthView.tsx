"use client";

import React from "react";
import { useCalendar } from "./CalendarProvider";
import {
  startOfMonth,
  endOfMonth,
  startOfWeek,
  endOfWeek,
  eachDayOfInterval,
  isSameMonth,
  isSameDay,
  format,
  isWithinInterval,
  addDays,
  addWeeks,
  addMonths as addMonthsFn,
  addYears,
} from "date-fns";
import clsx from "clsx";
import type { CalendarEvent } from "@/lib/calendar-data";

interface MonthViewProps {
  onEventClick: (event: CalendarEvent, e: React.MouseEvent) => void;
  onDateClick: (date: Date) => void;
}

export default function MonthView({ onEventClick, onDateClick }: MonthViewProps) {
  const { state, dispatch } = useCalendar();
  const currentDate = new Date(state.currentDate);

  const monthStart = startOfMonth(currentDate);
  const monthEnd = endOfMonth(currentDate);
  const startDate = startOfWeek(monthStart);
  const endDate = endOfWeek(monthEnd);

  const days = eachDayOfInterval({ start: startDate, end: endDate });

  const visibleCalendars = state.calendars
    .filter((c) => c.visible)
    .map((c) => c.id);
  const rawEvents = state.events.filter((e) =>
    visibleCalendars.includes(e.calendarId)
  );

  // Expand recurring events
  const events: CalendarEvent[] = [];
  rawEvents.forEach((event) => {
    events.push(event);

    if (event.recurring && event.recurring !== "none") {
      let currentEventDate = new Date(event.start);
      const viewEnd = addMonthsFn(endDate, 1);

      let i = 0;
      while (currentEventDate < viewEnd && i < 365) {
        i++;
        if (event.recurring === "daily")
          currentEventDate = addDays(currentEventDate, 1);
        else if (event.recurring === "weekly")
          currentEventDate = addWeeks(currentEventDate, 1);
        else if (event.recurring === "monthly")
          currentEventDate = addMonthsFn(currentEventDate, 1);
        else if (event.recurring === "yearly")
          currentEventDate = addYears(currentEventDate, 1);

        if (currentEventDate > viewEnd) break;

        const duration =
          new Date(event.end).getTime() - new Date(event.start).getTime();
        const instanceEnd = new Date(currentEventDate.getTime() + duration);

        events.push({
          ...event,
          id: `${event.id}_recur_${i}`,
          start: currentEventDate.toISOString(),
          end: instanceEnd.toISOString(),
          originalEventId: event.id,
        });
      }
    }
  });

  const getEventsForDay = (day: Date) => {
    return events.filter((event) => {
      const start = new Date(event.start);
      const end = new Date(event.end);
      return (
        isSameDay(day, start) ||
        (isWithinInterval(day, { start, end }) && !isSameDay(day, end))
      );
    });
  };

  const handleDragStart = (e: React.DragEvent, eventId: string) => {
    e.dataTransfer.setData("eventId", eventId);
    e.dataTransfer.effectAllowed = "move";
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  };

  const handleDrop = (e: React.DragEvent, day: Date) => {
    e.preventDefault();
    const eventId = e.dataTransfer.getData("eventId");
    if (eventId) {
      if (eventId.includes("_recur_")) {
        alert(
          "Cannot move a single instance of a recurring event in this mock."
        );
        return;
      }

      const event = state.events.find((ev) => ev.id === eventId);
      if (event) {
        const originalStart = new Date(event.start);
        const newStart = new Date(day);
        newStart.setHours(originalStart.getHours());
        newStart.setMinutes(originalStart.getMinutes());

        dispatch({
          type: "MOVE_EVENT",
          payload: { eventId, newStart: newStart.toISOString() },
        });
      }
    }
  };

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="grid grid-cols-7 border-b border-google-border">
        {["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"].map((day) => (
          <div
            key={day}
            className="py-2 text-center text-xs font-medium text-text-secondary"
          >
            {day}
          </div>
        ))}
      </div>
      <div className="flex-1 grid grid-cols-7 grid-rows-5 lg:grid-rows-6">
        {days.map((day) => {
          const dayEvents = getEventsForDay(day);
          const isToday = isSameDay(day, new Date());

          return (
            <div
              key={day.toString()}
              className={clsx(
                "border-b border-r border-google-border min-h-[100px] p-1 transition-colors hover:bg-gray-50 cursor-pointer",
                !isSameMonth(day, currentDate) && "bg-gray-50/50"
              )}
              onClick={() => onDateClick(day)}
              onDragOver={handleDragOver}
              onDrop={(e) => handleDrop(e, day)}
            >
              <div className="flex justify-center mb-1">
                <span
                  className={clsx(
                    "text-xs w-6 h-6 flex items-center justify-center rounded-full",
                    isToday ? "bg-primary text-white" : "text-text-primary",
                    !isSameMonth(day, currentDate) &&
                      !isToday &&
                      "text-text-secondary"
                  )}
                >
                  {format(day, "d")}
                </span>
              </div>

              <div className="space-y-1 overflow-hidden max-h-[90px]">
                {dayEvents.slice(0, 4).map((event) => (
                  <div
                    key={event.id}
                    draggable={!event.id.includes("_recur_")}
                    onDragStart={(e) =>
                      !event.id.includes("_recur_") &&
                      handleDragStart(e, event.id)
                    }
                    onClick={(e) => {
                      e.stopPropagation();
                      const targetEvent = event.originalEventId
                        ? state.events.find(
                            (ev) => ev.id === event.originalEventId
                          )
                        : event;
                      if (targetEvent) onEventClick(targetEvent, e);
                    }}
                    className={clsx(
                      "text-xs px-2 py-0.5 rounded truncate cursor-pointer bg-slate-100 text-slate-900 hover:bg-slate-200",
                      event.allDay && "font-medium"
                    )}
                  >
                    <span aria-hidden="true" className={clsx("inline-block align-middle w-2 h-2 mr-1 rounded-full", event.color || "bg-blue-500")} />
                    {!event.allDay &&
                      format(new Date(event.start), "HH:mm ")}{" "}
                    {event.title || "(No title)"}
                  </div>
                ))}
                {dayEvents.length > 4 && (
                  <div className="text-xs text-text-secondary pl-1 hover:text-text-primary">
                    {dayEvents.length - 4} more
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
