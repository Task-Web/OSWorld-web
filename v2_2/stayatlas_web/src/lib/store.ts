import { defaultGroup } from "./catalog";
import {
  cancelGroup,
  confirmGroup,
  quoteGroup,
  readGroupState,
  selectionSchema,
  type GroupState,
} from "./commerce";
import { z } from "zod";

type Record = { group: GroupState; touched: number };
const globals = globalThis as typeof globalThis & {
  stayatlasStore?: Map<string, Record>;
};
const records = (globals.stayatlasStore ??= new Map<string, Record>());
const MAX_USERS = 256;
const TTL = 24 * 60 * 60 * 1000;
function expire() {
  for (const [key, row] of records)
    if (Date.now() - row.touched > TTL) records.delete(key);
}
export function read(id: string): GroupState {
  expire();
  let row = records.get(id);
  if (!row) {
    if (records.size >= MAX_USERS)
      throw Error("Session capacity reached; please try again later");
    row = { group: defaultGroup(), touched: Date.now() };
    records.set(id, row);
  }
  row.touched = Date.now();
  return structuredClone(row.group);
}
export function replace(id: string, raw: unknown) {
  const group = readGroupState(raw);
  if (group.catalog.hotels.some((h) => h.discounts.length))
    throw Error("StayAtlas does not offer direct-hotel eligibility discounts");
  read(id);
  records.set(id, { group: structuredClone(group), touched: Date.now() });
  return structuredClone(group);
}
export function reset(id: string) {
  records.delete(id);
}
const action = z.discriminatedUnion("action", [
  z.object({ action: z.literal("draft"), selection: z.unknown() }).strict(),
  z.object({ action: z.literal("quote"), selection: z.unknown() }).strict(),
  z
    .object({
      action: z.literal("confirm"),
      selection: z.unknown(),
      requestId: z.string(),
      expectedTotal: z.number().int().nonnegative(),
    })
    .strict(),
  z.object({ action: z.literal("cancel"), id: z.string() }).strict(),
]);
// Synchronous read/validate/write: no await inside this transaction.
export function transact(id: string, raw: unknown) {
  const a = action.parse(raw),
    group = read(id);
  if (a.action === "quote") return { quote: quoteGroup(group, a.selection) };
  if (a.action === "draft") group.draft = selectionSchema.parse(a.selection);
  let order;
  if (a.action === "confirm") {
    order = confirmGroup(group, a.selection, a.requestId, a.expectedTotal);
    if (order.id.startsWith("NB-")) order.id = "SA-" + order.id.slice(3);
  }
  if (a.action === "cancel") order = cancelGroup(group, a.id);
  return { group: replace(id, group), order };
}
