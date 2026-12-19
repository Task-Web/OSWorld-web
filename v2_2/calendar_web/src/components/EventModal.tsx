"use client";

import React, { useState, useEffect, useRef } from "react";
import {
  X,
  Clock,
  MapPin,
  AlignLeft,
  Users,
  Bell,
  Trash2,
  Copy,
  Repeat,
} from "lucide-react";
import { useCalendar } from "./CalendarProvider";
import { generateId, MOCK_GUEST_USERS } from "@/lib/calendar-data";
import type { CalendarEvent } from "@/lib/calendar-data";

interface EventModalProps {
  isOpen: boolean;
  onClose: () => void;
  event: CalendarEvent | null;
  selectedDate: Date | null;
}

export default function EventModal({
  isOpen,
  onClose,
  event,
  selectedDate,
}: EventModalProps) {
  const { state, dispatch } = useCalendar();
  const [formData, setFormData] = useState({
    title: "",
    start: "",
    end: "",
    allDay: false,
    location: "",
    description: "",
    calendarId: "",
    guests: [] as string[],
    color: "bg-blue-500",
    recurring: "none",
    reminders: [] as { type: string; minutes: number }[],
  });

  const [guestInput, setGuestInput] = useState("");
  const [showUserPicker, setShowUserPicker] = useState(false);
  const pickerRef = useRef<HTMLDivElement>(null);
  const guestInputRef = useRef<HTMLInputElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const [pickerPos, setPickerPos] = useState({ top: 0, left: 0, width: 0 });

  // Convert Date to datetime-local input value (local time, not UTC)
  const toDatetimeLocal = (date: Date): string => {
    const offset = date.getTimezoneOffset();
    const local = new Date(date.getTime() - offset * 60 * 1000);
    return local.toISOString().slice(0, 16);
  };

  const updatePickerPosition = () => {
    if (guestInputRef.current) {
      const rect = guestInputRef.current.getBoundingClientRect();
      setPickerPos({
        top: rect.bottom + 4,
        left: rect.left,
        width: rect.width,
      });
    }
  };

  useEffect(() => {
    if (isOpen) {
      if (event) {
        setFormData({
          ...event,
          start: toDatetimeLocal(new Date(event.start)),
          end: toDatetimeLocal(new Date(event.end)),
          guests: event.guests || [],
          recurring: event.recurring || "none",
          reminders: event.reminders || [],
        });
      } else {
        const defaultStart = selectedDate
          ? new Date(selectedDate)
          : new Date();
        // If selectedDate has a specific hour (from week/day view), use it;
        // otherwise (from month view or no date), default to next hour from now
        if (!selectedDate || (defaultStart.getHours() === 0 && defaultStart.getMinutes() === 0)) {
          const now = new Date();
          defaultStart.setHours(now.getHours() + 1, 0, 0, 0);
        } else {
          defaultStart.setMinutes(0, 0, 0);
        }
        const defaultEnd = new Date(defaultStart);
        defaultEnd.setHours(defaultStart.getHours() + 1);

        setFormData({
          title: "",
          start: toDatetimeLocal(defaultStart),
          end: toDatetimeLocal(defaultEnd),
          allDay: false,
          location: "",
          description: "",
          calendarId: state.calendars[0]?.id || "",
          guests: [],
          color: "bg-blue-500",
          recurring: "none",
          reminders: [{ type: "popup", minutes: 10 }],
        });
      }
      setGuestInput("");
      setShowUserPicker(false);
    }
  }, [isOpen, event, selectedDate, state.calendars]);

  useEffect(() => {
    const handleClickOutside = (ev: MouseEvent) => {
      const target = ev.target as Node;
      if (
        pickerRef.current && !pickerRef.current.contains(target) &&
        dropdownRef.current && !dropdownRef.current.contains(target)
      ) {
        setShowUserPicker(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  if (!isOpen) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const newEvent: CalendarEvent = {
      ...formData,
      id: event ? event.id : generateId(),
      guests: formData.guests,
      start: new Date(formData.start).toISOString(),
      end: new Date(formData.end).toISOString(),
    };

    if (event) {
      dispatch({ type: "UPDATE_EVENT", payload: newEvent });
    } else {
      dispatch({ type: "ADD_EVENT", payload: newEvent });
    }
    onClose();
  };

  const handleDelete = () => {
    if (event && confirm("Are you sure you want to delete this event?")) {
      dispatch({ type: "DELETE_EVENT", payload: event.id });
      onClose();
    }
  };

  const handleDuplicate = () => {
    if (event) {
      const newEvent: CalendarEvent = {
        ...formData,
        id: generateId(),
        title: `${formData.title} (Copy)`,
        start: new Date(formData.start).toISOString(),
        end: new Date(formData.end).toISOString(),
        guests: formData.guests,
      };
      dispatch({ type: "ADD_EVENT", payload: newEvent });
      onClose();
    }
  };

  const addReminder = () => {
    setFormData({
      ...formData,
      reminders: [...formData.reminders, { type: "popup", minutes: 10 }],
    });
  };

  const removeReminder = (index: number) => {
    const newReminders = [...formData.reminders];
    newReminders.splice(index, 1);
    setFormData({ ...formData, reminders: newReminders });
  };

  const updateReminder = (index: number, field: string, value: string | number) => {
    const newReminders = [...formData.reminders];
    newReminders[index] = { ...newReminders[index], [field]: value };
    setFormData({ ...formData, reminders: newReminders });
  };

  const addGuest = (email: string) => {
    if (email && !formData.guests.includes(email)) {
      setFormData({
        ...formData,
        guests: [...formData.guests, email],
      });
    }
    setGuestInput("");
    setShowUserPicker(false);
  };

  const removeGuest = (email: string) => {
    setFormData({
      ...formData,
      guests: formData.guests.filter((g) => g !== email),
    });
  };

  const filteredUsers = MOCK_GUEST_USERS.filter(
    (user) =>
      !formData.guests.includes(user.email) &&
      (user.name.toLowerCase().includes(guestInput.toLowerCase()) ||
        user.email.toLowerCase().includes(guestInput.toLowerCase()))
  );

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
      <div className="bg-white rounded-lg shadow-xl w-full max-w-lg overflow-hidden">
        <div className="flex items-center justify-between px-4 py-2 bg-gray-50 border-b border-gray-100">
          <div className="flex gap-2">
            {event && (
              <>
                <button
                  onClick={handleDelete}
                  className="p-2 hover:bg-gray-200 rounded text-gray-600"
                  title="Delete"
                >
                  <Trash2 size={18} />
                </button>
                <button
                  onClick={handleDuplicate}
                  className="p-2 hover:bg-gray-200 rounded text-gray-600"
                  title="Duplicate"
                >
                  <Copy size={18} />
                </button>
              </>
            )}
          </div>
          <button
            onClick={onClose}
            className="p-2 hover:bg-gray-200 rounded text-gray-600"
          >
            <X size={20} />
          </button>
        </div>

        <form
          onSubmit={handleSubmit}
          className="p-6 space-y-4 max-h-[80vh] overflow-y-auto"
        >
          <input
            type="text"
            placeholder="Add title"
            required
            className="w-full text-2xl border-b-2 border-gray-200 focus:border-primary outline-none py-1"
            value={formData.title}
            onChange={(e) =>
              setFormData({ ...formData, title: e.target.value })
            }
          />

          <div className="flex items-start gap-4">
            <Clock className="text-gray-400 mt-2" size={20} />
            <div className="flex-1 space-y-2">
              <div className="flex items-center gap-2 flex-wrap">
                <input
                  type="datetime-local"
                  required
                  className="border rounded p-1 text-sm"
                  value={formData.start}
                  onChange={(e) =>
                    setFormData({ ...formData, start: e.target.value })
                  }
                />
                <span>-</span>
                <input
                  type="datetime-local"
                  required
                  className="border rounded p-1 text-sm"
                  value={formData.end}
                  onChange={(e) =>
                    setFormData({ ...formData, end: e.target.value })
                  }
                />
              </div>
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-2 text-sm text-gray-600">
                  <input
                    type="checkbox"
                    checked={formData.allDay}
                    onChange={(e) =>
                      setFormData({ ...formData, allDay: e.target.checked })
                    }
                  />
                  All day
                </label>

                <div className="flex items-center gap-2 text-sm text-gray-600">
                  <Repeat size={14} />
                  <select
                    className="border-none bg-transparent focus:ring-0 cursor-pointer"
                    value={formData.recurring}
                    onChange={(e) =>
                      setFormData({ ...formData, recurring: e.target.value })
                    }
                  >
                    <option value="none">Does not repeat</option>
                    <option value="daily">Daily</option>
                    <option value="weekly">Weekly</option>
                    <option value="monthly">Monthly</option>
                    <option value="yearly">Yearly</option>
                  </select>
                </div>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="w-5" />
            <select
              className="w-full border rounded p-2 text-sm"
              value={formData.calendarId}
              onChange={(e) =>
                setFormData({ ...formData, calendarId: e.target.value })
              }
            >
              {state.calendars.map((cal) => (
                <option key={cal.id} value={cal.id}>
                  {cal.name}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-4">
            <MapPin className="text-gray-400" size={20} />
            <input
              type="text"
              placeholder="Add location"
              className="w-full border-b border-gray-200 focus:border-primary outline-none py-1 text-sm"
              value={formData.location}
              onChange={(e) =>
                setFormData({ ...formData, location: e.target.value })
              }
            />
          </div>

          <div className="flex items-start gap-4">
            <Bell className="text-gray-400 mt-1" size={20} />
            <div className="flex-1 space-y-2">
              {formData.reminders.map((reminder, idx) => (
                <div key={idx} className="flex items-center gap-2 text-sm">
                  <select
                    className="border rounded p-1"
                    value={reminder.type}
                    onChange={(e) =>
                      updateReminder(idx, "type", e.target.value)
                    }
                  >
                    <option value="popup">Notification</option>
                    <option value="email">Email</option>
                  </select>
                  <input
                    type="number"
                    className="border rounded p-1 w-16"
                    value={reminder.minutes}
                    onChange={(e) =>
                      updateReminder(idx, "minutes", parseInt(e.target.value))
                    }
                  />
                  <span>minutes before</span>
                  <button
                    type="button"
                    onClick={() => removeReminder(idx)}
                    className="text-gray-400 hover:text-gray-600"
                  >
                    <X size={14} />
                  </button>
                </div>
              ))}
              <button
                type="button"
                onClick={addReminder}
                className="text-sm text-primary hover:text-primary-hover font-medium"
              >
                Add notification
              </button>
            </div>
          </div>

          <div className="flex items-start gap-4">
            <AlignLeft className="text-gray-400 mt-1" size={20} />
            <textarea
              placeholder="Add description"
              className="w-full border rounded p-2 text-sm h-24 resize-none focus:border-primary outline-none"
              value={formData.description}
              onChange={(e) =>
                setFormData({ ...formData, description: e.target.value })
              }
            />
          </div>

          <div className="flex items-start gap-4 relative" ref={pickerRef}>
            <Users className="text-gray-400 mt-1" size={20} />
            <div className="flex-1">
              <div className="flex flex-wrap gap-2 mb-2">
                {formData.guests.map((email) => (
                  <div
                    key={email}
                    className="flex items-center gap-1 bg-gray-100 rounded-full px-2 py-1 text-xs"
                  >
                    <img
                      src={
                        MOCK_GUEST_USERS.find((u) => u.email === email)
                          ?.avatar ||
                        `data:image/svg+xml;utf8,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32"><rect width="32" height="32" rx="16" fill="#4f46e5"/><text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" fill="#fff" font-family="sans-serif" font-size="14" font-weight="600">' + ((email || "U").replace(/[^a-zA-Z0-9]/g, "").slice(0, 1) || "U").toUpperCase() + '</text></svg>')}`
                      }
                      alt=""
                      className="w-4 h-4 rounded-full"
                    />
                    <span>
                      {MOCK_GUEST_USERS.find((u) => u.email === email)?.name ||
                        email}
                    </span>
                    <button
                      type="button"
                      onClick={() => removeGuest(email)}
                      className="text-gray-500 hover:text-gray-700"
                    >
                      <X size={12} />
                    </button>
                  </div>
                ))}
              </div>
              <input
                ref={guestInputRef}
                type="text"
                placeholder="Add guests"
                className="w-full border-b border-gray-200 focus:border-primary outline-none py-1 text-sm"
                value={guestInput}
                onChange={(e) => {
                  setGuestInput(e.target.value);
                  setShowUserPicker(true);
                  updatePickerPosition();
                }}
                onFocus={() => {
                  setShowUserPicker(true);
                  updatePickerPosition();
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && guestInput) {
                    e.preventDefault();
                    addGuest(guestInput);
                  }
                }}
              />

              {showUserPicker && (
                <div
                  ref={dropdownRef}
                  className="fixed bg-white border border-gray-200 rounded-lg shadow-lg max-h-48 overflow-y-auto z-[60]"
                  style={{
                    top: `${pickerPos.top}px`,
                    left: `${pickerPos.left}px`,
                    width: `${pickerPos.width}px`,
                  }}
                >
                  {filteredUsers.length > 0 ? (
                    filteredUsers.map((user) => (
                      <button
                        key={user.email}
                        type="button"
                        onClick={() => addGuest(user.email)}
                        className="w-full text-left px-3 py-2 hover:bg-gray-50 flex items-center gap-2 text-sm"
                      >
                        <img
                          src={user.avatar}
                          alt=""
                          className="w-6 h-6 rounded-full"
                        />
                        <div className="flex flex-col">
                          <span className="font-medium text-text-primary">
                            {user.name}
                          </span>
                          <span className="text-xs text-text-secondary">
                            {user.email}
                          </span>
                        </div>
                      </button>
                    ))
                  ) : guestInput ? (
                    <button
                      type="button"
                      onClick={() => addGuest(guestInput)}
                      className="w-full text-left px-3 py-2 hover:bg-gray-50 text-sm text-primary"
                    >
                      Add &quot;{guestInput}&quot;
                    </button>
                  ) : null}
                </div>
              )}
            </div>
          </div>

          <div className="flex justify-end pt-4">
            <button
              type="submit"
              className="px-6 py-2 bg-primary text-white rounded hover:bg-primary-hover font-medium"
            >
              Save
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
