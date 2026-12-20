import { NextRequest } from "next/server";
import { guarded } from "../../../lib/http";
export const GET = (req: NextRequest) =>
  guarded(req, (id) => ({ app_name: "StayAtlas", request: { user_id: id } }));
