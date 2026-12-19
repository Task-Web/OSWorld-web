/** Opt-in, durable cross-site market. Legacy identities never enter this store. */
import { createRequire } from "node:module";
import { createHash, timingSafeEqual } from "node:crypto";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
const requireNode = createRequire(resolve(process.cwd(), "package.json"));
const copy = (v) => structuredClone(v);
const hash = (v) =>
  createHash("sha256").update(JSON.stringify(v)).digest("hex");
const key = (site, hotel, room) => `${site}/${hotel}/${room}`;
function db() {
  if (!process.env.OSWORLD_MARKET_DB) return null;
  const path = resolve(process.env.OSWORLD_MARKET_DB);
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const { DatabaseSync } = requireNode("node:sqlite");
  const d = new DatabaseSync(path);
  d.exec(
    "PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE IF NOT EXISTS markets (id TEXT PRIMARY KEY, config TEXT NOT NULL, state TEXT NOT NULL); CREATE TABLE IF NOT EXISTS bindings (site TEXT NOT NULL, identity TEXT NOT NULL, market TEXT NOT NULL, PRIMARY KEY(site,identity));",
  );
  return d;
}
export function authorized(token) {
  const expected = process.env.OSWORLD_MARKET_ADMIN_TOKEN;
  return (
    !!expected &&
    typeof token === "string" &&
    Buffer.byteLength(token) === Buffer.byteLength(expected) &&
    timingSafeEqual(Buffer.from(token), Buffer.from(expected))
  );
}
function transaction(fn) {
  const d = db();
  if (!d) return null;
  try {
    d.exec("BEGIN IMMEDIATE");
    const out = fn(d);
    d.exec("COMMIT");
    return out;
  } catch (e) {
    d.exec("ROLLBACK");
    throw e;
  } finally {
    d.close();
  }
}
export function registerMarket(input) {
  if (!process.env.OSWORLD_MARKET_DB)
    throw Error("Market store is not configured");
  if (
    !/^[a-zA-Z0-9_-]{1,100}$/.test(input.id) ||
    !["2-052-dynamic-v5", "2-052-reassignment-v6", "2-052-reassignment-v7", "2-052-reallocation-v8", "2-052-pair-changes-v9", "2-052-dm-guests-v10", "2-052-travel-v11"].includes(input.version)
  )
    throw Error("Invalid market registration");
  if (["2-052-reassignment-v6", "2-052-reassignment-v7", "2-052-reallocation-v8", "2-052-pair-changes-v9", "2-052-dm-guests-v10", "2-052-travel-v11"].includes(input.version) &&
      (input.amendmentPolicy?.version !== "reassign-v1" ||
       JSON.stringify(input.amendmentPolicy.fees) !== JSON.stringify({northbridge:0,stayatlas:2500,travelhub:4000})))
    throw Error("Invalid amendment policy");
  if (["2-052-reallocation-v8", "2-052-pair-changes-v9", "2-052-dm-guests-v10", "2-052-travel-v11"].includes(input.version)) {
    const p = input.groupCredit;
    if (!p || p.version !== "linked-rooms-v1" || p.site !== "northbridge" ||
        p.hotelId !== "northbridge-royal" || p.minimumRooms !== 3 || p.amount !== 30000 ||
        JSON.stringify(p.roomIds) !== JSON.stringify(["double","twin","family"]) ||
        p.reference !== "EDINBURGH-GROUP" || input.singleRoomOrders !== true ||
        !Array.isArray(input.revisedTravellers) || !Array.isArray(input.revisionMessages))
      throw Error("Invalid linked-room contract");
  } else if (input.groupCredit || input.singleRoomOrders || input.revisedTravellers || input.revisionMessages) {
    throw Error("Linked-room rules require v8 or v9");
  }
  if (input.version === "2-052-dynamic-v5" && input.amendmentPolicy)
    throw Error("Legacy contract does not support amendments");
  if (
    ![undefined, "fast-continuous-v1"].includes(input.inventoryPolicy) ||
    input.holdSeconds !== 180 ||
    input.maxHeldRooms !== 5 ||
    !Array.isArray(input.events) ||
    input.events.length > (input.inventoryPolicy ? 4000 : 100)
  )
    throw Error("Invalid market rules");
  if (
    Object.keys(input.groups).sort().join() !==
    "northbridge,stayatlas,travelhub"
  )
    throw Error("Three booking sites required");
  if (Object.values(input.groups).some((g) => g.orders.length))
    throw Error("Only a fresh attempt can be registered");
  let last = -1;
  const ids = new Set();
  for (const e of input.events) {
    if (
      !Number.isInteger(e.at) ||
      e.at < last ||
      !Number.isInteger(e.delta) ||
      !e.delta ||
      ids.has(e.id) ||
      !Object.hasOwn(input.floors, e.key)
    )
      throw Error("Invalid event schedule");
    last = e.at;
    ids.add(e.id);
  }
  return transaction((d) => {
    const prior = d
      .prepare("SELECT config FROM markets WHERE id=?")
      .get(input.id);
    if (prior) {
      if (prior.config !== JSON.stringify(input))
        throw Error("Existing market registration differs");
      return { id: input.id, existing: true };
    }
    const s = {
      phase: "ready",
      startedAt: null,
      lastTime: 0,
      cursor: 0,
      external: {},
      holds: [],
      groups: copy(input.groups),
      journal: [],
      checkpoint: null,
      sequence: 0,
    };
    d.prepare("INSERT INTO markets VALUES (?,?,?)").run(
      input.id,
      JSON.stringify(input),
      JSON.stringify(s),
    );
    for (const [site, identity] of Object.entries(input.identities)) {
      if (!/^[a-zA-Z0-9_-]{1,100}$/.test(identity))
        throw Error("Invalid binding identity");
      d.prepare("INSERT INTO bindings VALUES (?,?,?)").run(
        site,
        identity,
        input.id,
      );
    }
    return { id: input.id, existing: false };
  });
}
function note(s, type, data, now) {
  s.journal.push({ seq: ++s.sequence, type, at: now, ...data });
}
function active(s, k) {
  const [site, hid, rid] = k.split("/");
  return s.groups[site].orders
    .filter((o) => o.status === "confirmed" && o.quote.hotelId === hid)
    .flatMap((o) => o.quote.lines)
    .filter((l) => l.roomId === rid).length;
}
function capacity(s, k) {
  const [site, hid, rid] = k.split("/");
  return s.groups[site].catalog.hotels
    .find((h) => h.id === hid)
    .rooms.find((r) => r.id === rid).inventory;
}
function held(s, k, except = "") {
  return s.holds
    .filter((h) => h.site !== except)
    .reduce((n, h) => n + (h.rooms[k] || 0), 0);
}
function expire(s, now) {
  for (const h of s.holds.filter((h) => h.expiresAt <= now))
    note(
      s,
      "hold_expired",
      { site: h.site, fingerprint: h.fingerprint },
      h.expiresAt,
    );
  s.holds = s.holds.filter((h) => h.expiresAt > now);
}
function tick(s, c, now) {
  now = Math.max(now, s.lastTime); // Host-clock rollback never replays events.
  if (
    s.phase === "booking" ||
    (s.phase === "replanning" && c.inventoryPolicy === "fast-continuous-v1")
  )
    while (
      s.cursor < c.events.length &&
      s.startedAt + c.events[s.cursor].at * 1000 <= now
    ) {
      const e = c.events[s.cursor++],
        at = s.startedAt + e.at * 1000;
      expire(s, at);
      const previous = s.external[e.key] || 0;
      const free = Math.max(
        0,
        capacity(s, e.key) -
          active(s, e.key) -
          held(s, e.key) -
          (c.floors[e.key] || 0) -
          previous,
      );
      const delta =
        e.delta > 0 ? Math.min(e.delta, free) : -Math.min(-e.delta, previous);
      s.external[e.key] = previous + delta;
      note(
        s,
        "inventory_event",
        { id: e.id, key: e.key, requested: e.delta, delta, reason: e.reason },
        at,
      );
    }
  expire(s, now);
  s.lastTime = now;
}
export function settlement(s, c) {
  let gross = 0, losses = 0, amendments = 0, rooms = 0;
  const hotels = new Set();
  const p = c.groupCredit;
  for (const [site, g] of Object.entries(s.groups)) for (const o of g.orders) {
    amendments += o.amendment ? o.amendment.fee + o.amendment.retainedReduction : 0;
    if (o.status === "cancelled") { losses += o.cancellation.retained; continue; }
    gross += o.quote.total;
    hotels.add(o.quote.hotelId);
    if (p && site === p.site && o.quote.hotelId === p.hotelId && o.quote.lines.length === 1 &&
        p.roomIds.includes(o.quote.lines[0].roomId)) rooms++;
  }
  const credit = p && rooms >= p.minimumRooms ? p.amount : 0;
  const coach = hotels.size > 1 ? 18000 : 0;
  return {gross, losses, amendments, qualifyingRooms:rooms, credit, coach,
    total:gross + losses + amendments + coach - credit};
}
function view(s, site, forQuote = false, continuous = false, amendmentPolicy = null, config = null) {
  const g = copy(s.groups[site]);
  for (const h of g.catalog.hotels)
    for (const r of h.rooms) {
      const k = key(site, h.id, r.id);
      r.inventory -= (s.external[k] || 0) + held(s, k, forQuote ? site : "");
    }
  g.market = {
    ...(["2-052-pair-changes-v9", "2-052-dm-guests-v10", "2-052-travel-v11"].includes(config?.version) ? {presentation:"standard-terms"} : {}),
    ...(config?.groupCredit ? {groupCredit:copy(config.groupCredit), settlement:settlement(s,config),
      cancellationOrders:g.orders.filter(o=>o.status==="confirmed").map(o=>({id:o.id,hotel:o.quote.hotelName})),
      orderPolicy:["2-052-pair-changes-v9", "2-052-dm-guests-v10", "2-052-travel-v11"].includes(config.version)
        ? "One room per confirmation. Group reference EDINBURGH-GROUP."
        : "One room per confirmation. This trip's reservations are automatically linked to EDINBURGH-GROUP. Temporary guest duplication during room reassignment is allowed; final submission must cover only the current travellers exactly once."} : {}),
    amendmentPolicy: amendmentPolicy ? {
      fee: amendmentPolicy.fees[site],
      description: "After initial review, confirmed single-room orders allow one guest amendment. Hotel, room type, stay window, extra bed and voucher remain fixed. Guest dates, breakfasts and eligibility discounts are revalidated. Pay any price increase plus the amendment fee; price reductions are not refunded. Amendment charges remain non-refundable if you later cancel. Multi-room orders must be kept or cancelled as a whole."
    } : null,
    transport: config?.transport === true,
    phase: s.phase,
    serverTime: s.lastTime,
    startedAt: s.startedAt,
    hold: s.holds.find((h) => h.site === site) || null,
    message:
      ["2-052-pair-changes-v9", "2-052-dm-guests-v10", "2-052-travel-v11"].includes(config?.version)
        ? ({ready:"Booking session not started.",booking:"Booking session open.",replanning:"Initial review complete.",submitted:"Final itinerary submitted."}[s.phase])
        : s.phase === "replanning"
        ? (continuous
          ? "A new private requirement is waiting in TeamChat. Availability continues to change while you revise your bookings."
          : "A new private requirement is waiting in TeamChat. External inventory is now frozen.")
        : s.phase === "submitted"
          ? "Final revision submitted. Check your public itinerary is up to date."
          : (continuous
            ? "Prices are fixed. Availability can change throughout booking and revision."
            : "Prices are fixed. Availability can change until the initial itinerary is submitted."),
  };
  // Never return future events, other sites' identities, checkpoint or hidden DM.
  return g;
}
function coverage(s, c, relocated = false) {
  const locations = new Map();
  const rooms = new Map();
  for (const g of Object.values(s.groups))
    for (const o of g.orders.filter((o) => o.status === "confirmed"))
      for (const l of o.quote.lines)
        for (const p of l.guests) {
          if (locations.has(p.name)) throw Error("Duplicate active traveller");
          locations.set(p.name, o.quote.hotelId);
          rooms.set(p.name, l.roomId);
        }
  if (
    [...locations.keys()].sort().join("|") !==
    [...(relocated && c.revisedTravellers ? c.revisedTravellers : c.travellers)].sort().join("|")
  )
    throw Error("Confirm accommodation for every traveller before submitting");
  if (
    relocated &&
    c.relocateNames.some((n) => locations.get(n) !== c.relocateHotel)
  )
    throw Error("The revised hotel requirement is not yet satisfied");
  if (relocated && c.revisedRooms && Object.entries(c.revisedRooms).some(([name, allowed]) => !allowed.includes(rooms.get(name))))
    throw Error("The revised room requirements are not yet satisfied");
}

function amendment(s, c, site, body, handlers, now) {
  if (!c.amendmentPolicy || s.phase !== "replanning")
    throw Error("Guest amendments are available only after initial review");
  const order = s.groups[site].orders.find(o => o.id === body.id);
  if (!order || order.status !== "confirmed") throw Error("Confirmed order required");
  const selection = handlers.normalize(body.selection);
  const replay = order.amendment;
  if (body.action === "amend" && replay?.requestId === body.requestId) {
    if (replay.fingerprint !== hash(selection) || replay.token !== body.token)
      throw Error("Amendment replay payload changed");
    return {order:copy(order)};
  }
  if (replay) throw Error("This order has already used its guest amendment");
  const old = order.quote;
  if (old.lines.length !== 1 || selection.rooms.length !== 1 ||
      selection.hotelId !== old.hotelId || selection.rooms[0].roomId !== old.lines[0].roomId ||
      !!selection.rooms[0].extraBed !== !!old.lines[0].extraBed ||
      (selection.couponCode || "") !== (old.couponCode || ""))
    throw Error("Amend only guests on a single-room order; keep hotel, room, extra bed and voucher");
  // Remove this reservation only from the quoting copy. Never release actual stock.
  const group = view(s, site, true);
  group.orders = group.orders.filter(o => o.id !== order.id);
  if (c.groupCredit) {
    // In this quoting copy only, hide existing guest names from the commerce
    // duplicate-name guard. Keep every reservation and room allocation intact.
    // Otherwise a three-way exchange has no legal first move. Final coverage
    // still rejects duplicates/withdrawn guests. Canonical receipts are untouched.
    for (const reserved of group.orders) for (const line of reserved.quote.lines)
      line.guests = line.guests.map((p,i)=>({...p,name:`Reserved ${reserved.id} ${i}`}));
  }
  const quote = handlers.quote(group, selection);
  if (JSON.stringify(quote) === JSON.stringify(old)) throw Error("No guest changes");
  const fee = c.amendmentPolicy.fees[site];
  const retainedReduction = Math.max(0, old.total - quote.total);
  const due = fee + Math.max(0, quote.total - old.total);
  const token = hash({id:order.id,old,selection,quote,fee});
  const preview = {quote,fee,retainedReduction,due,token};
  if (c.groupCredit) {
    const projected = copy(s);
    const updated = projected.groups[site].orders.find(o=>o.id===order.id);
    updated.quote = quote;
    updated.amendment = {fee,retainedReduction};
    preview.settlement = settlement(projected,c);
  }
  if (body.action === "amend-quote") return {amendment:preview};
  if (!/^[a-zA-Z0-9_-]{1,100}$/.test(body.requestId || "") || body.token !== token)
    throw Error("Review the current amendment before confirming");
  order.amendment = {requestId:body.requestId,fingerprint:hash(selection),token,
    originalQuote:copy(old),fee,retainedReduction,due};
  order.quote = quote;
  order.selectionKey = JSON.stringify(selection);
  note(s,"amended",{site,order:copy(order)},now);
  return {order:copy(order)};
}
function apply(s, c, site, body, handlers, now) {
  const action = body?.action;
  if (action === "market-start") {
    if (s.phase === "ready") {
      s.phase = "booking";
      s.startedAt = now;
      note(s, "started", {}, now);
    }
    return {};
  }
  if (action === "market-review") {
    if (s.phase === "replanning" || s.phase === "submitted") return {};
    if (s.phase !== "booking") throw Error("Start the booking session first");
    coverage(s, c);
    s.holds = [];
    s.checkpoint = {
      groups: copy(s.groups),
      external: copy(s.external),
      at: now,
      journalSequence: s.sequence,
    };
    s.phase = "replanning";
    note(s, "revision_released", {}, now);
    return {};
  }
  if (action === "market-finish") {
    if (s.phase === "submitted") return {};
    if (s.phase !== "replanning")
      throw Error("Submit the initial itinerary first");
    coverage(s, c, true);
    s.holds = [];
    s.phase = "submitted";
    note(s, "final_submitted", {}, now);
    return {};
  }
  if (action === "market-release") {
    s.holds = s.holds.filter((h) => h.site !== site);
    note(s, "hold_released", { site }, now);
    return {};
  }
  const canonical = s.groups[site];
  if (c.singleRoomOrders && body.selection && handlers.normalize(body.selection).rooms.length !== 1)
    throw Error("This group uses one room per confirmation; create separate reservations");
  if (["amend-quote", "amend"].includes(action))
    return amendment(s,c,site,body,handlers,now);
  if (["book", "confirm"].includes(action)) {
    const old = canonical.orders.find((o) => o.requestId === body.requestId);
    if (old) {
      // Delegate replay payload checks to the original commerce implementation.
      return {
        order: handlers.confirm(
          copy(canonical),
          body.selection,
          body.requestId,
          body.expectedTotal,
        ),
      };
    }
  }
  if (s.phase === "ready" || s.phase === "submitted")
    throw Error("Booking changes are not available in this phase");
  const group = view(s, site, true);
  delete group.market;
  let result = {};
  if (action === "quote") {
    const quote = handlers.quote(group, body.selection),
      fingerprint = hash(body.selection);
    const existing = s.holds.find((h) => h.site === site);
    if (existing && existing.fingerprint !== fingerprint)
      throw Error(
        "Release the current quote hold before changing the selection",
      );
    if (!existing) {
      const rooms = {};
      for (const l of quote.lines) {
        const k = key(site, quote.hotelId, l.roomId);
        rooms[k] = (rooms[k] || 0) + 1;
      }
      const n =
        Object.values(rooms).reduce((a, b) => a + b, 0) +
        s.holds.reduce(
          (a, h) => a + Object.values(h.rooms).reduce((x, y) => x + y, 0),
          0,
        );
      if (n > c.maxHeldRooms)
        throw Error("At most five rooms may be held across all channels");
      s.holds.push({
        site,
        rooms,
        fingerprint,
        total: quote.total,
        expiresAt: now + c.holdSeconds * 1000,
      });
      note(
        s,
        "hold_created",
        { site, fingerprint, rooms, expiresAt: now + c.holdSeconds * 1000 },
        now,
      );
    }
    result = { quote };
  } else if (["book", "confirm"].includes(action)) {
    const h = s.holds.find(
      (h) => h.site === site && h.fingerprint === hash(body.selection),
    );
    if (!h || h.total !== body.expectedTotal)
      throw Error(
        "Quote hold expired or changed. Review availability and obtain a new quote.",
      );
    const order = handlers.confirm(
      group,
      body.selection,
      body.requestId,
      body.expectedTotal,
    );
    delete group.draft;
    if (site === "stayatlas" && order.id.startsWith("NB-"))
      order.id = "SA-" + order.id.slice(3);
    s.holds = s.holds.filter((h) => h.site !== site);
    result = { order };
    note(s, "booked", { site, order: copy(order) }, now);
  } else if (action === "cancel" || (action === "cancel-quote" && c.groupCredit)) {
    const old = canonical.orders.find(
      (o) => o.id === (body.id || body.orderId),
    );
    if (old?.status === "cancelled") return { order: copy(old) };
    const order = handlers.cancel(group, body.id || body.orderId);
    if (c.groupCredit) {
      const projected = copy(s);
      projected.groups[site] = group;
      const before = settlement(s,c), after = settlement(projected,c);
      const token = hash({site,id:order.id,orders:Object.values(s.groups).map(g=>g.orders)});
      if (action === "cancel-quote") return {cancellationPreview:{
        token, refunded:order.cancellation.refunded, retained:order.cancellation.retained,
        creditLost:before.credit-after.credit, netRefund:before.total-after.total,
        settlement:after}};
      if (body.token !== token) throw Error("Review the current group cancellation before confirming");
    }
    result = { order };
    note(s, "cancelled", { site, order: copy(order) }, now);
  } else if (action === "draft") {
    group.draft = handlers.normalize(body.selection);
  } else throw Error("Unknown market action");
  group.catalog = canonical.catalog;
  s.groups[site] = group;
  return result;
}
/** All reads and writes serialize across Node workers/sites through SQLite.
 * @param {string} site
 * @param {string} identity
 * @param {any} body
 * @param {any} handlers
 * @param {number} now
 */
export function marketRequest(
  site,
  identity,
  body = null,
  handlers = null,
  now = Date.now(),
) {
  return transaction((d) => {
    const row = d
      .prepare(
        "SELECT m.* FROM markets m JOIN bindings b ON b.market=m.id WHERE b.site=? AND b.identity=?",
      )
      .get(site, identity);
    if (!row) return null;
    const c = JSON.parse(row.config);
    let s = JSON.parse(row.state);
    tick(s, c, now);
    const elapsed = copy(s);
    let result = {},
      error;
    try {
      if (body) {
        const previousPhase = s.phase;
        result = apply(s, c, site, body, handlers, s.lastTime);
        if (c.transport && s.phase !== previousPhase) {
          // Same SQLite transaction as the hotel phase: no half-committed review.
          const identity = c.identities.stayatlas;
          const row = d.prepare("SELECT state FROM transport_sessions WHERE identity=?").get(identity);
          if (!row) throw Error("Travel catalogue has not been initialized");
          const travel = JSON.parse(row.state);
          travel.startedAt = s.startedAt;
          if (s.phase === "replanning") s.checkpoint.transport = copy(travel);
          if (s.phase === "submitted") {
            travel.finishedAt = s.lastTime;
            s.transportFinal = copy(travel);
          }
          d.prepare("UPDATE transport_sessions SET state=? WHERE identity=?").run(JSON.stringify(travel), identity);
        }
      }
    } catch (e) {
      error = e;
      s = elapsed;
    }
    // Persist elapsed inventory/expiry even when a stale booking is rejected.
    d.prepare("UPDATE markets SET state=? WHERE id=?").run(
      JSON.stringify(s),
      row.id,
    );
    return error
      ? { error: error.message, marketError: true }
      : {
          ...result,
          group: view(s, site, false, c.inventoryPolicy === "fast-continuous-v1", c.amendmentPolicy, c),
        };
  });
}
export function auditMarket(id) {
  return transaction((d) => {
    const r = d.prepare("SELECT * FROM markets WHERE id=?").get(id);
    if (!r) throw Error("Unknown market");
    return {
      id: r.id,
      config: JSON.parse(r.config),
      state: JSON.parse(r.state),
    };
  });
}
