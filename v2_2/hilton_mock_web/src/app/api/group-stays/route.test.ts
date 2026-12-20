import { beforeEach, describe, it, expect } from "vitest";
import { NextRequest } from "next/server";
import { GET, POST } from "./route";
import { PUT, PATCH } from "../state/route";
import { stateStore } from "@/lib/state-store";
import fixture from "../../../../fixtures/group-stays.json";
const req = (id: string, body?: unknown) =>
  new NextRequest(
    "http://localhost/api/group-stays?cookie=" + id,
    body === undefined ? {} : { method: "POST", body: JSON.stringify(body) },
  );
beforeEach(async () => {
  await stateStore.getStorage().clear?.();
});
describe("group stays API", () => {
  it("injects and reads back a catalog, isolates identities and hides evaluator fields", async () => {
    const payload = structuredClone(fixture);
    payload.data.groupBooking.catalog.hotels[0].name = "Injected Royal";
    const seeded = await PUT(
      req("alpha", {
        ...payload,
        data: { ...payload.data, evaluatorSecret: "hidden" },
      }),
    );
    expect(seeded.status).toBe(200);
    const res = await GET(req("alpha")),
      data = await res.json();
    expect(res.headers.get("set-cookie")).toContain("alpha");
    expect(data.group.catalog.hotels[0].name).toBe("Injected Royal");
    expect(JSON.stringify(data)).not.toContain("hidden");
    expect(
      (await (await GET(req("beta"))).json()).group.catalog.hotels[0].name,
    ).toBe("Northbridge Royal");
    expect((await stateStore.getState("alpha")).data.evaluatorSecret).toBe(
      "hidden",
    );
  });
  it("rejects invalid injection without overwriting existing state", async () => {
    await GET(req("alpha"));
    const before = await stateStore.getState("alpha");
    const res = await PATCH(
      req("alpha", { data: { groupBooking: { catalog: { hotels: [] } } } }),
    );
    expect(res.status).toBe(422);
    expect((await stateStore.getState("alpha")).data).toEqual(before.data);
  });
  it("rejects arbitrary actions, fields and malformed JSON", async () => {
    expect(
      (await POST(req("alpha", { action: "reset", catalog: {} }))).status,
    ).toBe(422);
    expect(
      (
        await POST(
          req("alpha", {
            action: "draft",
            selection: { hotelId: "northbridge-royal", rooms: [] },
            asOf: "2030",
          }),
        )
      ).status,
    ).toBe(422);
    expect(
      (
        await POST(
          new NextRequest("http://localhost/api/group-stays?cookie=alpha", {
            method: "POST",
            body: "{",
          }),
        )
      ).status,
    ).toBe(400);
  });
  it("serializes duplicate confirmation and cancel requests", async () => {
    const selection = {
      hotelId: "northbridge-royal",
      rooms: [
        {
          roomId: "single",
          discountId: "",
          extraBed: false,
          guests: [
            {
              name: "Test Guest",
              birthDate: "1990-01-01",
              arrival: "2027-05-14",
              departure: "2027-05-17",
              breakfastDates: [],
            },
          ],
        },
      ],
    };
    const q = await (
      await POST(req("alpha", { action: "quote", selection }))
    ).json();
    const body = {
      action: "confirm",
      selection,
      requestId: "same-request",
      expectedTotal: q.quote.total,
    };
    const responses = await Promise.all([
      POST(req("alpha", body)),
      POST(req("alpha", body)),
    ]);
    expect(responses.map((r) => r.status)).toEqual([200, 200]);
    const { group } = await (await GET(req("alpha"))).json();
    expect(group.orders).toHaveLength(1);
    const id = group.orders[0].id;
    expect((await POST(req("alpha", { action: "cancel", id }))).status).toBe(
      200,
    );
    expect((await POST(req("beta", { action: "cancel", id }))).status).toBe(
      422,
    );
  });
});
