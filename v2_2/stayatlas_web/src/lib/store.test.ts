import fs from "node:fs";
import path from "node:path";
import { describe, it, expect } from "vitest";
import { photoList } from "../app/browse";
import { defaultGroup } from "./catalog";
import { read, replace, reset, transact } from "./store";
import { NextRequest } from "next/server";
import { GET, POST } from "../app/api/group-stays/route";
import { PUT } from "../app/api/state/route";

function selection() {
  const g = defaultGroup(),
    h = g.catalog.hotels[0],
    r = h.rooms.find((r) => r.id === "family")!;
  return {
    hotelId: h.id,
    rooms: [
      {
        roomId: r.id,
        discountId: "",
        extraBed: false,
        guests: [
          {
            name: "Example Guest",
            birthDate: "1980-01-01",
            arrival: g.catalog.checkIn,
            departure: g.catalog.checkOut,
            breakfastDates: ["2027-05-15"],
          },
        ],
      },
    ],
  };
}
describe("independent OTA state", () => {
  it("quotes, confirms idempotently, rejects duplicate guests and cancels idempotently", () => {
    const id = "ota-lifecycle";
    reset(id);
    const stock = defaultGroup();
    stock.catalog.hotels[0].rooms.find((r) => r.id === "family")!.inventory = 2;
    replace(id, stock);
    const s = selection(),
      q = transact(id, { action: "quote", selection: s }).quote!;
    const payload = {
      action: "confirm",
      selection: s,
      requestId: "booking-1",
      expectedTotal: q.total,
    };
    const first = transact(id, payload).order!;
    expect(first.id).toMatch(/^SA-/);
    expect(transact(id, payload).order!.id).toBe(first.id);
    expect(read(id).orders).toHaveLength(1);
    expect(() =>
      transact(id, { ...payload, expectedTotal: q.total + 1 }),
    ).toThrow();
    expect(() => transact(id, { ...payload, requestId: "booking-2" })).toThrow(
      /active reservation/,
    );
    const cancelled = transact(id, { action: "cancel", id: first.id }).order!;
    expect(
      cancelled.cancellation!.refunded + cancelled.cancellation!.retained,
    ).toBe(q.total);
    expect(transact(id, { action: "cancel", id: first.id }).order).toEqual(
      cancelled,
    );
    expect(read("ota-other").orders).toHaveLength(0);
  });
  it("rejects stale price and invalid catalog without overwriting", () => {
    const id = "ota-invalid";
    reset(id);
    const original = read(id),
      s = selection();
    expect(() =>
      transact(id, {
        action: "confirm",
        selection: s,
        requestId: "stale",
        expectedTotal: 1,
      }),
    ).toThrow(/Price changed/);
    expect(() => replace(id, { catalog: {}, orders: [] })).toThrow();
    expect(read(id)).toEqual(original);
  });
  it("supports isolated state injection and HTTP quote errors", async () => {
    const id = "ota-api",
      endpoint = "http://localhost/api/";
    const inject = await PUT(
      new NextRequest(endpoint + "state?cookie=" + id, {
        method: "PUT",
        body: JSON.stringify({ data: { groupBooking: defaultGroup() } }),
      }),
    );
    expect(inject.status).toBe(200);
    expect(inject.headers.get("set-cookie")).toContain("stayatlas_user_id");
    const view = await GET(
      new NextRequest(endpoint + "group-stays?cookie=" + id),
    );
    expect((await view.json()).group.orders).toEqual([]);
    const bad = await POST(
      new NextRequest(endpoint + "group-stays?cookie=" + id, {
        method: "POST",
        body: '{"action":"confirm"}',
      }),
    );
    expect(bad.status).toBe(422);
  });
  it("ships every local photo referenced by the property gallery", () => {
    for (const name of photoList) {
      const file = path.resolve(process.cwd(), "public/photos", `${name}.jpg`);
      expect(fs.existsSync(file), `missing ${file}`).toBe(true);
      expect(fs.statSync(file).size).toBeGreaterThan(1024);
    }
  });
});
