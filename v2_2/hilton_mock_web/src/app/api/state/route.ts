import { NextRequest } from "next/server";
import { getUserId, createResponseWithCookie } from "@/lib/cookies";
import { stateStore, deepMerge } from "@/lib/state-store";
import { fileStore } from "@/lib/file-store";
import { StateResponse, StateRequest, StatePatchRequest } from "@/lib/types";

import { parseHotel } from "@/lib/hotel-schema";
import { readGroupState } from "@/lib/group-booking";
import { withUserLock } from "@/lib/user-lock";

// GET /api/state - Retrieve current user state
async function handleGET(request: NextRequest, userId: string) {
  const state = await stateStore.getState(userId);

  const response: StateResponse = {
    user_id: userId,
    state,
  };

  return createResponseWithCookie(response, userId);
}

// PUT /api/state - Replace entire state
async function handlePUT(request: NextRequest, userId: string) {
  let payload: StateRequest;
  try {
    payload = await request.json();
  } catch {
    return createResponseWithCookie(
      { detail: "Invalid JSON body" },
      userId,
      400,
    );
  }

  const nextState: {
    data: Record<string, unknown>;
    note: string | null;
    meta?: StateRequest["meta"];
  } = {
    data: payload.data || {},
    note: payload.note ?? null,
  };

  if (payload.meta) {
    nextState.meta = payload.meta;
  }

  if (nextState.data.hotel !== undefined) parseHotel(nextState.data.hotel);
  if (nextState.data.groupBooking !== undefined) readGroupState(nextState.data.groupBooking);
  const state = await stateStore.replaceState(userId, nextState);

  const response: StateResponse = {
    user_id: userId,
    state,
  };

  return createResponseWithCookie(response, userId);
}

// PATCH /api/state - Merge into existing state
async function handlePATCH(request: NextRequest, userId: string) {
  let payload: StatePatchRequest;
  try {
    payload = await request.json();
  } catch {
    return createResponseWithCookie(
      { detail: "Invalid JSON body" },
      userId,
      400,
    );
  }

  const current = await stateStore.getState(userId);
  const merged = deepMerge(current.data, payload.data || {});
  if (merged.hotel !== undefined) parseHotel(merged.hotel);
  if (merged.groupBooking !== undefined) readGroupState(merged.groupBooking);
  const state = await stateStore.patchState(
    userId,
    payload.data || {},
    payload.note,
  );

  const response: StateResponse = {
    user_id: userId,
    state,
  };

  return createResponseWithCookie(response, userId);
}

// DELETE /api/state - Reset and clear state
async function handleDELETE(request: NextRequest, userId: string) {
  // Delete user files first
  await fileStore.deleteUserFiles(userId);

  // Reset state
  const state = await stateStore.resetState(userId);

  const response: StateResponse = {
    user_id: userId,
    state,
  };

  return createResponseWithCookie(response, userId);
}

async function guarded(
  request: NextRequest,
  handler: (r: NextRequest, id: string) => Promise<Response>,
) {
  const id = await getUserId(request);
  return withUserLock(id, async () => {
    try {
      return await handler(request, id);
    } catch (e) {
      return createResponseWithCookie(
        { detail: e instanceof Error ? e.message : "Invalid state" },
        id,
        422,
      );
    }
  });
}
export const GET = (request: NextRequest) => guarded(request, handleGET);
export const PUT = (request: NextRequest) => guarded(request, handlePUT);
export const PATCH = (request: NextRequest) => guarded(request, handlePATCH);
export const DELETE = (request: NextRequest) => guarded(request, handleDELETE);
