"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { GroupState } from "@/lib/group-stays";

export interface MarketSettlement {
  gross: number;
  losses: number;
  amendments: number;
  qualifyingRooms: number;
  credit: number;
  coach: number;
  total: number;
}

export interface MarketCancellationOrder {
  id: string;
  hotel: string;
}

export interface MarketState {
  presentation?: string;
  phase: string;
  serverTime: number;
  startedAt: number | null;
  hold: { expiresAt: number } | null;
  transport?: boolean;
  message: string;
  orderPolicy?: string;
  groupCredit?: {
    reference: string;
  };
  settlement?: MarketSettlement;
  cancellationOrders?: MarketCancellationOrder[];
  amendmentPolicy?: {
    fee: number;
    description: string;
  } | null;
}

interface CancelPreview {
  id: string;
  token: string;
  refunded: number;
  retained: number;
  creditLost: number;
  netRefund: number;
  settlement: MarketSettlement;
}

type GroupWithMarket = GroupState & { market?: MarketState };

const PHASE_LABELS: Record<string, string> = {
  ready: "Session ready",
  booking: "Booking open",
  replanning: "Revision open",
  submitted: "Itinerary submitted",
};

/** Shared optional lifecycle controls; no future schedule or evaluator data. */
export default function MarketPanel({
  initialMarket,
  onGroup,
}: {
  initialMarket?: MarketState;
  onGroup: (group: GroupWithMarket) => void;
}) {
  const [market, setMarket] = useState<MarketState | null>(
    initialMarket ?? null,
  );
  const [cancelPreview, setCancelPreview] = useState<CancelPreview | null>(
    null,
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const hasInitialMarket = useRef(Boolean(initialMarket));
  const pollInFlightRef = useRef(false);
  const requestSeqRef = useRef(0);
  const lastAppliedSeqRef = useRef(0);

  useEffect(() => {
    if (initialMarket) {
      setMarket(initialMarket);
    }
  }, [initialMarket]);

  const request = useCallback(
    async (action?: string, extra: Record<string, unknown> = {}) => {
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
        setCancelPreview({
          id: String(extra.id ?? ""),
          ...data.cancellationPreview,
        });
      if (action === "cancel") setCancelPreview(null);
      if (data.group?.market && seq > lastAppliedSeqRef.current) {
        lastAppliedSeqRef.current = seq;
        setMarket(data.group.market);
        onGroup(data.group);
      }
    },
    [onGroup],
  );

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
  }, []);

  if (!market) return null;

  const money = (n: number) => `£${(n / 100).toFixed(2)}`;
  const phaseLabel = PHASE_LABELS[market.phase] || market.phase;
  const isReady = market.phase === "ready";
  const settlement = market.settlement;
  const cancellationOrders = market.cancellationOrders ?? [];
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
      className={`gs-market gs-market--${market.phase}`}
    >
      <div className="gs-market-head">
        <div className="gs-market-title">
          <div className="gs-market-heading-row">
            <span className={`gs-market-pill gs-market-pill--${market.phase}`}>
              {phaseLabel}
            </span>
            <h2>
              {market.groupCredit
                ? `Group desk · ${market.groupCredit.reference}`
                : "Group booking desk"}
            </h2>
          </div>
          <p className="gs-market-subtitle">
            {isReady
              ? `${market.orderPolicy || "Compare room rates and availability below."} Start the booking session when you are ready to hold quotes and confirm rooms.`
              : `${market.message}${market.orderPolicy ? ` ${market.orderPolicy}` : ""}`}
          </p>
        </div>

        <div className="gs-market-actions">
          {market.hold && (
            <span className="gs-market-hold" role="status">
              Quote reserved for{" "}
              {Math.max(
                0,
                Math.ceil((market.hold.expiresAt - market.serverTime) / 1000),
              )}
              s · refreshing does not extend it
            </span>
          )}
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
              disabled={busy}
              className={
                action === "market-release" ? "gs-secondary" : undefined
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
        </div>
      </div>

      {!isReady && market.groupCredit && settlement && (
        <section
          aria-label="Linked group reservations"
          className="gs-market-ledger"
        >
          <div className="gs-market-metrics">
            <div>
              <small>Qualifying rooms</small>
              <strong>{settlement.qualifyingRooms}</strong>
            </div>
            <div>
              <small>Group credit</small>
              <strong>{money(settlement.credit)}</strong>
            </div>
            <div>
              <small>Active room receipts</small>
              <strong>{money(settlement.gross)}</strong>
            </div>
            <div>
              <small>
                {market.transport
                  ? "Hotel & coach subtotal"
                  : "Current trip total"}
              </small>
              <strong>{money(settlement.total)}</strong>
            </div>
          </div>
          <p className="gs-market-breakdown">
            Active room receipts {money(settlement.gross)} + cancellation losses{" "}
            {money(settlement.losses)} + amendment charges/retained reductions{" "}
            {money(settlement.amendments)} + coach {money(settlement.coach)} −
            group credit {money(settlement.credit)} ={" "}
            {market.transport
              ? "hotel and activity-coach subtotal"
              : "current trip total"}{" "}
            {money(settlement.total)}.
          </p>
          {market.transport && (
            <p className="gs-market-meta">
              Flights and airport transfers are billed separately by StayAtlas.
              Include them in your whole-trip budget and itinerary. This review
              submits all travel reservations together.
            </p>
          )}
          {market.presentation !== "standard-terms" && (
            <p className="gs-market-meta">
              During incomplete room reassignment this running total may include
              duplicate guests; it is not a validation of the final itinerary.
            </p>
          )}
          {market.phase !== "submitted" && cancellationOrders.length > 0 && (
            <div className="gs-market-cancel-list">
              {cancellationOrders.map((o) => (
                <button
                  key={o.id}
                  className="gs-secondary"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    setError("");
                    setCancelPreview(null);
                    try {
                      await request("cancel-quote", { id: o.id });
                    } catch (e) {
                      setError(e instanceof Error ? e.message : String(e));
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Review cancellation {o.id}
                </button>
              ))}
            </div>
          )}
          {cancelPreview && (
            <div role="status" className="gs-market-cancel-preview">
              <p>
                Cancel {cancelPreview.id}: room refund{" "}
                {money(cancelPreview.refunded)}, retained room charges{" "}
                {money(cancelPreview.retained)}, group credit lost{" "}
                {money(cancelPreview.creditLost)}. Net hotel refund{" "}
                {money(cancelPreview.netRefund)}. Resulting hotel and
                activity-coach subtotal {money(cancelPreview.settlement.total)}.
              </p>
              <div className="gs-market-cancel-actions">
                <button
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
                  className="gs-secondary"
                  onClick={() => setCancelPreview(null)}
                >
                  Keep reservation
                </button>
              </div>
            </div>
          )}
        </section>
      )}

      <div className="gs-market-details">
        {market.groupCredit && (
          <details>
            <summary>Group rate terms</summary>
            <p>
              One £300 credit applies to three or more active Northbridge Royal
              direct Double, Twin or Family room reservations under group
              reference {market.groupCredit.reference}. Other rooms and booking
              channels are excluded. The credit is calculated from the current
              qualifying reservations and applied once to the group balance,
              separately from individual receipts. Individual cancellation terms
              and eligibility requirements still apply.
            </p>
            {isReady && settlement && (
              <p>
                Qualifying rooms: {settlement.qualifyingRooms}. Current group
                credit: {money(settlement.credit)}. Current{" "}
                {market.transport
                  ? "hotel and activity-coach subtotal"
                  : "trip total"}
                : {money(settlement.total)}.
              </p>
            )}
          </details>
        )}

        {market.amendmentPolicy && (
          <details>
            <summary>
              Guest amendment terms · £
              {(market.amendmentPolicy.fee / 100).toFixed(2)} per order
            </summary>
            <p>{market.amendmentPolicy.description}</p>
          </details>
        )}

        <details>
          <summary>Quote holds &amp; partner travel billing</summary>
          <p>
            Reviewing a quote temporarily holds its selected rooms for 3 minutes
            (up to 5 rooms held at one time under this group reference). Confirmed
            orders retain their original booked terms.
            {market.transport
              ? " Flights and airport transfers are billed separately by StayAtlas and reviewed together when you submit your itinerary."
              : ""}
          </p>
        </details>
      </div>

      {error && (
        <p role="alert" className="gs-market-error">
          {error}
        </p>
      )}
    </section>
  );
}
