"use client";

import React, { useState } from "react";
import { useCalendar } from "./CalendarProvider";
import { Plus, Eye, EyeOff, Trash2 } from "lucide-react";
import {
  format,
  startOfMonth,
  endOfMonth,
  eachDayOfInterval,
  isSameMonth,
  isSameDay,
  startOfWeek,
  endOfWeek,
} from "date-fns";
import clsx from "clsx";
import { generateId } from "@/lib/calendar-data";

export default function Sidebar({
  onCreateEvent,
}: {
  onCreateEvent: () => void;
}) {
  const { state, dispatch } = useCalendar();
  const [newCalName, setNewCalName] = useState("");
  const [isAddingCal, setIsAddingCal] = useState(false);

  const miniDate = new Date(state.currentDate);
  const monthStart = startOfMonth(miniDate);
  const monthEnd = endOfMonth(miniDate);
  const startDate = startOfWeek(monthStart);
  const endDate = endOfWeek(monthEnd);

  const calendarDays = eachDayOfInterval({ start: startDate, end: endDate });

  const handleAddCalendar = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCalName.trim()) return;

    dispatch({
      type: "ADD_CALENDAR",
      payload: {
        id: generateId(),
        name: newCalName,
        color: "bg-indigo-500",
        textColor: "text-white",
        visible: true,
        userId: state.user.id,
      },
    });
    setNewCalName("");
    setIsAddingCal(false);
  };

  return (
    <aside
      className={clsx(
        "w-64 flex-shrink-0 flex flex-col border-r border-google-border bg-white transition-all duration-300 overflow-y-auto",
        !state.sidebarOpen && "-ml-64"
      )}
    >
      <div className="p-4 flex-1">
        <button
          onClick={onCreateEvent}
          className="flex items-center gap-3 px-4 py-3 bg-white border border-google-border shadow-sm hover:shadow-md rounded-full transition-all mb-6"
        >
          <div className="w-8 h-8 rounded-full bg-gradient-to-br from-red-500 via-yellow-500 to-green-500 flex items-center justify-center">
            <Plus className="text-white" size={20} />
          </div>
          <span className="font-medium text-text-primary">Create</span>
        </button>

        {/* Mini Calendar */}
        <div className="mb-6">
          <div className="flex justify-between mb-2 pl-2">
            <span className="text-sm font-medium text-text-primary">
              {format(miniDate, "MMMM yyyy")}
            </span>
          </div>
          <div className="grid grid-cols-7 text-center text-xs mb-2 text-text-secondary">
            {["S", "M", "T", "W", "T", "F", "S"].map((d, i) => (
              <div key={`${d}-${i}`} className="h-6 flex items-center justify-center">
                {d}
              </div>
            ))}
          </div>
          <div className="grid grid-cols-7 text-center text-xs gap-y-1">
            {calendarDays.map((day, idx) => (
              <button
                key={idx}
                onClick={() =>
                  dispatch({
                    type: "SET_DATE",
                    payload: day.toISOString(),
                  })
                }
                className={clsx(
                  "h-7 w-7 rounded-full flex items-center justify-center mx-auto hover:bg-gray-100",
                  !isSameMonth(day, miniDate) && "text-gray-300",
                  isSameDay(day, new Date()) &&
                    "bg-primary text-white hover:bg-primary-hover",
                  isSameDay(day, miniDate) &&
                    !isSameDay(day, new Date()) &&
                    "bg-blue-100 text-primary"
                )}
              >
                {format(day, "d")}
              </button>
            ))}
          </div>
        </div>

        <div className="border-t border-google-border pt-4">
          <div className="flex items-center justify-between mb-2 px-2">
            <h3 className="text-sm font-medium text-text-primary">
              My calendars
            </h3>
            <button
              onClick={() => setIsAddingCal(!isAddingCal)}
              className="text-text-secondary hover:bg-gray-100 p-1 rounded"
            >
              <Plus size={16} />
            </button>
          </div>

          {isAddingCal && (
            <form onSubmit={handleAddCalendar} className="mb-2 px-2">
              <input
                autoFocus
                type="text"
                placeholder="New calendar name"
                className="w-full text-sm border border-google-border rounded p-1 mb-1"
                value={newCalName}
                onChange={(e) => setNewCalName(e.target.value)}
              />
            </form>
          )}

          <div className="space-y-1">
            {state.calendars.map((cal) => (
              <div
                key={cal.id}
                className="group flex items-center justify-between px-2 py-1 hover:bg-gray-100 rounded cursor-pointer"
              >
                <div
                  className="flex items-center gap-3 flex-1"
                  onClick={() =>
                    dispatch({ type: "TOGGLE_CALENDAR", payload: cal.id })
                  }
                >
                  <div
                    className={clsx(
                      "w-4 h-4 rounded border flex items-center justify-center",
                      cal.visible ? cal.color : "border-text-secondary"
                    )}
                  >
                    {cal.visible && (
                      <span className="text-white text-xs">&#10003;</span>
                    )}
                  </div>
                  <span className="text-sm text-text-primary truncate">
                    {cal.name}
                  </span>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      dispatch({ type: "TOGGLE_CALENDAR", payload: cal.id });
                    }}
                    className="p-1 text-gray-400 hover:text-gray-600"
                    title={cal.visible ? "Hide from calendar" : "Show on calendar"}
                    aria-label={cal.visible ? "Hide calendar" : "Show calendar"}
                  >
                    {cal.visible ? <Eye size={16} /> : <EyeOff size={16} />}
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      if (confirm("Delete calendar?"))
                        dispatch({
                          type: "DELETE_CALENDAR",
                          payload: cal.id,
                        });
                    }}
                    className="p-1 text-gray-400 hover:text-red-500 opacity-0 group-hover:opacity-100 transition-opacity"
                    title="Delete calendar"
                    aria-label="Delete calendar"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="mt-4 px-2 text-xs text-text-secondary border-t border-google-border pt-2">
            <p className="flex items-center gap-1 mb-2">
              <span className="font-medium">Tip:</span> Drag and drop events to
              reschedule.
            </p>
          </div>
        </div>
      </div>
    </aside>
  );
}
