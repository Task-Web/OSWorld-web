"use client";

import React, { useRef, useEffect } from "react";
import { useCalendar } from "./CalendarProvider";
import {
  startOfWeek,
  endOfWeek,
  eachDayOfInterval,
  format,
  isSameDay,
  startOfDay,
  endOfDay,
  differenceInMinutes,
} from "date-fns";
import clsx from "clsx";
import type { CalendarEvent } from "@/lib/calendar-data";

interface WeekViewProps {
  onEventClick: (event: CalendarEvent, e: React.MouseEvent) => void;
  onDateClick: (date: Date) => void;
}

export default function WeekView({ onEventClick, onDateClick }: WeekViewProps) {
  const { state, dispatch } = useCalendar();
  const currentDate = new Date(state.currentDate);
  const scrollRef = useRef<HTMLDivElement>(null);

  let viewStartDate: Date, viewEndDate: Date;
  if (state.view === "day") {
    viewStartDate = startOfDay(currentDate);
    viewEndDate = endOfDay(currentDate);
  } else {
    viewStartDate = startOfWeek(currentDate);
    viewEndDate = endOfWeek(currentDate);
  }

  const days = eachDayOfInterval({ start: viewStartDate, end: viewEndDate });

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = 480;
    }
  }, []);

  const visibleCalendars = state.calendars
    .filter((c) => c.visible)
    .map((c) => c.id);
  const events = state.events.filter((e) =>
    visibleCalendars.includes(e.calendarId)
  );

  const timeSlots: number[] = [];
  for (let i = 0; i < 24; i++) {
    timeSlots.push(i);
  }

  const getEventStyle = (event: CalendarEvent, dayStart: Date) => {
    const start = new Date(event.start);
    const end = new Date(event.end);

    const startMinutes = differenceInMinutes(start, dayStart);
    const durationMinutes = differenceInMinutes(end, start);

    return {
      top: `${(startMinutes / 60) * 60}px`,
      height: `${Math.max((durationMinutes / 60) * 60, 20)}px`,
      left: "4px",
      right: "2px",
    };
  };

  const handleDragStart = (e: React.DragEvent, eventId: string) => {
    e.dataTransfer.setData("eventId", eventId);
    e.dataTransfer.effectAllowed = "move";
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  };

  const handleDrop = (e: React.DragEvent, day: Date, hour: number) => {
    e.preventDefault();
    const eventId = e.dataTransfer.getData("eventId");
    if (eventId) {
      const event = state.events.find((ev) => ev.id === eventId);
      if (event) {
        const newStart = new Date(day);
        newStart.setHours(hour);
        newStart.setMinutes(0);

        dispatch({
          type: "MOVE_EVENT",
          payload: { eventId, newStart: newStart.toISOString() },
        });
      }
    }
  };

  return (
    <div className="flex flex-col h-full bg-white overflow-hidden">
      {/* Header */}
      <div className="flex border-b border-google-border ml-16 scrollbar-gutter-stable">
        {days.map((day) => {
          const isToday = isSameDay(day, new Date());
          return (
            <div
              key={day.toString()}
              className="flex-1 text-center py-2 border-l border-google-border first:border-l-0"
            >
              <div
                className={clsx(
                  "text-xs font-medium mb-1",
                  isToday ? "text-primary" : "text-text-secondary"
                )}
              >
                {format(day, "EEE")}
              </div>
              <div
                className={clsx(
                  "text-2xl w-10 h-10 mx-auto flex items-center justify-center rounded-full",
                  isToday
                    ? "bg-primary text-white"
                    : "text-text-primary hover:bg-gray-100 cursor-pointer"
                )}
                onClick={() => onDateClick(day)}
              >
                {format(day, "d")}
              </div>
            </div>
          );
        })}
      </div>

      {/* Grid */}
      <div className="flex-1 overflow-y-auto relative" ref={scrollRef}>
        <div className="flex relative min-h-[1440px]">
          {/* Time Labels */}
          <div className="w-16 flex-shrink-0 flex flex-col text-xs text-text-secondary text-right pr-2 bg-white sticky left-0 z-10 border-r border-google-border">
            {timeSlots.map((hour) => (
              <div key={hour} className="h-[60px] relative">
                <span className="absolute -top-2.5 bg-white pl-1">
                  {hour === 0
                    ? ""
                    : format(
                        new Date(new Date().setHours(hour, 0, 0, 0)),
                        "ha"
                      )}
                </span>
              </div>
            ))}
          </div>

          {/* Days Columns */}
          <div className="flex-1 flex relative">
            {/* Horizontal Grid Lines */}
            <div className="absolute inset-0 w-full pointer-events-none z-0">
              {timeSlots.map((hour) => (
                <div
                  key={hour}
                  className="h-[60px] border-b border-gray-100 w-full"
                />
              ))}
            </div>

            {days.map((day) => {
              const dayEvents = events.filter(
                (e) => isSameDay(new Date(e.start), day) && !e.allDay
              );
              const dayStartTime = startOfDay(day);

              return (
                <div
                  key={day.toString()}
                  className="flex-1 border-l border-gray-200 relative hover:bg-gray-50 first:border-l-0"
                >
                  {/* Drop zones for each hour */}
                  {timeSlots.map((hour) => (
                    <div
                      key={hour}
                      className="h-[60px] w-full absolute z-0"
                      style={{ top: `${hour * 60}px` }}
                      onDragOver={handleDragOver}
                      onDrop={(e) => handleDrop(e, day, hour)}
                      onClick={() => {
                        const newDate = new Date(day);
                        newDate.setHours(hour);
                        onDateClick(newDate);
                      }}
                    />
                  ))}

                  {dayEvents.map((event) => (
                    <div
                      key={event.id}
                      draggable
                      onDragStart={(e) => handleDragStart(e, event.id)}
                      onClick={(e) => {
                        e.stopPropagation();
                        onEventClick(event, e);
                      }}
                      style={getEventStyle(event, dayStartTime)}
                      className={clsx(
                        "absolute z-10 rounded px-2 py-1 text-xs text-white overflow-hidden cursor-pointer hover:brightness-95 border-white border shadow-sm transition-all",
                        event.color || "bg-blue-500"
                      )}
                    >
                      <div className="font-medium truncate">
                        {event.title || "(No title)"}
                      </div>
                      <div className="truncate">
                        {format(new Date(event.start), "h:mm a")} -{" "}
                        {event.location}
                      </div>
                    </div>
                  ))}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
