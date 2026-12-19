import { NextRequest, NextResponse } from "next/server";
import { authorized } from "../../../lib/vendor/group_market/engine.mjs";
import {
  auditTransport,
  registerTransport,
  startTransport,
} from "../../../lib/transport-store";
export const runtime = "nodejs";
export async function POST(req: NextRequest) {
  if (!authorized(req.headers.get("authorization")?.replace(/^Bearer /, "")))
    return NextResponse.json(
      { error: "Operator authorization required" },
      { status: 403 },
    );
  try {
    const b = await req.json();
    const value =
      b.action === "register"
        ? registerTransport(b.config)
        : b.action === "start"
          ? startTransport(b.identity)
          : b.action === "audit"
            ? auditTransport(b.identity)
            : (() => {
                throw Error("Unknown operator operation");
              })();
    return NextResponse.json(value, {
      headers: { "Cache-Control": "no-store" },
    });
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Invalid request" },
      { status: 422 },
    );
  }
}
