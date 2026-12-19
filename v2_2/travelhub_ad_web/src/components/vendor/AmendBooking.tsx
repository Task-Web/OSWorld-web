"use client";
import React, { useState } from "react";
import type { GroupOrder } from "@/lib/group-stays";
import type { MarketSettlement, MarketState } from "./MarketPanel";

interface AmendCredential {
  type: string;
  reference: string;
  validUntil: string;
}

interface AmendGuest {
  name: string;
  birthDate: string;
  arrival: string;
  departure: string;
  breakfastDates: string[];
  credential?: AmendCredential;
}

interface AmendRoom {
  roomId: string;
  guests: AmendGuest[];
  discountId?: string;
  extraBed?: boolean;
}

interface AmendSelection {
  hotelId: string;
  couponCode?: string;
  rooms: AmendRoom[];
}

interface AmendPreview {
  quote: { total: number };
  fee: number;
  retainedReduction: number;
  due: number;
  token: string;
  settlement?: MarketSettlement;
}

type AmendableOrder = GroupOrder & {
  amendment?: {
    due: number;
    fee: number;
    retainedReduction: number;
  };
};

// A shared ordinary form, not a task-specific action or hidden solution button.
export default function AmendBooking({
  order,
  market,
}: {
  order: AmendableOrder;
  market?: MarketState;
}) {
  const [open, setOpen] = useState(false);
  const [selection, setSelection] = useState<AmendSelection | null>(null);
  const [preview, setPreview] = useState<AmendPreview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [requestId, setRequestId] = useState("");
  const money = (n: number) => `£${(n / 100).toFixed(2)}`;
  if (!market?.amendmentPolicy) return null;
  function edit(next: AmendSelection) {
    setSelection(next);
    setPreview(null);
    setError("");
  }
  function guestField<K extends keyof AmendGuest>(
    index: number,
    key: K,
    value: AmendGuest[K],
  ) {
    if (!selection) return;
    const next = structuredClone(selection);
    next.rooms[0].guests[index][key] = value;
    edit(next);
  }
  async function act(confirm = false) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const cookie = new URLSearchParams(location.search).get("cookie");
      const response = await fetch(
        "/api/group-stays" +
          (cookie ? "?cookie=" + encodeURIComponent(cookie) : ""),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: confirm ? "amend" : "amend-quote",
            id: order.id,
            selection,
            requestId,
            token: preview?.token,
          }),
        },
      );
      const data = await response.json();
      if (!response.ok || data.error)
        throw Error(data.error || data.detail || "Amendment failed");
      if (confirm) window.location.reload();
      else {
        setPreview(data.amendment);
        setRequestId(crypto.randomUUID());
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section style={{ border: "1px solid #ccc", padding: 12, marginTop: 12 }}>
      <details>
        <summary>
          Guest amendment policy · {money(market.amendmentPolicy.fee)}
        </summary>
        <p>{market.amendmentPolicy.description}</p>
      </details>
      {order.amendment && (
        <p>
          Guests amended. Additional payment {money(order.amendment.due)}.
          Non-refundable amendment charges / retained reduction:{" "}
          {money(order.amendment.fee + order.amendment.retainedReduction)}.
          These remain payable even if this order is cancelled.
        </p>
      )}
      {market.phase === "replanning" &&
        order.status === "confirmed" &&
        !order.amendment &&
        order.quote.lines.length === 1 && (
          <button
            disabled={busy}
            onClick={() => {
              const l = order.quote.lines[0] as GroupOrder["quote"]["lines"][number] & {
                discountId?: string;
                extraBed?: boolean;
              };
              const rich = Object.hasOwn(l, "discountId");
              setSelection({
                hotelId: order.quote.hotelId,
                ...(Object.hasOwn(order.quote, "couponCode")
                  ? { couponCode: order.quote.couponCode }
                  : {}),
                rooms: [
                  {
                    roomId: l.roomId,
                    guests: structuredClone(l.guests) as AmendGuest[],
                    ...(rich
                      ? {
                          discountId: l.discountId || "",
                          extraBed: l.extraBed || false,
                        }
                      : {}),
                  },
                ],
              });
              setOpen(true);
              setPreview(null);
            }}
          >
            Change guests on {order.id}
          </button>
        )}
      {open && selection && (
        <div>
          <h4>Change guests — {order.quote.lines[0].name}</h4>
          <p>
            The room remains reserved. Editing this form does not cancel your
            booking.
          </p>
          {selection.rooms[0].guests.map((g, i) => (
            <fieldset key={i} disabled={busy}>
              <legend>Guest {i + 1}</legend>
              {(["name", "birthDate", "arrival", "departure"] as const).map(
                (key) => (
                  <label key={key} style={{ display: "block" }}>
                    {key}{" "}
                    <input
                      value={g[key]}
                      type={key === "name" ? "text" : "date"}
                      onChange={(e) => guestField(i, key, e.target.value)}
                    />
                  </label>
                ),
              )}
              <label style={{ display: "block" }}>
                Breakfast dates (comma separated)
                <input
                  value={g.breakfastDates.join(",")}
                  onChange={(e) =>
                    guestField(
                      i,
                      "breakfastDates",
                      e.target.value
                        .split(",")
                        .map((v) => v.trim())
                        .filter(Boolean),
                    )
                  }
                />
              </label>
              <label style={{ display: "block" }}>
                Veteran document reference (leave blank if not applicable)
                <input
                  value={g.credential?.reference || ""}
                  onChange={(e) =>
                    guestField(
                      i,
                      "credential",
                      e.target.value
                        ? {
                            ...g.credential,
                            type: "veteran",
                            reference: e.target.value,
                            validUntil: g.credential?.validUntil || "",
                          }
                        : undefined,
                    )
                  }
                />
              </label>
              {g.credential && (
                <label>
                  Credential valid until{" "}
                  <input
                    type="date"
                    value={g.credential.validUntil}
                    onChange={(e) =>
                      guestField(i, "credential", {
                        type: g.credential?.type || "veteran",
                        reference: g.credential?.reference || "",
                        validUntil: e.target.value,
                      })
                    }
                  />
                </label>
              )}
              <button
                disabled={selection.rooms[0].guests.length <= 1}
                onClick={() => {
                  const next = structuredClone(selection);
                  next.rooms[0].guests.splice(i, 1);
                  edit(next);
                }}
              >
                Remove guest {i + 1}
              </button>
            </fieldset>
          ))}
          <button
            disabled={busy || selection.rooms[0].guests.length >= 10}
            onClick={() => {
              const next = structuredClone(selection);
              next.rooms[0].guests.push({
                name: "",
                birthDate: "",
                arrival: order.quote.checkIn,
                departure: order.quote.checkOut,
                breakfastDates: [],
              });
              edit(next);
            }}
          >
            Add guest
          </button>
          {Object.hasOwn(selection.rooms[0], "discountId") && (
            <label>
              Eligibility discount code (blank for none)
              <input
                disabled={busy}
                value={selection.rooms[0].discountId || ""}
                onChange={(e) => {
                  const next = structuredClone(selection);
                  next.rooms[0].discountId = e.target.value;
                  edit(next);
                }}
              />
            </label>
          )}
          <button disabled={busy} onClick={() => void act()}>
            Review guest amendment
          </button>
          <button disabled={busy} onClick={() => setOpen(false)}>
            Keep current guests
          </button>
          {preview && (
            <div role="status">
              <p>
                Updated reservation value {money(preview.quote.total)}.
                Amendment fee {money(preview.fee)}. Non-refunded reduction{" "}
                {money(preview.retainedReduction)}. Additional payment{" "}
                {money(preview.due)}.
              </p>
              {preview.settlement && (
                <p>
                  After this amendment: group credit{" "}
                  {money(preview.settlement.credit)}, running trip total{" "}
                  {money(preview.settlement.total)}. Other pending room changes
                  are not included.
                </p>
              )}
              <button disabled={busy} onClick={() => void act(true)}>
                Confirm guest amendment
              </button>
            </div>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
      )}
    </section>
  );
}
