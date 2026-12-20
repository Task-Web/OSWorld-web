import { NextRequest } from "next/server";
import { getUserId, createResponseWithCookie } from "@/lib/cookies";
import { stateStore } from "@/lib/state-store";
import type { StateResponse } from "@/lib/types";

// POST /api/state/developer-tools - Mark browser developer tools as opened
export async function POST(request: NextRequest) {
  const userId = await getUserId(request);
  const state = await stateStore.markDeveloperToolsOpen(userId);

  const response: StateResponse = {
    user_id: userId,
    state,
  };

  return createResponseWithCookie(response, userId);
}
