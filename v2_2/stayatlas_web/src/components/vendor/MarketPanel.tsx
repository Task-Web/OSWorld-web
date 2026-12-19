"use client";
import { useEffect, useRef, useState } from "react";
import { BriefcaseIcon, ChevronDownIcon } from "../../app/icons";
import {
  deskCancelPreviewKey,
  deskHoldKey,
  phaseLabel,
  QUOTE_HOLD_POLICY_TEXT,
  sanitizeMarketMessage,
  shouldAutoOpenDesk,
} from "../../lib/market-display";

type MarketPanelProps = {
  onGroup: (group: any) => void;
  id?: string;
  expanded?: boolean;
  onExpandedChange?: (open: boolean) => void;
  defaultExpanded?: boolean;
};

/** Shared optional group-booking desk controls; no future schedule or evaluator data. */
export default function MarketPanel({
  onGroup,
  id,
  expanded,
  onExpandedChange,
  defaultExpanded = false,
}: MarketPanelProps) {
  const [market, setMarket] = useState<any>(null);
  const [cancelPreview, setCancelPreview] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [internalOpen, setInternalOpen] = useState(defaultExpanded);

  const isControlled = typeof expanded === "boolean";
  const openState = isControlled ? expanded : internalOpen;
  const isControlledRef = useRef(isControlled);
  isControlledRef.current = isControlled;
  const onExpandedChangeRef = useRef(onExpandedChange);
  onExpandedChangeRef.current = onExpandedChange;
  const setOpen = (next: boolean) => {
    if (!isControlledRef.current) setInternalOpen(next);
    onExpandedChangeRef.current?.(next);
  };

  const holdKey = deskHoldKey(market?.hold);
  const cancelPreviewKey = deskCancelPreviewKey(cancelPreview);
  const prevNoticeKeysRef = useRef({ holdKey: "", cancelPreviewKey: "" });

  useEffect(() => {
    const next = { holdKey, cancelPreviewKey };
    const shouldOpen = shouldAutoOpenDesk(prevNoticeKeysRef.current, next);
    prevNoticeKeysRef.current = next;
    if (shouldOpen) {
      setOpen(true);
    }
  }, [holdKey, cancelPreviewKey]);

  async function request(action?: string, extra: any = {}) {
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
      throw Error(data.error || data.detail || "Unable to update group desk");
    if (data.cancellationPreview)
      setCancelPreview({ id: extra.id, ...data.cancellationPreview });
    if (action === "cancel") setCancelPreview(null);
    if (data.group?.market) {
      setMarket(data.group.market);
      onGroup(data.group);
    }
  }

  useEffect(() => {
    let live = true;
    const poll = () => {
      if (live) request().catch((e) => setError(e.message));
    };
    poll();
    const timer = setInterval(poll, 5000);
    return () => {
      live = false;
      clearInterval(timer);
    };
    // Each parent's state setter is stable. Never reset its unsent form/selection.
  }, []);

  if (!market) return null;

  const money = (n: number) => `£${(n / 100).toFixed(2)}`;
  const actions: [string, string][] =
    market.phase === "ready"
      ? [["market-start", "Start booking session"]]
      : market.phase === "booking"
        ? [["market-review", "Submit initial itinerary for review"]]
        : market.phase === "replanning"
          ? [["market-finish", "Submit final revised itinerary"]]
          : [];

  const holdSeconds = market.hold
    ? Math.max(0, Math.ceil((market.hold.expiresAt - market.serverTime) / 1000))
    : 0;
  const isOpen = openState;
  const statusText = sanitizeMarketMessage(market.phase, market.message);
  const inlineStatusText = statusText.replace(/\.$/, "");

  return (
    <section
      id={id}
      aria-label="Group booking desk"
      className={"group-desk" + (isOpen ? " is-open" : "")}
    >
      <div className="group-desk-bar">
        <div className="group-desk-summary">
          <div className="group-desk-heading">
            <span className="group-desk-icon">
              <BriefcaseIcon size={16} />
            </span>
            <strong>Group Booking Desk</strong>
            {market.groupCredit?.reference && (
              <span className="group-desk-ref">
                {market.groupCredit.reference}
              </span>
            )}
            <span className={"group-desk-phase phase-" + market.phase}>
              {phaseLabel(market.phase)}
            </span>
          </div>
          <p className="group-desk-meta">
            {market.groupCredit ? (
              <>
                {inlineStatusText} · Qualifying rooms:{" "}
                <b>{market.settlement.qualifyingRooms}</b> · Group credit:{" "}
                <b>{money(market.settlement.credit)}</b> · Subtotal:{" "}
                <b>{money(market.settlement.total)}</b>
              </>
            ) : (
              statusText
            )}
          </p>
        </div>

        <div className="group-desk-controls">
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
                  ? "desk-secondary-btn"
                  : "primary desk-primary-btn"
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
            className="desk-toggle-btn"
            aria-expanded={isOpen}
            onClick={() => setOpen(!isOpen)}
          >
            <span>{isOpen ? "Hide details" : "Group details"}</span>
            <ChevronDownIcon
              size={15}
              className={"desk-chevron" + (isOpen ? " rotated" : "")}
            />
          </button>
        </div>
      </div>

      {isOpen && (
        <div className="group-desk-body">
          {market.hold && (
            <div className="group-desk-hold" role="status">
              Quote held for <strong>{holdSeconds} seconds</strong>. Refreshing
              does not extend the hold.
            </div>
          )}

          {market.groupCredit && (
            <section
              aria-label="Linked group reservations"
              className="group-desk-section"
            >
              <div className="group-desk-subhead">
                <h3>Group reference {market.groupCredit.reference}</h3>
                {market.orderPolicy && <p>{market.orderPolicy}</p>}
              </div>

              <dl className="group-ledger">
                <div>
                  <dt>Active room receipts</dt>
                  <dd>{money(market.settlement.gross)}</dd>
                </div>
                <div>
                  <dt>Cancellation losses</dt>
                  <dd>{money(market.settlement.losses)}</dd>
                </div>
                <div>
                  <dt>Amendment charges</dt>
                  <dd>{money(market.settlement.amendments)}</dd>
                </div>
                <div>
                  <dt>Activity coach</dt>
                  <dd>{money(market.settlement.coach)}</dd>
                </div>
                <div>
                  <dt>
                    Group credit ({market.settlement.qualifyingRooms} qualifying{" "}
                    {market.settlement.qualifyingRooms === 1 ? "room" : "rooms"})
                  </dt>
                  <dd className="credit-value">
                    {market.settlement.credit > 0
                      ? `−${money(market.settlement.credit)}`
                      : money(0)}
                  </dd>
                </div>
                <div className="ledger-total">
                  <dt>
                    {market.transport
                      ? "Hotel & activity-coach subtotal"
                      : "Current trip total"}
                  </dt>
                  <dd>{money(market.settlement.total)}</dd>
                </div>
              </dl>

              {market.transport && (
                <p className="group-desk-note">
                  Flights and airport transfers are booked and billed separately
                  by StayAtlas. Include them in your whole-trip budget;
                  submitting here reviews all travel reservations together.
                </p>
              )}

              {market.phase !== "submitted" &&
                market.cancellationOrders?.length > 0 && (
                  <div className="group-cancel-bar">
                    <span className="group-cancel-label">
                      Linked cancellations:
                    </span>
                    {market.cancellationOrders.map((o: any) => (
                      <button
                        key={o.id}
                        type="button"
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
                    ))}
                  </div>
                )}

              {cancelPreview && (
                <div role="status" className="group-cancel-preview">
                  <p>
                    Cancel <strong>{cancelPreview.id}</strong>: room refund{" "}
                    {money(cancelPreview.refunded)}, retained room charges{" "}
                    {money(cancelPreview.retained)}, group credit lost{" "}
                    {money(cancelPreview.creditLost)}. Net hotel refund{" "}
                    {money(cancelPreview.netRefund)}. Resulting hotel and
                    activity-coach subtotal{" "}
                    <strong>{money(cancelPreview.settlement.total)}</strong>.
                  </p>
                  <div className="group-cancel-actions">
                    <button
                      type="button"
                      className="primary"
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
                      onClick={() => setCancelPreview(null)}
                    >
                      Keep reservation
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}

          <div className="group-desk-policies">
            {market.groupCredit && (
              <details>
                <summary>Group rate terms</summary>
                <p>
                  One £300 credit applies to three or more active Northbridge
                  Royal direct Double, Twin or Family room reservations under
                  this group reference. Other rooms and booking channels are
                  excluded. The credit is calculated from the current qualifying
                  reservations and applied once to the group balance, separately
                  from individual receipts. Individual cancellation terms and
                  eligibility requirements still apply.
                </p>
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
              <summary>Quote hold &amp; booking policy</summary>
              <p>{QUOTE_HOLD_POLICY_TEXT}</p>
            </details>
          </div>
        </div>
      )}

      {error && (
        <p role="alert" className="group-desk-error">
          {error}
        </p>
      )}
    </section>
  );
}
