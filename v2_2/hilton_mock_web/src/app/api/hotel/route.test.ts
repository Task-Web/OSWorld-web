import fs from "node:fs";
import path from "node:path";
import { beforeEach, describe, it, expect } from "vitest";
import { NextRequest } from "next/server";
import { stateStore } from "@/lib/state-store";
import { GET, POST } from "./route";
function req(id: string, body?: unknown) {
  return new NextRequest(
    "http://localhost/api/hotel?cookie=" + id,
    body === undefined
      ? {}
      : {
          method: "POST",
          body: JSON.stringify(body),
          headers: { "Content-Type": "application/json" },
        },
  );
}
beforeEach(async () => {
  await stateStore.getStorage().clear?.();
});
describe("hotel API", () => {
  it("initializes isolated cookies and does not return unrelated state", async () => {
    await stateStore.patchState("alpha", {
      privateEvaluator: { secret: "not-for-browser" },
    });
    const response = await GET(req("alpha"));
    const a = await response.json();
    expect(response.headers.get("set-cookie")).toContain("alpha");
    expect(a.privateEvaluator).toBeUndefined();
    expect(JSON.stringify(a)).not.toContain("not-for-browser");
    await POST(
      req("alpha", { action: "currency", payload: { currency: "USD" } }),
    );
    const b = await (await GET(req("beta"))).json();
    expect(b.hotel.session.currency).toBe("GBP");
    expect((await stateStore.getState("alpha")).data.privateEvaluator).toEqual({
      secret: "not-for-browser",
    });
  });
  it("rejects malformed JSON and invalid actions", async () => {
    const bad = new NextRequest("http://localhost/api/hotel?cookie=alpha", {
      method: "POST",
      body: "{",
    });
    expect((await POST(bad)).status).toBe(400);
    expect(
      (
        await POST(
          req("alpha", {
            action: "guest",
            payload: { guest: { cardNumber: "4242" } },
          }),
        )
      ).status,
    ).toBe(422);
  });
  it("serializes simultaneous updates without losing either", async () => {
    await GET(req("alpha"));
    await Promise.all([
      POST(req("alpha", { action: "currency", payload: { currency: "EUR" } })),
      POST(req("alpha", { action: "consent" })),
    ]);
    const { hotel } = await (await GET(req("alpha"))).json();
    expect(hotel.session.currency).toBe("EUR");
    expect(hotel.session.cookieConsent).toBe(true);
  });
  it("loads local offline gallery photography for every room and gallery category", async () => {
    const { hotel } = await (await GET(req("photos"))).json();
    expect(hotel.catalog.images.length).toBeGreaterThanOrEqual(10);
    for (const img of hotel.catalog.images) {
      expect(img.src).toMatch(/^\/hotel-photos\/[^/]+\.webp$/);
      const diskPath = path.join(process.cwd(), "public", img.src);
      expect(fs.existsSync(diskPath)).toBe(true);
    }
    for (const room of hotel.catalog.rooms) {
      expect(room.image.src).toMatch(/^\/hotel-photos\/[^/]+\.webp$/);
    }
    const alts = hotel.catalog.images.map((i: { alt: string }) => i.alt);
    expect(alts.some((a: string) => /exterior|lobby/i.test(a))).toBe(true);
    expect(alts.some((a: string) => /room|bed|suite/i.test(a))).toBe(true);
    expect(alts.some((a: string) => /bar|breakfast/i.test(a))).toBe(true);
    expect(alts.some((a: string) => /lounge|bathroom/i.test(a))).toBe(true);
  });
});
