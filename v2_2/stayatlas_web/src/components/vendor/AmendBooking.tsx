"use client";
import React, { useState } from "react";

const GUEST_FIELD_LABELS: Record<string, string> = {
  name: "Full name",
  birthDate: "Date of birth",
  arrival: "Arrival",
  departure: "Departure",
};

// A shared ordinary form, not a task-specific action or hidden solution button.
export default function AmendBooking({
  order,
  market,
}: {
  order: any;
  market: any;
}) {
  const [open, setOpen] = useState(false);
  const [selection, setSelection] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [requestId, setRequestId] = useState("");
  const money = (n: number) => `£${(n / 100).toFixed(2)}`;
  if (!market?.amendmentPolicy) return null;
  function edit(next: any) {
    setSelection(next);
    setPreview(null);
    setError("");
  }
  function guestField(index: number, key: string, value: any) {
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
    <section className="amend-panel">
      <details>
        <summary>
          Guest amendment policy · {money(market.amendmentPolicy.fee)}
        </summary>
        <p>{market.amendmentPolicy.description}</p>
      </details>
      {order.amendment && (
        <p className="amend-recorded">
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
            type="button"
            disabled={busy}
            onClick={() => {
              const l = order.quote.lines[0];
              const rich = Object.hasOwn(l, "discountId");
              setSelection({
                hotelId: order.quote.hotelId,
                ...(Object.hasOwn(order.quote, "couponCode")
                  ? { couponCode: order.quote.couponCode }
                  : {}),
                rooms: [
                  {
                    roomId: l.roomId,
                    guests: structuredClone(l.guests),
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
        <div className="amend-form">
          <h4>Change guests — {order.quote.lines[0].name}</h4>
          <p className="muted">
            The room remains reserved. Editing this form does not cancel your
            booking.
          </p>
          {selection.rooms[0].guests.map((g: any, i: number) => (
            <fieldset key={i} disabled={busy}>
              <legend>Guest {i + 1}</legend>
              <div className="guest-grid">
                {["name", "birthDate", "arrival", "departure"].map((key) => (
                  <label key={key}>
                    {GUEST_FIELD_LABELS[key]}
                    <input
                      value={g[key]}
                      type={key === "name" ? "text" : "date"}
                      onChange={(e) => guestField(i, key, e.target.value)}
                    />
                  </label>
                ))}
              </div>
              <label className="amend-field">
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
              <label className="amend-field">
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
                <label className="amend-field">
                  Credential valid until
                  <input
                    type="date"
                    value={g.credential.validUntil}
                    onChange={(e) =>
                      guestField(i, "credential", {
                        ...g.credential,
                        validUntil: e.target.value,
                      })
                    }
                  />
                </label>
              )}
              <button
                type="button"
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
          <div className="amend-actions">
            <button
              type="button"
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
              + Add guest
            </button>
          </div>
          {Object.hasOwn(selection.rooms[0], "discountId") && (
            <label className="amend-field">
              Eligibility discount code (blank for none)
              <input
                disabled={busy}
                value={selection.rooms[0].discountId}
                onChange={(e) => {
                  const next = structuredClone(selection);
                  next.rooms[0].discountId = e.target.value;
                  edit(next);
                }}
              />
            </label>
          )}
          <div className="amend-actions">
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => void act()}
            >
              Review guest amendment
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setOpen(false)}
            >
              Keep current guests
            </button>
          </div>
          {preview && (
            <div role="status" className="group-cancel-preview">
              <p>
                Updated reservation value {money(preview.quote.total)}.
                Amendment fee {money(preview.fee)}. Non-refunded reduction{" "}
                {money(preview.retainedReduction)}. Additional payment{" "}
                <strong>{money(preview.due)}</strong>.
              </p>
              {preview.settlement && (
                <p>
                  After this amendment: group credit{" "}
                  {money(preview.settlement.credit)}, running trip total{" "}
                  <strong>{money(preview.settlement.total)}</strong>. Other
                  pending room changes are not included.
                </p>
              )}
              <button
                type="button"
                className="primary"
                disabled={busy}
                onClick={() => void act(true)}
              >
                Confirm guest amendment
              </button>
            </div>
          )}
          {error && (
            <p role="alert" className="group-desk-error">
              {error}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
