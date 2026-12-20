import { NextRequest, NextResponse } from "next/server";
import {
  authorized,
  registerMarket,
  auditMarket,
} from "../../../lib/vendor/group_market/engine.mjs";
import { readGroupState } from "../../../lib/commerce";
import { readGroupState as readTravel } from "../../../lib/vendor/group-stays";
export const runtime = "nodejs";
export async function POST(req: NextRequest) {
  if (!authorized(req.headers.get("authorization")?.replace(/^Bearer /, "")))
    return NextResponse.json(
      { error: "Operator authorization required" },
      { status: 403 },
    );
  try {
    const body = await req.json();
    if (body.action === "audit")
      return NextResponse.json(auditMarket(body.id), {
        headers: { "Cache-Control": "no-store" },
      });
    if (body.action !== "register") throw Error("Unknown operator operation");
    readTravel(body.config.groups.travelhub);
    readGroupState(body.config.groups.northbridge);
    readGroupState(body.config.groups.stayatlas);
    return NextResponse.json(registerMarket(body.config));
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Invalid registration" },
      { status: 422 },
    );
  }
}
