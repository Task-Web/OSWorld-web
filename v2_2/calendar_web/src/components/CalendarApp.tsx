"use client";

import React, { useState } from "react";
import { CalendarProvider, useCalendar } from "./CalendarProvider";
import Header from "./Header";
import Sidebar from "./Sidebar";
import MonthView from "./MonthView";
import WeekView from "./WeekView";
import AgendaView from "./AgendaView";
import EventModal from "./EventModal";
import EventPopover from "./EventPopover";
import type { CalendarEvent } from "@/lib/calendar-data";

function CalendarMain() {
  const { state, dispatch } = useCalendar();
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [selectedEvent, setSelectedEvent] = useState<CalendarEvent | null>(
    null
  );
  const [selectedDate, setSelectedDate] = useState<Date | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

  const [popoverEvent, setPopoverEvent] = useState<CalendarEvent | null>(null);
  const [popoverPosition, setPopoverPosition] = useState({ x: 0, y: 0 });

  const handleEventClick = (event: CalendarEvent, e?: React.MouseEvent) => {
    if (e) {
      const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
      setPopoverPosition({ x: rect.left + rect.width + 10, y: rect.top });
      setPopoverEvent(event);
    } else {
      setSelectedEvent(event);
      setIsModalOpen(true);
    }
  };

  const handleDateClick = (date: Date) => {
    setSelectedDate(date);
    setSelectedEvent(null);
    setIsModalOpen(true);
  };

  const handleCreateClick = () => {
    setSelectedDate(new Date());
    setSelectedEvent(null);
    setIsModalOpen(true);
  };

  const handleEditFromPopover = () => {
    setSelectedEvent(popoverEvent);
    setPopoverEvent(null);
    setIsModalOpen(true);
  };

  const handleDeleteFromPopover = () => {
    if (popoverEvent && confirm("Delete this event?")) {
      dispatch({ type: "DELETE_EVENT", payload: popoverEvent.id });
      setPopoverEvent(null);
    }
  };

  const filteredEvents = state.events.filter(
    (e) =>
      e.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (e.description &&
        e.description.toLowerCase().includes(searchQuery.toLowerCase())) ||
      (e.location &&
        e.location.toLowerCase().includes(searchQuery.toLowerCase()))
  );

  return (
    <div className="flex flex-col h-screen bg-white">
      <Header onSearch={setSearchQuery} />

      <div className="flex flex-1 overflow-hidden">
        <Sidebar onCreateEvent={handleCreateClick} />

        <main className="flex-1 overflow-hidden relative">
          {state.view === "month" && (
            <MonthView
              onEventClick={handleEventClick}
              onDateClick={handleDateClick}
            />
          )}
          {(state.view === "week" || state.view === "day") && (
            <WeekView
              onEventClick={handleEventClick}
              onDateClick={handleDateClick}
            />
          )}
          {state.view === "agenda" && (
            <AgendaView onEventClick={(ev) => handleEventClick(ev)} />
          )}

          {/* Search Results Overlay */}
          {searchQuery && (
            <div className="absolute top-0 right-0 w-80 bg-white shadow-xl border-l h-full z-20 p-4 overflow-y-auto">
              <h3 className="font-medium mb-4">Search Results</h3>
              {filteredEvents.length === 0 ? (
                <p className="text-sm text-gray-500">No events found.</p>
              ) : (
                <div className="space-y-2">
                  {filteredEvents.map((e) => (
                    <div
                      key={e.id}
                      onClick={() => {
                        setSelectedEvent(e);
                        setIsModalOpen(true);
                      }}
                      className="p-2 border rounded hover:bg-gray-50 cursor-pointer text-sm"
                    >
                      <div className="font-medium">{e.title}</div>
                      <div className="text-gray-500 text-xs">
                        {new Date(e.start).toLocaleDateString()}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </main>
      </div>

      <EventModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        event={selectedEvent}
        selectedDate={selectedDate}
      />

      <EventPopover
        event={popoverEvent}
        position={popoverPosition}
        onClose={() => setPopoverEvent(null)}
        onEdit={handleEditFromPopover}
        onDelete={handleDeleteFromPopover}
      />
    </div>
  );
}

export default function CalendarApp() {
  return (
    <CalendarProvider>
      <CalendarMain />
    </CalendarProvider>
  );
}
