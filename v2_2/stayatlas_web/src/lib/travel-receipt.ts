import type { Catalog, Order } from "./transport";

const formatGbp = (pence: number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(
    pence / 100,
  );

const titleCase = (value: string) =>
  value
    .split(/[-_\s]+/)
    .filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(" ");

const formatClock = (iso: string) => `${iso.slice(0, 10)} ${iso.slice(11, 16)}`;

const formatBags = (cabin: number, checked: number) =>
  `${cabin} cabin bag${cabin === 1 ? "" : "s"}, ${checked} checked bag${checked === 1 ? "" : "s"}`;

/** Render a human-readable confirmation receipt without exposing raw JSON or birth dates. */
export function formatTravelReceipt(order: Order, catalog: Catalog): string {
  const lines: string[] = [
    "StayAtlas — Booking Confirmation",
    "================================",
    `Reference: ${order.id}`,
    `Status: ${titleCase(order.status)}`,
    `Service: ${order.selection.kind === "flight" ? "Flight" : "Airport transfer"}`,
    "",
  ];

  if (order.selection.kind === "flight") {
    const sel = order.selection;
    const flight = catalog.flights.find((f) => f.id === sel.flight);
    const legs = flight
      ? flight.legs
          .map((lid) => catalog.legs.find((l) => l.id === lid))
          .filter((l): l is NonNullable<typeof l> => Boolean(l))
      : [];
    const fare = catalog.fares.find((f) => f.id === sel.fare);

    lines.push("Itinerary", "---------");
    lines.push(
      flight
        ? `Airline: ${flight.airline} (${flight.id})`
        : `Flight: ${sel.flight}`,
    );
    lines.push(`Fare: ${titleCase(sel.fare)}`);
    if (legs.length) {
      const first = legs[0];
      const last = legs[legs.length - 1];
      const originName = catalog.airports[first.origin] || first.origin;
      const destName = catalog.airports[last.destination] || last.destination;
      lines.push(
        `Route: ${originName} (${first.origin}) -> ${destName} (${last.destination})`,
      );
      legs.forEach((leg, idx) => {
        const from = catalog.airports[leg.origin] || leg.origin;
        const to = catalog.airports[leg.destination] || leg.destination;
        lines.push(
          `  Leg ${idx + 1}: ${leg.id} · ${from} (${leg.origin}) ${formatClock(leg.departure)} -> ${to} (${leg.destination}) ${formatClock(leg.arrival)} (local times)`,
        );
      });
    }
    if (flight) {
      lines.push(
        `Baggage transfer: ${
          flight.throughBaggage
            ? "Checked bags transferred through"
            : "Collect and recheck bags between flights"
        }`,
      );
    }
    if (fare) {
      lines.push(
        `Fare rules: ${
          fare.cancelFee === null
            ? "Non-refundable"
            : `Cancellation fee ${formatGbp(fare.cancelFee)} per passenger`
        }; changes ${formatGbp(fare.changeFee)} per passenger + positive fare difference`,
      );
    }
  } else {
    const sel = order.selection;
    const transfer = catalog.transfers.find((t) => t.id === sel.service);
    const airportName = transfer
      ? `${catalog.airports[transfer.airport] || transfer.airport} (${transfer.airport})`
      : "Airport";

    lines.push("Transfer Details", "----------------");
    lines.push(
      transfer
        ? `Vehicle: ${titleCase(transfer.kind)} (${transfer.id})`
        : `Service: ${sel.service}`,
    );
    lines.push(
      `Direction: ${sel.direction === "arrival" ? "Airport to hotel" : "Hotel to airport"}`,
    );
    lines.push(`Airport: ${airportName}`);
    lines.push(`Pickup: ${formatClock(sel.pickup)} UK time`);
    lines.push(`Hotel stops: ${sel.hotels.map(titleCase).join(" & ")}`);
    if (transfer) {
      const journeyMinutes =
        transfer.minutes + Math.max(0, sel.hotels.length - 1) * 15;
      lines.push(`Estimated journey: ${journeyMinutes} min`);
      lines.push(
        `Policy: Cancellation ${formatGbp(transfer.cancelFee)}; changes ${formatGbp(transfer.changeFee)} + positive price difference`,
      );
    }
  }

  lines.push("", "Passengers", "----------");
  if (order.selection.passengers.length) {
    for (const p of order.selection.passengers) {
      const assistance = p.assistance ? " · Mobility assistance requested" : "";
      lines.push(
        `- ${p.name} · ${formatBags(p.cabin, p.bags)}${assistance}`,
      );
    }
  } else {
    lines.push("- None active (booking cancelled)");
  }

  lines.push("", "Charges (GBP)", "-------------");
  if (order.lines.length) {
    for (const line of order.lines) {
      lines.push(`- ${line.name}: ${formatGbp(line.amount)}`);
    }
  } else {
    lines.push("- No active charges");
  }

  const net = order.paid - order.refunded;
  lines.push(
    "",
    "Payment Summary",
    "---------------",
    `Paid: ${formatGbp(order.paid)}`,
    `Refunded: ${formatGbp(order.refunded)}`,
    `Net total: ${formatGbp(net)}`,
    "",
  );

  return lines.join("\n");
}
