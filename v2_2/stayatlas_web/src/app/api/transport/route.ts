import { NextRequest } from "next/server";
import { guarded } from "../../../lib/http";
import { transportRequest } from "../../../lib/transport-store";
export const runtime = "nodejs";
export const GET = (req: NextRequest) =>
  guarded(req, (id) => {
    if (!process.env.OSWORLD_MARKET_DB) {
      return { available: false as const, reason: "schedules-unavailable" };
    }
    return transportRequest(id);
  });
export const POST = (req: NextRequest) =>
  guarded(req, async (id) => transportRequest(id, await req.json()));
