import { NextResponse } from "next/server";

export async function GET() {
  return NextResponse.json({ ok: true, site: "stayatlas", ready: true, status: "ok" });
}
