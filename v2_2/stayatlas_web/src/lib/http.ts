import { NextRequest, NextResponse } from "next/server";
export const COOKIE = "stayatlas_user_id";
export function identity(req: NextRequest) {
  const id =
    req.nextUrl.searchParams.get("cookie") ||
    req.cookies.get(COOKIE)?.value ||
    crypto.randomUUID();
  if (!/^[a-zA-Z0-9_-]{1,100}$/.test(id))
    throw Error("Invalid session identity");
  return id;
}
export function response(id: string, value: unknown, status = 200) {
  const result = NextResponse.json(value, { status });
  result.cookies.set(COOKIE, id, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
  });
  result.headers.set("Cache-Control", "no-store");
  return result;
}
export async function guarded(
  req: NextRequest,
  fn: (id: string) => unknown | Promise<unknown>,
) {
  let id;
  try {
    id = identity(req);
    return response(id, await fn(id));
  } catch (e) {
    const error = { error: e instanceof Error ? e.message : "Invalid request" };
    return id
      ? response(id, error, 422)
      : NextResponse.json(error, { status: 400 });
  }
}
