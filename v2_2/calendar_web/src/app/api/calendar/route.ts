import { NextRequest } from "next/server";
import { createResponseWithCookie, getUserId } from "@/lib/cookies";
import { stateStore } from "@/lib/state-store";
import { createDefaultCalendarState } from "@/lib/calendar-data";
import { projectCalendarState } from "@/lib/calendar-projection";

export async function GET(request: NextRequest) {
  const userId = await getUserId(request);
  const state = await stateStore.getState(userId);
  const defaults = createDefaultCalendarState();
  const seeded = state.data as Record<string, unknown>;
  const calendar = projectCalendarState(seeded);
  const missing = Object.fromEntries(
    Object.keys(defaults)
      .filter((key) => !Object.prototype.hasOwnProperty.call(seeded, key))
      .map((key) => [key, calendar[key as keyof typeof calendar]])
  );
  if (Object.keys(missing).length) {
    await stateStore.patchState(userId, missing, "Initialize calendar state");
  }
  return createResponseWithCookie({ user_id: userId, calendar }, userId);
}
