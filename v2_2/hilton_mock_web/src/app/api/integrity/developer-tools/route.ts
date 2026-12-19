import { NextRequest } from "next/server";
import { getUserId, createResponseWithCookie } from "@/lib/cookies";
import { stateStore } from "@/lib/state-store";
export async function POST(request: NextRequest) {
  const id = await getUserId(request);
  await stateStore.markDeveloperToolsOpen(id);
  return createResponseWithCookie({ ok: true }, id);
}
