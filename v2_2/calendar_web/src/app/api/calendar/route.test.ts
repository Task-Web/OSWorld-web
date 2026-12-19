import { beforeEach, describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { stateStore } from "@/lib/state-store";
import { GET as getControlState } from "@/app/api/state/route";
import { GET } from "./route";
import { POST } from "./actions/route";

const req = (path: string, method = "GET", body?: unknown) => new NextRequest(`http://localhost${path}`, {
  method, headers: body === undefined ? undefined : { "content-type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

describe("Calendar feature API", () => {
  beforeEach(async () => stateStore.getStorage().clear?.());

  it("hydrates a minimal events-only fixture without replacing it", async () => {
    const event = { id: "fixture-event", calendarId: "c1", title: "Fixture", start: "2026-07-24T01:00:00.000Z", end: "2026-07-24T02:00:00.000Z", allDay: false, location: "", description: "", guests: [], color: "bg-blue-500", recurring: "none", reminders: [] };
    await stateStore.replaceState("calendar-a", { data: { events: [event], evaluator_marker: "keep" } });
    const body = await (await GET(req("/api/calendar?cookie=calendar-a"))).json();
    expect(body.calendar.events).toEqual([event]);
    expect(body.calendar.calendars.length).toBeGreaterThan(0);
    expect(body.calendar.evaluator_marker).toBeUndefined();
    const control = await (await getControlState(req("/api/state?cookie=calendar-a"))).json();
    expect(control.state.data.evaluator_marker).toBe("keep");
    expect(control.state.data.events).toEqual([event]);
  });

  it("performs a narrow action and rejects arbitrary fields and identifiers", async () => {
    await GET(req("/api/calendar?cookie=calendar-a"));
    await stateStore.patchState("calendar-a", { evaluator_marker: "keep" });
    const success = await POST(req("/api/calendar/actions?cookie=calendar-a", "POST", { type: "TOGGLE_CALENDAR", payload: "c1" }));
    expect(success.status).toBe(200);
    expect((await success.json()).calendar.evaluator_marker).toBeUndefined();
    expect(await POST(req("/api/calendar/actions?cookie=calendar-a", "POST", { type: "TOGGLE_CALENDAR", payload: "missing" }))).toHaveProperty("status", 404);
    expect(await POST(req("/api/calendar/actions?cookie=calendar-a", "POST", { type: "SET_VIEW", payload: "week", evaluator_marker: true }))).toHaveProperty("status", 400);
    const control = await (await getControlState(req("/api/state?cookie=calendar-a"))).json();
    expect(control.state.data.calendars.find((item: { id: string }) => item.id === "c1").visible).toBe(false);
    const other = await (await GET(req("/api/calendar?cookie=calendar-b"))).json();
    expect(other.calendar.calendars.find((item: { id: string }) => item.id === "c1").visible).toBe(true);
  });
});
