import { beforeEach, describe, it, expect } from "vitest";
import { NextRequest } from "next/server";
import { PUT, PATCH, GET } from "./route";
import { GET as hotelGET, POST } from "../hotel/route";
import { stateStore } from "@/lib/state-store";
import city from "../../../../fixtures/city-break.json";
import limited from "../../../../fixtures/limited-suite.json";
function req(path: string, id: string, method = "GET", body?: unknown) {
  return new NextRequest("http://localhost/api/" + path + "?cookie=" + id, {
    method,
    ...(body === undefined
      ? {}
      : {
          body: JSON.stringify(body),
          headers: { "content-type": "application/json" },
        }),
  });
}
beforeEach(async () => {
  await stateStore.getStorage().clear?.();
});
describe("trusted state injection", () => {
  it.each([
    ["city", city, 36000, "city-king"],
    ["suite", limited, 93000, "family-suite"],
  ] as const)(
    "injects %s, books, and reads back an immutable quote",
    async (id, fixture, total, roomId) => {
      expect(
        (
          await PUT(
            req("state", id, "PUT", {
              ...fixture,
              data: { ...fixture.data, privateEvaluator: "not-public" },
            }),
          )
        ).status,
      ).toBe(200);
      const response = await (await hotelGET(req("hotel", id))).json();
      expect(response.hotel.catalog.name).toBe(fixture.data.hotel.catalog.name);
      expect(JSON.stringify(response)).not.toContain("not-public");
      for (const [action, payload] of [
        ["room", { roomId, index: 0 }],
        ["rate", { rateId: "flex", member: false }],
        [
          "guest",
          {
            guest: {
              firstName: "Test",
              lastName: "Person",
              email: "test@example.invalid",
            },
          },
        ],
        ["book", { requestId: "booking-" + id, expectedTotal: total }],
      ] as const) {
        const r = await POST(req("hotel", id, "POST", { action, payload }));
        expect(r.status).toBe(200);
      }
      const read = await (await GET(req("state", id))).json();
      expect(read.state.data.hotel.bookings[0].quote.total).toBe(total);
      expect(read.state.data.privateEvaluator).toBe("not-public");
      expect(read.state.note).toBe(fixture.note);
    },
  );
  it("rejects invalid partial injection atomically", async () => {
    await PUT(req("state", "a", "PUT", city));
    const r = await PATCH(
      req("state", "a", "PATCH", {
        data: { hotel: { catalog: { memberDiscountBps: 15000 } } },
      }),
    );
    expect(r.status).toBe(422);
    expect((await r.json()).detail).toContain("memberDiscountBps");
    expect((await stateStore.getState("a")).data.hotel).toEqual(
      city.data.hotel,
    );
  });
  it("merges valid injection without losing concurrent feature writes or unrelated metadata", async () => {
    await PUT(req("state", "a", "PUT", city));
    await Promise.all([
      PATCH(
        req("state", "a", "PATCH", {
          data: { hotel: { catalog: { name: "Changed Hotel" } }, other: 17 },
        }),
      ),
      POST(
        req("hotel", "a", "POST", {
          action: "currency",
          payload: { currency: "EUR" },
        }),
      ),
    ]);
    const state = await stateStore.getState("a");
    expect(state.data.hotel?.catalog.name).toBe("Changed Hotel");
    expect(state.data.hotel?.session.currency).toBe("EUR");
    expect(state.data.other).toBe(17);
    expect(state.note).toBe(city.note);
  });
  it("keeps inventory and bookings isolated by cookie", async () => {
    await PUT(req("state", "a", "PUT", city));
    await PUT(req("state", "b", "PUT", limited));
    await POST(
      req("hotel", "a", "POST", {
        action: "special",
        payload: { special: ["Senior rate"], promotion: "" },
      }),
    );
    expect(
      (await (await hotelGET(req("hotel", "b"))).json()).hotel.session.special,
    ).toEqual([]);
  });
});
