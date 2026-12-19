import { NextRequest } from "next/server";
import { z } from "zod";
import { getUserId, createResponseWithCookie } from "@/lib/cookies";
import { stateStore } from "@/lib/state-store";
import { withUserLock } from "@/lib/user-lock";
import {
  readGroupState,
  selectionSchema,
  quoteGroup,
  confirmGroup,
  cancelGroup,
} from "@/lib/group-booking";
import fixture from "../../../../fixtures/group-stays.json";
import { marketRequest } from '../../../lib/vendor/group_market/engine.mjs';
const marketHandlers={quote:quoteGroup,confirm:confirmGroup,cancel:cancelGroup,normalize:(v:unknown)=>selectionSchema.parse(v)};

const actionSchema = z.discriminatedUnion("action", [
  z.object({ action: z.literal("draft"), selection: selectionSchema }).strict(),
  z.object({ action: z.literal("quote"), selection: selectionSchema }).strict(),
  z
    .object({
      action: z.literal("confirm"),
      selection: selectionSchema,
      requestId: z.string(),
      expectedTotal: z.number().int().nonnegative(),
    })
    .strict(),
  z.object({ action: z.literal("cancel"), id: z.string() }).strict(),
]);
async function load(id: string) {
  const state = await stateStore.getState(id);
  const group = readGroupState(
    state.data.groupBooking ?? fixture.data.groupBooking,
  );
  if (!state.data.groupBooking)
    await stateStore.patchState(id, { groupBooking: group });
  return group;
}
export async function GET(req: NextRequest) {
  const id = await getUserId(req);
  return withUserLock(id, async () => {
    try {
      const dynamic=marketRequest('northbridge',id);
      if(dynamic)return createResponseWithCookie(dynamic,id,dynamic.marketError?422:200);
      return createResponseWithCookie({ group: await load(id) }, id);
    } catch (e) {
      return createResponseWithCookie(
        { error: e instanceof Error ? e.message : "Invalid group catalog" },
        id,
        422,
      );
    }
  });
}
export async function POST(req: NextRequest) {
  const id = await getUserId(req);
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return createResponseWithCookie({ error: "Invalid JSON" }, id, 400);
  }
  return withUserLock(id, async () => {
    try {
      const dynamic=marketRequest('northbridge',id,body,marketHandlers);
      if(dynamic)return createResponseWithCookie(dynamic,id,dynamic.marketError?422:200);
      const a = actionSchema.parse(body),
        group = await load(id);
      if (a.action === "draft") group.draft = a.selection;
      if (a.action === "quote")
        return createResponseWithCookie(
          { quote: quoteGroup(group, a.selection) },
          id,
        );
      const order =
        a.action === "confirm"
          ? confirmGroup(group, a.selection, a.requestId, a.expectedTotal)
          : a.action === "cancel"
            ? cancelGroup(group, a.id)
            : undefined;
      await stateStore.patchState(id, { groupBooking: readGroupState(group) });
      return createResponseWithCookie({ group, order }, id);
    } catch (e) {
      return createResponseWithCookie(
        { error: e instanceof Error ? e.message : "Invalid action" },
        id,
        422,
      );
    }
  });
}
