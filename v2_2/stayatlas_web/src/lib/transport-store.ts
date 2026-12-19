/** Durable, identity-scoped transport sessions. Operator registration is separate from browser actions. */
import { createRequire } from "node:module";
const requireNode = createRequire(import.meta.url);
import { dirname, resolve } from "node:path";
import { mkdirSync } from "node:fs";
import {
  act,
  createState,
  digest,
  publicState,
  registrationSchema,
  tick,
  type State,
} from "./transport";
function transact<T>(fn: (d: any) => T): T {
  const path = process.env.OSWORLD_MARKET_DB;
  if (!path) throw Error("Transport store is not configured");
  mkdirSync(dirname(resolve(path)), { recursive: true, mode: 0o700 });
  const { DatabaseSync } = requireNode("node:sqlite");
  const d = new DatabaseSync(path);
  let begun = false;
  try {
    d.exec(
      "PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; CREATE TABLE IF NOT EXISTS transport_sessions(identity TEXT PRIMARY KEY, registration TEXT NOT NULL, state TEXT NOT NULL); BEGIN IMMEDIATE;",
    );
    begun = true;
    const value = fn(d);
    d.exec("COMMIT");
    begun = false;
    return value;
  } catch (e) {
    if (begun) d.exec("ROLLBACK");
    throw e;
  } finally {
    d.close();
  }
}
export function registerTransport(raw: unknown) {
  const r = registrationSchema.parse(raw),
    state = createState(r),
    fingerprint = digest(r);
  return transact((d) => {
    const old = d
      .prepare("SELECT registration FROM transport_sessions WHERE identity=?")
      .get(r.identity);
    if (old) {
      if (old.registration !== fingerprint)
        throw Error("This transport session already has a different catalogue");
      return { identity: r.identity, existing: true };
    }
    d.prepare("INSERT INTO transport_sessions VALUES(?,?,?)").run(
      r.identity,
      fingerprint,
      JSON.stringify(state),
    );
    return { identity: r.identity, existing: false };
  });
}
function load(d: any, identity: string): State {
  const row = d
    .prepare("SELECT state FROM transport_sessions WHERE identity=?")
    .get(identity);
  if (!row)
    throw Error("No travel catalogue is available for this session yet.");
  return JSON.parse(row.state);
}
export function auditTransport(identity: string) {
  return transact((d) => load(d, identity));
}
export function startTransport(identity: string, now = Date.now()) {
  return transact((d) => {
    const s = load(d, identity);
    if (s.startedAt === null) s.startedAt = now;
    d.prepare("UPDATE transport_sessions SET state=? WHERE identity=?").run(
      JSON.stringify(s),
      identity,
    );
    return { identity, startedAt: s.startedAt };
  });
}
export function transportRequest(
  identity: string,
  action?: unknown,
  now = Date.now(),
) {
  const result = transact((d) => {
    const state = load(d, identity);
    tick(state, now);
    let next = structuredClone(state),
      output = {},
      error: string | undefined;
    try {
      if (action !== undefined) {
        if (next.finishedAt !== undefined) throw Error("Final itinerary submitted; booking changes are closed");
        if (next.startedAt === null) throw Error("Booking has not opened yet");
        output = act(next, action, now);
      }
    } catch (e) {
      next = state;
      error = e instanceof Error ? e.message : "Invalid action";
    }
    d.prepare("UPDATE transport_sessions SET state=? WHERE identity=?").run(
      JSON.stringify(next),
      identity,
    );
    return { value: { ...publicState(next), ...output }, error };
  });
  if (result.error) throw Error(result.error);
  return result.value;
}
