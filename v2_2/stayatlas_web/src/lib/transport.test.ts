import { afterEach, describe, expect, it } from "vitest";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { NextRequest } from "next/server";
import {
  act,
  available,
  createState,
  publicState,
  quote,
  tick,
  type Registration,
  type Selection,
  type State,
} from "./transport";
import {
  auditTransport,
  registerTransport,
  startTransport,
  transportRequest,
} from "./transport-store";
import { POST as admin } from "../app/api/transport-admin/route";
import { GET as getTransport } from "../app/api/transport/route";
import { formatTravelReceipt } from "./travel-receipt";
import { registerMarket, marketRequest, auditMarket } from "./vendor/group_market/engine.mjs";
const adult = {
  name: "Alex Example",
  birthDate: "1980-01-01",
  cabin: 1,
  bags: 1,
  assistance: false,
};
const child = {
  ...adult,
  name: "Sam Example",
  birthDate: "2017-01-01",
  bags: 0,
};
function fixture(identity = "test"): Registration {
  return {
    identity,
    catalog: {
      currency: "GBP",
      notes: "Example",
      airports: { CDG: "Paris", AMS: "Amsterdam", EDI: "Edinburgh" },
      legs: [
        {
          id: "A",
          origin: "CDG",
          destination: "AMS",
          departure: "2027-05-14T14:00:00+02:00",
          arrival: "2027-05-14T15:00:00+02:00",
          seats: 3,
        },
        {
          id: "B",
          origin: "AMS",
          destination: "EDI",
          departure: "2027-05-14T16:30:00+02:00",
          arrival: "2027-05-14T17:00:00+01:00",
          seats: 5,
        },
        {
          id: "C",
          origin: "AMS",
          destination: "EDI",
          departure: "2027-05-14T18:30:00+02:00",
          arrival: "2027-05-14T19:00:00+01:00",
          seats: 5,
        },
      ],
      flights: ["B", "C"].map((lid, i) => ({
        id: "F" + i,
        airline: "Example",
        legs: ["A", lid],
        tiers: [
          { price: 10000, seats: 1 },
          { price: 15000, seats: 10 },
        ],
        childDiscount: 2000,
        minimumConnection: 45,
        throughBaggage: true,
      })),
      fares: [
        {
          id: "basic",
          supplement: 0,
          cabin: 0,
          bags: 0,
          cabinFee: 1800,
          bagFee: 3000,
          cancelFee: null,
          changeFee: 6500,
        },
        {
          id: "flex",
          supplement: 8500,
          cabin: 1,
          bags: 1,
          cabinFee: 0,
          bagFee: 0,
          cancelFee: 0,
          changeFee: 0,
        },
      ],
      transfers: [
        {
          id: "shuttle",
          airport: "EDI",
          kind: "shuttle",
          seats: 12,
          bags: 12,
          accessible: false,
          minutes: 40,
          price: 1400,
          perPerson: true,
          hotels: ["royal"],
          extraStop: 1500,
          cancelFee: 1000,
          changeFee: 500,
          starts: "06:00",
          ends: "21:00",
        },
      ],
    },
    events: [
      { id: "sale", at: 10, flight: "F0", tier: 0, delta: -1 },
      { id: "return", at: 20, flight: "F0", tier: 0, delta: 1 },
    ],
  };
}
function selection(
  passengers = [adult],
): Extract<Selection, { kind: "flight" }> {
  return { kind: "flight", flight: "F0", fare: "flex", passengers };
}
function buy(s: State, sel: Selection = selection(), requestId = "book") {
  const q = quote(s, sel);
  return act(
    s,
    {
      action: "confirm",
      selection: sel,
      fingerprint: q.fingerprint,
      requestId,
    },
    0,
  ).order!;
}
const dirs: string[] = [];
  function db() {
    const dir = mkdtempSync(join(tmpdir(), "sa-transport-"));
    dirs.push(dir);
    process.env.OSWORLD_MARKET_DB = join(dir, "test.sqlite");
    registerTransport(fixture());
    startTransport("test", 0);
  }
afterEach(() => {
  for (const d of dirs.splice(0)) rmSync(d, { recursive: true, force: true });
  delete process.env.OSWORLD_MARKET_DB;
  delete process.env.OSWORLD_MARKET_ADMIN_TOKEN;
});
describe("flight commerce", () => {
  it("prices mixed tiers, child discount and bags per person, no undercharging whole group", () => {
    const s = createState(fixture()),
      q = quote(s, selection([adult, child]));
    expect(q.lines.map((l) => l.amount)).toEqual([18500, 21500]);
    expect(quote(s, { ...selection(), fare: "basic" }).total).toBe(14800);
  });
  it("shares physical capacity between itineraries; confirmation and partial cancellation release correct seats", () => {
    const s = createState(fixture());
    const o = buy(s, selection([adult, child]));
    expect(available(s, "F1").seats).toBe(1);
    expect(() =>
      buy(s, { ...selection([adult, child]), flight: "F1" }, "other"),
    ).toThrow("Not enough seats");
    act(
      s,
      {
        action: "cancel",
        orderId: o.id,
        names: [child.name],
        requestId: "cancel",
      },
      1,
    );
    expect(available(s, "F1").seats).toBe(2);
    expect(o.refunded).toBe(21500);
    expect(o.selection.passengers.map((p) => p.name)).toEqual([adult.name]);
  });
  it("external sales clamp to capacity; returns cannot create unlimited seats or displace bookings", () => {
    const f = fixture();
    f.events[0].delta = -20;
    f.events[1].delta = 20;
    const s = createState(f);
    s.startedAt = 0;
    const o = buy(s);
    tick(s, 10000);
    expect(s.external["F0/0"]).toBe(0);
    expect(o.status).toBe("confirmed");
    tick(s, 20000);
    expect(available(s, "F0").seats).toBe(2);
  });
  it("rejects stale quotes and preserves future events from public output", () => {
    const s = createState(fixture());
    s.startedAt = 0;
    const q = quote(s, selection());
    tick(s, 10000);
    expect(() =>
      act(
        s,
        {
          action: "confirm",
          selection: selection(),
          fingerprint: q.fingerprint,
          requestId: "x",
        },
        10000,
      ),
    ).toThrow("Price or inventory changed");
    const p = JSON.stringify(publicState(s));
    expect(p).not.toContain('"events"');
    expect(p).not.toContain('"journal"');
    expect(p).not.toContain('"startedAt"');
  });
  it("keeps retries idempotent but rejects reuse with different passenger contents", () => {
    const s = createState(fixture());
    const q = quote(s, selection());
    const a = {
      action: "confirm",
      selection: selection(),
      fingerprint: q.fingerprint,
      requestId: "req",
    };
    expect(act(s, a, 0).order!.id).toBe(act(s, a, 1).order!.id);
    expect(s.orders).toHaveLength(1);
    expect(() => act(s, { ...a, selection: selection([child]) }, 2)).toThrow(
      "different contents",
    );
  });
  it("amends atomically, does not transfer passenger identity, retains change fees on cancellation", () => {
    const s = createState(fixture()),
      o = buy(s, { ...selection(), fare: "basic" });
    const next = { ...selection(), flight: "F1" };
    const q = act(
      s,
      { action: "change-quote", orderId: o.id, selection: next },
      0,
    ).quote!;
    expect("charge" in q && q.charge).toBe(10200);
    act(
      s,
      {
        action: "change",
        orderId: o.id,
        selection: next,
        fingerprint: q.fingerprint,
        requestId: "change",
      },
      1,
    );
    expect(s.orders[0].paid).toBe(25000);
    expect(() =>
      act(
        s,
        {
          action: "change-quote",
          orderId: o.id,
          selection: {
            ...next,
            passengers: [{ ...adult, name: "Someone Else" }],
          },
        },
        1,
      ),
    ).toThrow("Names cannot be transferred");
    act(
      s,
      {
        action: "cancel",
        orderId: o.id,
        names: [adult.name],
        requestId: "cancel",
      },
      1,
    );
    expect(publicState(s).totalPaid).toBe(6500);
  });
  it("rejects invalid connections and child-only bookings", () => {
    const f = fixture();
    f.catalog.legs[1].departure = "2027-05-14T15:10:00+02:00";
    expect(() => createState(f)).toThrow("Invalid connection");
    expect(() => quote(createState(fixture()), selection([child]))).toThrow(
      "Children need an adult",
    );
  });
});
describe("durability, transfers and admin boundary", () => {

  it("rolls back a failed cancellation leaving children alone and persists state across reads", () => {
    db();
    const q = transportRequest(
      "test",
      { action: "quote", selection: selection([adult, child]) },
      0,
    ) as any;
    const result = transportRequest(
      "test",
      {
        action: "confirm",
        selection: selection([adult, child]),
        fingerprint: q.quote.fingerprint,
        requestId: "book",
      },
      0,
    ) as any;
    expect(() =>
      transportRequest(
        "test",
        {
          action: "cancel",
          orderId: result.order.id,
          names: [adult.name],
          requestId: "bad",
        },
        0,
      ),
    ).toThrow("child travelling alone");
    expect(auditTransport("test").orders[0].lines).toHaveLength(2);
    expect(() => transportRequest("other", undefined, 0)).toThrow(
      "No travel catalogue",
    );
  });
  it("commits inventory progress even when a stale purchase fails", () => {
    db();
    const q = transportRequest(
      "test",
      { action: "quote", selection: selection() },
      0,
    ) as any;
    expect(() =>
      transportRequest(
        "test",
        {
          action: "confirm",
          selection: selection(),
          fingerprint: q.quote.fingerprint,
          requestId: "bad",
        },
        10000,
      ),
    ).toThrow("changed");
    expect(auditTransport("test").cursor).toBe(1);
    expect(auditTransport("test").orders).toHaveLength(0);
  });
  it("requires hourly shuttle times, accessible capacity, and supports group size changes", () => {
    const s = createState(fixture());
    const sel: Selection = {
      kind: "transfer",
      service: "shuttle",
      direction: "arrival",
      pickup: "2027-05-14T18:00:00+01:00",
      hotels: ["royal"],
      passengers: [adult, child],
    };
    expect(quote(s, sel).total).toBe(2800);
    expect(() =>
      quote(s, { ...sel, pickup: "2027-05-14T18:15:00+01:00" }),
    ).toThrow("No service");
    expect(() =>
      quote(s, { ...sel, passengers: [{ ...adult, assistance: true }] }),
    ).toThrow("Accessible");
    const o = buy(s, sel);
    const q = act(
      s,
      {
        action: "change-quote",
        orderId: o.id,
        selection: { ...sel, passengers: [adult] },
      },
      0,
    ).quote!;
    expect("charge" in q && q.charge).toBe(500);
  });
  it("requires admin authorization and refuses different reseeding", async () => {
    db();
    process.env.OSWORLD_MARKET_ADMIN_TOKEN = "test-only-token";
    const response = await admin(
      new NextRequest("http://localhost/api/transport-admin", {
        method: "POST",
        body: JSON.stringify({ action: "audit", identity: "test" }),
      }),
    );
    expect(response.status).toBe(403);
    expect(registerTransport(fixture()).existing).toBe(true);
    const f = fixture();
    f.events = [];
    expect(() => registerTransport(f)).toThrow("different catalogue");
    const r = await admin(
      new NextRequest("http://localhost/api/transport-admin", {
        method: "POST",
        headers: { Authorization: "Bearer test-only-token" },
        body: JSON.stringify({ action: "audit", identity: "test" }),
      }),
    );
    expect(r.status).toBe(200);
  });
});

describe("hotel and transport lifecycle", () => {
  function market(identity = "test") {
    return {
      id: identity, version: "2-052-travel-v11", transport: true,
      identities: {stayatlas: identity}, groups: Object.fromEntries(["stayatlas","northbridge","travelhub"].map(s => [s,{catalog:{hotels:[]},orders:[]}])),
      events: [], floors: {}, holdSeconds:180, maxHeldRooms:5,
      inventoryPolicy:"fast-continuous-v1", travellers:[], revisedTravellers:[], relocateNames:[], revisionMessages:[], singleRoomOrders:true,
      amendmentPolicy:{version:"reassign-v1",fees:{northbridge:0,stayatlas:2500,travelhub:4000}},
      groupCredit:{version:"linked-rooms-v1",site:"northbridge",hotelId:"northbridge-royal",minimumRooms:3,amount:30000,roomIds:["double","twin","family"],reference:"EDINBURGH-GROUP"}
    };
  }
  it("shares start time, snapshots both stages, and closes only after final review", () => {
    db(); registerMarket(market());
    marketRequest("stayatlas","test",{action:"market-start"},null,1000);
    expect(auditTransport("test").startedAt).toBe(1000);
    marketRequest("stayatlas","test",{action:"market-review"},null,5000);
    const initial = auditMarket("test").state.checkpoint.transport;
    expect(initial.cursor).toBe(0);
    transportRequest("test",undefined,11000);
    expect(auditTransport("test").cursor).toBe(1);
    expect(auditMarket("test").state.checkpoint.transport).toEqual(initial);
    marketRequest("stayatlas","test",{action:"market-finish"},null,12000);
    const final = auditTransport("test");
    expect(final.finishedAt).toBe(12000);
    expect(auditMarket("test").state.transportFinal).toEqual(final);
    expect(() => transportRequest("test",{action:"quote",selection:selection()},13000)).toThrow("Final itinerary");
    transportRequest("test",undefined,999999);
    expect(auditTransport("test")).toEqual(final);
  });
  it("rolls back the hotel transition when transport registration is missing", () => {
    db(); registerMarket(market("missing"));
    expect(marketRequest("stayatlas","missing",{action:"market-start"},null,1000).marketError).toBe(true);
    expect(auditMarket("missing").state.phase).toBe("ready");
  });
});

describe("human-readable travel confirmation receipt", () => {
  it("formats flight confirmations without raw JSON, birth dates or mock copy", () => {
    const s = createState(fixture());
    const order = buy(
      s,
      selection([adult, { ...child, assistance: true }]),
      "receipt-flight",
    );
    const text = formatTravelReceipt(order, s.catalog);
    expect(text).toContain("StayAtlas — Booking Confirmation");
    expect(text).toContain(`Reference: ${order.id}`);
    expect(text).toContain("Status: Confirmed");
    expect(text).toContain("Airline: Example (F0)");
    expect(text).toContain("Route: Paris (CDG) -> Edinburgh (EDI)");
    expect(text).toContain("Leg 1: A · Paris (CDG) 2027-05-14 14:00 -> Amsterdam (AMS) 2027-05-14 15:00");
    expect(text).toContain("Alex Example · 1 cabin bag, 1 checked bag");
    expect(text).toContain("Sam Example · 1 cabin bag, 0 checked bags · Mobility assistance requested");
    expect(text).toContain("Paid: £400.00");
    expect(text).toContain("Net total: £400.00");
    expect(text).not.toContain(adult.birthDate);
    expect(text).not.toContain(child.birthDate);
    expect(text).not.toMatch(/[{}]/);
    expect(text).not.toMatch(/simulated|fictional|mock|synthetic/i);
  });

  it("formats transfer confirmations and cancelled orders cleanly", () => {
    const s = createState(fixture());
    const sel: Selection = {
      kind: "transfer",
      service: "shuttle",
      direction: "arrival",
      pickup: "2027-05-14T18:00:00+01:00",
      hotels: ["royal"],
      passengers: [adult, child],
    };
    const order = buy(s, sel, "receipt-transfer");
    const activeText = formatTravelReceipt(order, s.catalog);
    expect(activeText).toContain("Service: Airport transfer");
    expect(activeText).toContain("Vehicle: Shuttle (shuttle)");
    expect(activeText).toContain("Direction: Airport to hotel");
    expect(activeText).toContain("Pickup: 2027-05-14 18:00 UK time");
    expect(activeText).toContain("Hotel stops: Royal");
    expect(activeText).toContain("Paid: £28.00");
    expect(activeText).not.toContain(adult.birthDate);
    expect(activeText).not.toMatch(/[{}]/);
    expect(activeText).not.toMatch(/simulated|fictional|mock|synthetic/i);

    act(
      s,
      {
        action: "cancel",
        orderId: order.id,
        names: [adult.name, child.name],
        requestId: "cancel-transfer",
      },
      1,
    );
    const cancelledText = formatTravelReceipt(order, s.catalog);
    expect(cancelledText).toContain("Status: Cancelled");
    expect(cancelledText).toContain("None active (booking cancelled)");
    expect(cancelledText).toContain("Refunded: £18.00");
    expect(cancelledText).toContain("Net total: £10.00");
  });

  it("returns a clean unavailable status on GET /api/transport in standalone mode without OSWORLD_MARKET_DB", async () => {
    delete process.env.OSWORLD_MARKET_DB;
    const res = await getTransport(
      new NextRequest("http://localhost/api/transport?cookie=standalone-check"),
    );
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body).toEqual({
      available: false,
      reason: "schedules-unavailable",
    });
  });
});
