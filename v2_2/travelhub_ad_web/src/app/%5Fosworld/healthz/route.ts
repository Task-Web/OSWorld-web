import { NextResponse } from "next/server";

export async function GET() {
  return NextResponse.json({ ok: true, site: "travelhub", ready: true, status: "ok" });
}
