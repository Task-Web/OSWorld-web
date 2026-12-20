import { NextRequest } from "next/server";
import { getUserId, createResponseWithCookie } from "@/lib/cookies";
import { stateStore } from "@/lib/state-store";
import { applyAction, defaultHotel, ImageAsset } from "@/lib/hotel";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { withUserLock as locked } from "@/lib/user-lock";
import { parseHotel } from "@/lib/hotel-schema";
async function load(id: string) {
  const state = await stateStore.getState(id);
  if (state.data.hotel) return parseHotel(state.data.hotel);
  let images: ImageAsset[] = [];
  try {
    images = JSON.parse(
      await readFile(
        path.join(process.cwd(), "public/hotel-photos/gallery.json"),
        "utf8",
      ),
    );
  } catch {
    /* Checkouts without local hotel photos remain usable. */
  }
  const hotel = defaultHotel(images);
  await stateStore.patchState(id, { hotel });
  return hotel;
}
export async function GET(request: NextRequest) {
  const id = await getUserId(request);
  return locked(id, async () => {
    try {
      return createResponseWithCookie({ hotel: await load(id) }, id);
    } catch (e) {
      return createResponseWithCookie(
        { error: e instanceof Error ? e.message : "Invalid state" },
        id,
        422,
      );
    }
  });
}
export async function POST(request: NextRequest) {
  const id = await getUserId(request);
  let body;
  try {
    body = await request.json();
  } catch {
    return createResponseWithCookie({ error: "Invalid JSON" }, id, 400);
  }
  return locked(id, async () => {
    try {
      const hotel = parseHotel(applyAction(await load(id), body));
      await stateStore.patchState(id, { hotel });
      return createResponseWithCookie({ hotel }, id);
    } catch (e) {
      return createResponseWithCookie(
        { error: e instanceof Error ? e.message : "Invalid action" },
        id,
        422,
      );
    }
  });
}
