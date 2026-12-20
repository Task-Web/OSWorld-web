import { NextRequest } from "next/server";
import { z } from "zod";
import { guarded } from "../../../lib/http";
import { read, replace, reset } from "../../../lib/store";
const body = z
  .object({
    data: z.object({ groupBooking: z.unknown() }).strict(),
    note: z.string().nullable().optional(),
  })
  .strict();
const payload = (id: string) => ({
  user_id: id,
  state: {
    data: { groupBooking: read(id) },
    note: "StayAtlas inventory",
  },
});
export const GET = (req: NextRequest) => guarded(req, (id) => payload(id));
export const PUT = (req: NextRequest) =>
  guarded(req, async (id) => {
    const value = body.parse(await req.json());
    replace(id, value.data.groupBooking);
    return payload(id);
  });
export const DELETE = (req: NextRequest) =>
  guarded(req, (id) => {
    reset(id);
    return payload(id);
  });
