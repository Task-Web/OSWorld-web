"use client";

import React, { useRef, useEffect } from "react";
import {
  X,
  MapPin,
  Edit2,
  Trash2,
  Calendar as CalendarIcon,
} from "lucide-react";
import { format } from "date-fns";
import { useCalendar } from "./CalendarProvider";
import type { CalendarEvent } from "@/lib/calendar-data";

interface EventPopoverProps {
  event: CalendarEvent | null;
  position: { x: number; y: number };
  onClose: () => void;
  onEdit: () => void;
  onDelete: () => void;
}

export default function EventPopover({
  event,
  position,
  onClose,
  onEdit,
  onDelete,
}: EventPopoverProps) {
  const popoverRef = useRef<HTMLDivElement>(null);
  const { state } = useCalendar();

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        popoverRef.current &&
        !popoverRef.current.contains(e.target as Node)
      ) {
        onClose();
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [onClose]);

  if (!event) return null;

  const calendar = state.calendars.find((c) => c.id === event.calendarId);

  const style: React.CSSProperties = {
    top: position.y,
    left: position.x,
  };

  if (typeof window !== "undefined") {
    if (position.x + 320 > window.innerWidth) {
      style.left = window.innerWidth - 340;
    }
    if (position.y + 200 > window.innerHeight) {
      style.top = window.innerHeight - 220;
    }
  }

  return (
    <div
      ref={popoverRef}
      style={style}
      className="fixed z-50 w-80 bg-white rounded-lg shadow-xl border border-gray-200"
    >
      <div className="flex items-center justify-between p-2 border-b border-gray-100 bg-gray-50 rounded-t-lg">
        <div className="flex gap-2">
          <button
            onClick={onEdit}
            className="p-1.5 hover:bg-gray-200 rounded text-gray-600"
            title="Edit"
          >
            <Edit2 size={16} />
          </button>
          <button
            onClick={onDelete}
            className="p-1.5 hover:bg-gray-200 rounded text-gray-600"
            title="Delete"
          >
            <Trash2 size={16} />
          </button>
        </div>
        <button
          onClick={onClose}
          className="p-1.5 hover:bg-gray-200 rounded text-gray-600"
        >
          <X size={18} />
        </button>
      </div>

      <div className="p-4 space-y-3">
        <div className="flex gap-3">
          <div
            className={`w-4 h-4 mt-1 rounded ${event.color || "bg-blue-500"}`}
          />
          <div>
            <h3 className="text-lg font-medium text-gray-900 leading-tight mb-1">
              {event.title || "(No title)"}
            </h3>
            <div className="text-sm text-gray-600">
              {format(new Date(event.start), "EEEE, MMMM d")}
              <br />
              {event.allDay
                ? "All day"
                : `${format(new Date(event.start), "h:mm a")} - ${format(
                    new Date(event.end),
                    "h:mm a"
                  )}`}
            </div>
          </div>
        </div>

        {event.location && (
          <div className="flex gap-3 text-sm text-gray-600">
            <MapPin size={16} className="mt-0.5" />
            <span>{event.location}</span>
          </div>
        )}

        {calendar && (
          <div className="flex gap-3 text-sm text-gray-600">
            <CalendarIcon size={16} className="mt-0.5" />
            <span>{calendar.name}</span>
          </div>
        )}

        {event.description && (
          <div className="flex gap-3 text-sm text-gray-600 mt-2 pl-7 border-l-2 border-gray-100 italic">
            {event.description}
          </div>
        )}
      </div>
    </div>
  );
}
