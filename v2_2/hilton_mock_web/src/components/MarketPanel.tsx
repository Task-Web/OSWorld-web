"use client";
import { useEffect, useRef, useState } from "react";
import styles from "./MarketPanel.module.css";

type GroupSettlement = {
  gross: number;
  losses: number;
  amendments: number;
  qualifyingRooms: number;
  credit: number;
  coach: number;
  total: number;
};

type MarketOrderRef = { id: string; hotel?: string };

export type MarketSummary = {
  phase: string;
  message: string;
  presentation?: string;
  orderPolicy?: string;
  transport?: boolean;
  serverTime: number;
  hold?: { expiresAt: number } | null;
  groupCredit?: { reference: string } | null;
  settlement?: GroupSettlement;
  cancellationOrders?: MarketOrderRef[];
  amendmentPolicy?: { fee: number; description: string } | null;
};

type CancelPreview = {
  id: string;
  token: string;
  refunded: number;
  retained: number;
  creditLost: number;
  netRefund: number;
  settlement: GroupSettlement;
};

const PHASE_LABELS: Record<string, string> = {
  ready: "Ready to book",
  booking: "Booking open",
  replanning: "Revision open",
  submitted: "Itinerary submitted",
};

/** Shared optional lifecycle controls; no future schedule or evaluator data. */
export default function MarketPanel({
  initialMarket,
  refreshSignal,
  onGroup,
}: {
  initialMarket?: MarketSummary;
  refreshSignal?: number;
  onGroup: (group: unknown) => void;
}) {
  const [market, setMarket] = useState<MarketSummary | null>(
    initialMarket ?? null,
  );
  const [cancelPreview, setCancelPreview] = useState<CancelPreview | null>(
    null,
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [detailsOverride, setDetailsOverride] = useState<boolean | null>(null);
  const hasInitialMarket = useRef(Boolean(initialMarket));
  const lastRefreshSignal = useRef(refreshSignal ?? 0);
  const prevPhase = useRef<string | null>(initialMarket?.phase ?? null);
  const pollInFlightRef = useRef(false);
  const requestSeqRef = useRef(0);
  const lastAppliedSeqRef = useRef(0);

  useEffect(() => {
    if (initialMarket) {
      setMarket(initialMarket);
    }
  }, [initialMarket]);

  useEffect(() => {
    if (market?.phase && market.phase !== prevPhase.current) {
      if (prevPhase.current === "ready" && market.phase !== "ready") {
        setDetailsOverride(null);
      }
      prevPhase.current = market.phase;
    }
  }, [market?.phase]);

  async function request(action?: string, extra: Record<string, unknown> = {}) {
    const seq = ++requestSeqRef.current;
    const cookie = new URLSearchParams(location.search).get("cookie");
    const r = await fetch(
      "/api/group-stays" +
        (cookie ? "?cookie=" + encodeURIComponent(cookie) : ""),
      {
        method: action ? "POST" : "GET",
        credentials: "include",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        ...(action ? { body: JSON.stringify({ action, ...extra }) } : {}),
      },
    );
    const data = await r.json();
    if (!r.ok)
      throw Error(data.error || data.detail || "Market request failed");
    if (data.cancellationPreview)
      setCancelPreview({ id: String(extra.id ?? ""), ...data.cancellationPreview });
    if (action === "cancel") setCancelPreview(null);
    if (data.group?.market && seq > lastAppliedSeqRef.current) {
      lastAppliedSeqRef.current = seq;
      setMarket(data.group.market);
      onGroup(data.group);
    }
  }

  const requestRef = useRef(request);
  requestRef.current = request;

  useEffect(() => {
    let live = true;
    const poll = () => {
      if (!live || pollInFlightRef.current) return;
      pollInFlightRef.current = true;
      requestRef
        .current()
        .catch((e) => {
          if (live) setError(e instanceof Error ? e.message : String(e));
        })
        .finally(() => {
          pollInFlightRef.current = false;
        });
    };
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        poll();
      }
    };
    const handleFocus = () => {
      poll();
    };
    if (!hasInitialMarket.current) poll();
    const timer = setInterval(poll, 5000);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("focus", handleFocus);
    return () => {
      live = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("focus", handleFocus);
    };
    // Each parent's state setter is stable. Never reset its unsent form/selection.
  }, []);

  useEffect(() => {
    const next = refreshSignal ?? 0;
    if (next !== lastRefreshSignal.current) {
      lastRefreshSignal.current = next;
      requestRef.current().catch((e) => setError(e.message));
    }
  }, [refreshSignal]);

  if (!market) return null;
  const money = (n: number) => `£${(n / 100).toFixed(2)}`;
  const isReady = market.phase === "ready";
  const isOpen =
    detailsOverride !== null
      ? detailsOverride
      : !isReady || Boolean(cancelPreview);
  const actions: [string, string][] =
    market.phase === "ready"
      ? [["market-start", "Start booking session"]]
      : market.phase === "booking"
        ? [["market-review", "Submit initial itinerary for review"]]
        : market.phase === "replanning"
          ? [["market-finish", "Submit final revised itinerary"]]
          : [];

  return (
    <section
      aria-label="Group itinerary coordination"
      className={styles.panel}
    >
      <div className={`${styles.header} ${isOpen ? styles.headerOpen : ""}`}>
        <div className={styles.summary}>
          <div className={styles.headingRow}>
            <strong className={styles.title}>Group Booking Desk</strong>
            {market.groupCredit?.reference && (
              <span className={styles.refBadge}>
                {market.groupCredit.reference}
              </span>
            )}
            <span className={styles.phaseBadge}>
              {PHASE_LABELS[market.phase] || market.phase}
            </span>
          </div>
          <p className={styles.statusText}>{market.message}</p>
        </div>

        <div className={styles.actions}>
          {[
            ...actions,
            ...(market.hold
              ? ([["market-release", "Release this quote hold"]] as [
                  string,
                  string,
                ][])
              : []),
          ].map(([action, label]) => (
            <button
              key={action}
              type="button"
              disabled={busy}
              className={
                action === "market-release"
                  ? styles.secondaryBtn
                  : styles.primaryBtn
              }
              onClick={async () => {
                setBusy(true);
                setError("");
                try {
                  await request(action);
                } catch (e) {
                  setError(e instanceof Error ? e.message : String(e));
                } finally {
                  setBusy(false);
                }
              }}
            >
              {label}
            </button>
          ))}
          <button
            type="button"
            className={styles.toggleBtn}
            aria-expanded={isOpen}
            onClick={() => setDetailsOverride(!isOpen)}
          >
            {isOpen ? "Hide details" : "Group details"}
          </button>
        </div>
      </div>

      {market.hold && (
        <p className={styles.holdNotice}>
          Quote reserved for{" "}
          {Math.max(
            0,
            Math.ceil((market.hold.expiresAt - market.serverTime) / 1000),
          )}{" "}
          seconds. Refreshing does not extend it.
        </p>
      )}

      {isOpen && (
        <div className={styles.body}>
          {market.groupCredit && (
            <section
              aria-label="Linked group reservations"
              className={styles.linked}
            >
              <div className={styles.linkedHead}>
                <h3>Group reference {market.groupCredit.reference}</h3>
                {market.orderPolicy && (
                  <p className={styles.policyLine}>{market.orderPolicy}</p>
                )}
              </div>
              {market.presentation === "standard-terms" ? (
                <details className={styles.details}>
                  <summary>Group rate terms</summary>
                  <p>
                    One £300 credit applies to three or more active Northbridge
                    Royal direct Double, Twin or Family room reservations under
                    this group reference. Other rooms and booking channels are
                    excluded. The credit is calculated from the current
                    qualifying reservations and applied once to the group
                    balance, separately from individual receipts. Individual
                    cancellation terms and eligibility requirements still apply.
                  </p>
                </details>
              ) : (
                <p>
                  Northbridge Royal direct bookings: keep at least three
                  confirmed rooms of types Double, Twin or Family to receive one
                  £300 group credit. Other room types and other booking sites do
                  not count. Names may change without losing the room count, but
                  personal eligibility discounts are revalidated. Cancelling
                  below three removes the credit; qualifying replacement
                  reservations restore it. Each room keeps its own refund terms.
                  The credit is accounted for separately, once, not per receipt.
                </p>
              )}
              {market.settlement && (
                <div className={styles.balance}>
                  <p>
                    Qualifying rooms: {market.settlement.qualifyingRooms}.
                    Current group credit: {money(market.settlement.credit)}.
                  </p>
                  <p>
                    Active room receipts {money(market.settlement.gross)} +
                    cancellation losses {money(market.settlement.losses)} +
                    amendment charges/retained reductions{" "}
                    {money(market.settlement.amendments)} + coach{" "}
                    {money(market.settlement.coach)} − group credit{" "}
                    {money(market.settlement.credit)} ={" "}
                    {market.transport
                      ? "hotel and activity-coach subtotal"
                      : "current trip total"}{" "}
                    {money(market.settlement.total)}.
                  </p>
                </div>
              )}
              {market.transport && (
                <p className={styles.note}>
                  Flights and airport transfers are billed separately by
                  StayAtlas. Include them in your whole-trip budget and
                  itinerary. This review submits all travel reservations
                  together.
                </p>
              )}
              {market.presentation !== "standard-terms" && (
                <p className={styles.note}>
                  During incomplete room reassignment this running total may
                  include duplicate guests; it is not a validation of the final
                  itinerary.
                </p>
              )}
              {market.phase !== "submitted" &&
                (market.cancellationOrders?.length ?? 0) > 0 && (
                  <div className={styles.inlineActions}>
                    {(market.cancellationOrders ?? []).map(
                      (o: MarketOrderRef) => (
                        <button
                          key={o.id}
                          type="button"
                          className={styles.secondaryBtn}
                          disabled={busy}
                          onClick={async () => {
                            setBusy(true);
                            setError("");
                            setCancelPreview(null);
                            try {
                              await request("cancel-quote", { id: o.id });
                            } catch (e) {
                              setError(
                                e instanceof Error ? e.message : String(e),
                              );
                            } finally {
                              setBusy(false);
                            }
                          }}
                        >
                          Review cancellation {o.id}
                        </button>
                      ),
                    )}
                  </div>
                )}
              {cancelPreview && (
                <div role="status" className={styles.cancelPreview}>
                  <p>
                    Cancel {cancelPreview.id}: room refund{" "}
                    {money(cancelPreview.refunded)}, retained room charges{" "}
                    {money(cancelPreview.retained)}, group credit lost{" "}
                    {money(cancelPreview.creditLost)}. Net hotel refund{" "}
                    {money(cancelPreview.netRefund)}. Resulting hotel and
                    activity-coach subtotal{" "}
                    {money(cancelPreview.settlement.total)}.
                  </p>
                  <div className={styles.inlineActions}>
                    <button
                      type="button"
                      className={styles.primaryBtn}
                      disabled={busy}
                      onClick={async () => {
                        setBusy(true);
                        setError("");
                        try {
                          await request("cancel", {
                            id: cancelPreview.id,
                            token: cancelPreview.token,
                          });
                        } catch (e) {
                          setError(e instanceof Error ? e.message : String(e));
                          setCancelPreview(null);
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      Confirm reviewed cancellation
                    </button>
                    <button
                      type="button"
                      className={styles.secondaryBtn}
                      onClick={() => setCancelPreview(null)}
                    >
                      Keep reservation
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}

          <div className={styles.policyStack}>
            {market.amendmentPolicy && (
              <details className={styles.details}>
                <summary>
                  Guest amendment terms · £
                  {(market.amendmentPolicy.fee / 100).toFixed(2)} per order
                </summary>
                <p>{market.amendmentPolicy.description}</p>
              </details>
            )}
            <details className={styles.details}>
              <summary>Quote hold &amp; booking policy</summary>
              <p>
                Reviewing a quote temporarily holds its selected rooms for 3
                minutes (up to 5 rooms held at one time under this group
                reference). Confirmed reservations retain their original booked
                terms.
              </p>
            </details>
          </div>
        </div>
      )}

      {error && (
        <p role="alert" className={styles.error}>
          {error}
        </p>
      )}
    </section>
  );
}
