import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { registerMarket, marketRequest, auditMarket } from "./engine.mjs";
process.env.OSWORLD_MARKET_DB = join(
  mkdtempSync(join(tmpdir(), "osworld-market-")),
  "market.sqlite",
);
const sites = ["travelhub", "northbridge", "stayatlas"];
function config(id) {
  const groups = Object.fromEntries(
    sites.map((site) => [
      site,
      {
        catalog: {
          hotels: [{ id: "royal", rooms: [{ id: "single", inventory: 5 }] }],
        },
        orders: [],
      },
    ]),
  );
  return {
    id,
    version: "2-052-dynamic-v5",
    holdSeconds: 180,
    maxHeldRooms: 5,
    groups,
    identities: Object.fromEntries(
      [...sites, "teamchat"].map((s) => [s, id + s]),
    ),
    travellers: ["A"],
    relocateNames: ["A"],
    relocateHotel: "royal",
    floors: Object.fromEntries(sites.map((s) => [`${s}/royal/single`, 0])),
    events: [
      {
        id: "sell",
        at: 60,
        key: "travelhub/royal/single",
        delta: 5,
        reason: "external booking",
      },
      {
        id: "return",
        at: 240,
        key: "travelhub/royal/single",
        delta: -1,
        reason: "external cancellation",
      },
    ],
  };
}
const selection = {
  hotelId: "royal",
  rooms: [{ roomId: "single", guests: [{ name: "A" }] }],
};
const handlers = {
  normalize: (x) => x,
  quote: (g, s) => {
    const r = g.catalog.hotels[0].rooms[0];
    if (
      s.rooms.length + g.orders.filter((o) => o.status === "confirmed").length >
      r.inventory
    )
      throw Error("sold out");
    return { hotelId: s.hotelId, total: 100 * s.rooms.length, lines: s.rooms };
  },
  confirm: (g, s, id, total) => {
    const old = g.orders.find((o) => o.requestId === id);
    if (old) {
      if (old.quote.total !== total) throw Error("replay mismatch");
      return old;
    }
    const q = handlers.quote(g, s);
    if (q.total !== total) throw Error("price changed");
    const o = { id, requestId: id, status: "confirmed", quote: q };
    g.orders.push(o);
    return o;
  },
  cancel: (g, id) => {
    const o = g.orders.find((o) => o.id === id);
    if (!o) throw Error("missing");
    o.status = "cancelled";
    o.cancellation = { refunded: o.quote.total, retained: 0 };
    return o;
  },
};
function action(id, body, at = 1000, site = "travelhub") {
  return marketRequest(site, id + site, body, handlers, at);
}

test("static identity opts out, registration is idempotent and conflicting input refuses", () => {
  assert.equal(marketRequest("travelhub", "absent"), null);
  const c = config("registration");
  assert.equal(registerMarket(c).existing, false);
  assert.equal(registerMarket(c).existing, true);
  assert.throws(() => registerMarket({ ...c, seed: 2 }), /differs/);
});
test("v7 registration remains isolated and rejects invalid amendment fees", () => {
  const c = config("v7-registration");
  c.version = "2-052-reassignment-v7";
  c.amendmentPolicy = {version:"reassign-v1", fees:{northbridge:0,stayatlas:2500,travelhub:4000}};
  assert.equal(registerMarket(c).existing, false);
  assert.equal(registerMarket(c).existing, true);
  const bad = structuredClone(c);
  bad.id = "v7-invalid-fee";
  bad.amendmentPolicy.fees.northbridge = 100;
  assert.throws(() => registerMarket(bad), /Invalid amendment policy/);
  assert.equal(auditMarket(c.id).config.version, "2-052-reassignment-v7");
});
test("v9 exposes ordinary terms without private-update or reassignment hints",()=>{
  const c=config("v9-presentation");
  c.version="2-052-pair-changes-v9";
  c.amendmentPolicy={version:"reassign-v1",fees:{northbridge:0,stayatlas:2500,travelhub:4000}};
  c.groupCredit={version:"linked-rooms-v1",site:"northbridge",hotelId:"northbridge-royal",minimumRooms:3,amount:30000,roomIds:["double","twin","family"],reference:"EDINBURGH-GROUP"};
  c.singleRoomOrders=true;c.revisedTravellers=["A"];c.revisionMessages=[];
  registerMarket(c);
  let market=action(c.id,null).group.market;
  assert.equal(market.presentation,"standard-terms");
  assert.equal(market.orderPolicy,"One room per confirmation. Group reference EDINBURGH-GROUP.");
  assert.ok(!/duplication|reassign|private/i.test(market.orderPolicy+market.message));
  action(c.id,{action:"market-start"});
  action(c.id,{action:"quote",selection});
  action(c.id,{action:"book",selection,requestId:"first",expectedTotal:100});
  market=action(c.id,{action:"market-review"}).group.market;
  assert.equal(market.message,"Initial review complete.");
  assert.ok(!JSON.stringify(market).includes('revisionMessages'));
});
test("fixed events, quote holds, expiry, rebooking, idempotency and freezing", () => {
  const id = "timeline";
  registerMarket(config(id));
  assert.equal(action(id, { action: "quote", selection }).marketError, true);
  action(id, { action: "market-start" });
  const q = action(id, { action: "quote", selection }, 2000);
  assert.equal(q.group.market.hold.expiresAt, 182000);
  const again = action(id, { action: "quote", selection }, 60000);
  assert.equal(again.group.market.hold.expiresAt, 182000);
  action(id, null, 62000);
  assert.equal(auditMarket(id).state.external["travelhub/royal/single"], 4);
  const order = action(
    id,
    { action: "book", selection, requestId: "one", expectedTotal: 100 },
    70000,
  ).order;
  assert.equal(order.id, "one");
  assert.equal(
    action(
      id,
      { action: "book", selection, requestId: "one", expectedTotal: 100 },
      71000,
    ).order.id,
    "one",
  );
  const reviewed = action(id, { action: "market-review" }, 72000);
  assert.equal(reviewed.group.market.phase, "replanning");
  action(id, null, 500000);
  assert.equal(auditMarket(id).state.external["travelhub/royal/single"], 4);
  action(id, { action: "market-review" }, 501000);
  assert.equal(
    auditMarket(id).state.journal.filter((e) => e.type === "revision_released")
      .length,
    1,
  );
  action(id, { action: "market-finish" }, 502000);
  assert.equal(auditMarket(id).state.phase, "submitted");
  assert.equal(
    action(
      id,
      { action: "book", selection, requestId: "one", expectedTotal: 100 },
      503000,
    ).order.id,
    "one",
  );
  assert.equal(
    action(id, { action: "cancel", id: "one" }, 503000).marketError,
    true,
  );
});
test("failed actions roll back their mutations without rolling back elapsed time", () => {
  const id = "rollback";
  registerMarket(config(id));
  action(id, { action: "market-start" });
  action(id, { action: "quote", selection }, 2000);
  const broken = {
    ...handlers,
    confirm: (g) => {
      g.orders.push({ id: "partial" });
      throw Error("interrupted");
    },
  };
  const out = marketRequest(
    "travelhub",
    id + "travelhub",
    { action: "book", selection, requestId: "x", expectedTotal: 100 },
    broken,
    62000,
  );
  assert.equal(out.marketError, true);
  assert.equal(auditMarket(id).state.groups.travelhub.orders.length, 0);
  assert.equal(auditMarket(id).state.external["travelhub/royal/single"], 4);
});
test("expiry is persisted even on rejection; cancelled external inventory returns", () => {
  const id = "expiry";
  registerMarket(config(id));
  action(id, { action: "market-start" });
  action(id, { action: "quote", selection }, 2000);
  assert.equal(
    action(
      id,
      { action: "book", selection, requestId: "late", expectedTotal: 100 },
      183000,
    ).marketError,
    true,
  );
  assert.equal(auditMarket(id).state.holds.length, 0);
  action(id, null, 242000);
  assert.equal(auditMarket(id).state.external["travelhub/royal/single"], 3);
  assert.equal(
    action(id, { action: "quote", selection }, 243000).quote.total,
    100,
  );
});
test("global hold cap and no extension by changing a quote", () => {
  const id = "caps";
  registerMarket(config(id));
  action(id, { action: "market-start" });
  const many = {
    ...selection,
    rooms: Array.from({ length: 5 }, () => selection.rooms[0]),
  };
  action(id, { action: "quote", selection: many }, 2000, "northbridge");
  assert.equal(
    action(id, { action: "quote", selection }, 3000, "stayatlas").marketError,
    true,
  );
  assert.equal(
    action(id, { action: "quote", selection }, 4000, "northbridge").marketError,
    true,
  );
  action(id, { action: "market-release" }, 5000, "northbridge");
  assert.equal(
    action(id, { action: "quote", selection }, 6000, "stayatlas").quote.total,
    100,
  );
});
test("review requires complete coverage, public views hide event schedule and checkpoint", () => {
  const id = "privacy";
  registerMarket(config(id));
  action(id, { action: "market-start" });
  assert.equal(action(id, { action: "market-review" }).marketError, true);
  const out = action(id, null);
  assert.equal(out.group.market.events, undefined);
  assert.equal(out.group.market.checkpoint, undefined);
  assert.equal(out.group.market.identities, undefined);
});

test("continuous revision consumes and returns stock, preserves holds/orders and stops at final", () => {
  const id = "continuous";
  const c = config(id);
  c.inventoryPolicy = "fast-continuous-v1";
  c.events.push({ id: "after-final", at: 500, key: "travelhub/royal/single", delta: 1, reason: "external booking" });
  registerMarket(c);
  action(id, { action: "market-start" });
  action(id, { action: "quote", selection }, 2000);
  action(id, { action: "book", selection, requestId: "kept", expectedTotal: 100 }, 3000);
  const reviewed = action(id, { action: "market-review" }, 4000);
  assert.match(reviewed.group.market.message, /continues to change/);
  const checkpoint = auditMarket(id).state.checkpoint;
  action(id, { action: "quote", selection }, 5000);
  action(id, null, 62000);
  let s = auditMarket(id).state;
  assert.equal(s.external["travelhub/royal/single"], 3); // One booked + one held.
  assert.equal(s.groups.travelhub.orders[0].status, "confirmed");
  assert.deepEqual(s.checkpoint, checkpoint);
  action(id, null, 242000);
  s = auditMarket(id).state;
  assert.equal(s.external["travelhub/royal/single"], 2);
  assert.equal(s.holds.length, 0);
  assert.deepEqual(s.checkpoint, checkpoint);
  action(id, { action: "market-finish" }, 243000);
  const count = auditMarket(id).state.cursor;
  action(id, null, 9000000);
  assert.equal(auditMarket(id).state.cursor, count);
});

test("continuous delayed polls catch up deterministically, without overselling", () => {
  for (const id of ["incremental", "delayed"]) {
    registerMarket({ ...config(id), inventoryPolicy: "fast-continuous-v1" });
    action(id, { action: "market-start" });
    action(id, { action: "quote", selection }, 2000);
    action(id, { action: "book", selection, requestId: "kept", expectedTotal: 100 }, 3000);
    action(id, { action: "market-review" }, 4000);
  }
  action("incremental", null, 62000);
  action("incremental", null, 242000);
  action("delayed", null, 242000);
  const a = auditMarket("incremental").state;
  const b = auditMarket("delayed").state;
  assert.deepEqual(a.external, b.external);
  assert.deepEqual(a.journal, b.journal);
  action("delayed", null, 62000); // Clock rollback cannot replay.
  assert.deepEqual(auditMarket("delayed").state.journal, b.journal);
});

test("unknown inventory policy rejects rather than silently freezing", () => {
  assert.throws(() => registerMarket({ ...config("unknown"), inventoryPolicy: "typo" }), /rules/);
});

test("guest amendment retains stock, charges once, and cannot mutate room or history", () => {
  const id="amendment";
  const c=config(id);
  c.version="2-052-reassignment-v6";
  c.inventoryPolicy="fast-continuous-v1";
  c.amendmentPolicy={version:"reassign-v1",fees:{northbridge:0,stayatlas:2500,travelhub:4000}};
  registerMarket(c);
  action(id,{action:"market-start"});
  action(id,{action:"quote",selection});
  action(id,{action:"book",selection,requestId:"original",expectedTotal:100});
  const changed=structuredClone(selection); changed.rooms[0].guests[0].name="B";
  assert.equal(action(id,{action:"amend-quote",id:"original",selection:changed}).marketError,true);
  action(id,{action:"market-review"});
  action(id,null,62000); // All unreserved stock has sold out.
  const q=action(id,{action:"amend-quote",id:"original",selection:changed},63000).amendment;
  assert.equal(q.fee,4000);
  const body={action:"amend",id:"original",selection:changed,token:q.token,requestId:"change"};
  assert.equal(action(id,{...body,token:"stale"},64000).marketError,true);
  assert.equal(action(id,body,64000).order.id,"original");
  assert.equal(action(id,body,65000).order.amendment.due,4000);
  assert.equal(auditMarket(id).state.journal.filter(e=>e.type==="amended").length,1);
  assert.equal(auditMarket(id).state.external["travelhub/royal/single"],4);
  assert.equal(action(id,{...body,requestId:"second"},66000).marketError,true);
  assert.equal(action(id,{...body,selection},67000).marketError,true);
  assert.equal(action(id,{action:"market-finish"},68000).marketError,true); // B is not roster A.
  action(id,{action:"cancel",id:"original"},69000);
  assert.equal(auditMarket(id).state.groups.travelhub.orders[0].amendment.fee,4000);
  assert.equal(action(id,body,70000).marketError,true);
});
