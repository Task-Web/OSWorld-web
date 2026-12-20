import { NextResponse } from "next/server";

export async function GET() {
  return NextResponse.json({ ok: true, site: "northbridge", ready: true, status: "ok" });
}
