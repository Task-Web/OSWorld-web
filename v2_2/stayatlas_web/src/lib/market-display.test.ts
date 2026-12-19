import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";
import { GET as getTransport } from "../app/api/transport/route";
import {
  buildStayCalendar,
  classifyTransportResponse,
  deskCancelPreviewKey,
  deskHoldKey,
  filterPropertyAmenities,
  formatBedLabel,
  formatDisplayDate,
  formatFlightOptionCount,
  formatPropertyCount,
  formatRoomAvailability,
  formatTransferTitle,
  phaseLabel,
  propertyGalleryFor,
  QUOTE_HOLD_POLICY_TEXT,
  sanitizeMarketMessage,
  shouldAutoOpenDesk,
} from "./market-display";

describe("StayAtlas display formatting and realism hygiene", () => {
  it("maps market phases to natural labels and sanitizes legacy leak messages", () => {
    expect(phaseLabel("ready")).toBe("Ready to book");
    expect(phaseLabel("booking")).toBe("Booking open");
    expect(phaseLabel("replanning")).toBe("Revision open");
    expect(phaseLabel("submitted")).toBe("Itinerary submitted");

    expect(sanitizeMarketMessage("ready", "Booking session not started.")).toBe(
      "Booking session not started.",
    );
    expect(
      sanitizeMarketMessage(
        "replanning",
        "A new private requirement is waiting in TeamChat. External inventory is now frozen.",
      ),
    ).toBe("Initial review complete.");
    expect(sanitizeMarketMessage("replanning", "")).toBe(
      "Initial review complete.",
    );
  });

  it("keeps quote hold policy informative without benchmark or cross-tool leaks", () => {
    expect(QUOTE_HOLD_POLICY_TEXT).toContain("3 minutes");
    expect(QUOTE_HOLD_POLICY_TEXT).toContain("5 rooms");
    expect(QUOTE_HOLD_POLICY_TEXT).not.toMatch(
      /teamchat|across all channels|mock|simulated|fictional|synthetic/i,
    );
  });

  it("formats room beds, availability, amenities, and transfer titles naturally", () => {
    expect(formatBedLabel("single", 1)).toBe("1 single bed");
    expect(formatBedLabel("single", 2)).toBe("2 single beds");
    expect(formatBedLabel("double", 1)).toBe("1 double bed");

    expect(formatRoomAvailability(0)).toBe("Sold out");
    expect(formatRoomAvailability(1)).toBe("Only 1 room left");
    expect(formatRoomAvailability(3)).toBe("3 rooms left");
    expect(formatRoomAvailability(1)).not.toMatch(/channel/i);

    expect(
      filterPropertyAmenities([
        "Guaranteed walk-in shower",
        "En-suite bathroom",
        "Private en-suite bathroom",
        "En-suite bathroom",
        "GBP 25 booking fee is non-refundable",
        "GBP 100 booking fee is non-refundable; charged once per booking.",
      ]),
    ).toEqual(["Guaranteed walk-in shower", "En-suite bathroom"]);

    expect(filterPropertyAmenities(["Private en-suite bathroom"])).toEqual(["Private en-suite bathroom"]);

    expect(formatTransferTitle("shuttle")).toBe("Shuttle");
    expect(formatTransferTitle("accessible-van")).toBe("Accessible Van");
  });

  it("formats stay dates and builds an accurate May 2027 calendar range", () => {
    expect(formatDisplayDate("2027-05-14")).toBe("Fri, 14 May 2027");
    const cal = buildStayCalendar("2027-05-14", "2027-05-17");
    expect(cal?.monthLabel).toBe("May 2027");
    const rangeDays = cal?.days
      .filter((d): d is NonNullable<typeof d> => Boolean(d && d.inRange))
      .map((d) => d.day);
    expect(rangeDays).toEqual([14, 15, 16, 17]);
    const edgeDays = cal?.days
      .filter((d): d is NonNullable<typeof d> => Boolean(d && d.isEdge))
      .map((d) => d.day);
    expect(edgeDays).toEqual([14, 17]);
  });

  it("formats singular and plural property and flight option counts", () => {
    expect(formatPropertyCount(0)).toBe("0 properties found");
    expect(formatPropertyCount(1)).toBe("1 property found");
    expect(formatPropertyCount(2)).toBe("2 properties found");
    expect(formatFlightOptionCount(1)).toBe("1 flight option");
    expect(formatFlightOptionCount(3)).toBe("3 flight options");
  });

  it("provides distinct local photo mosaics per property and a local favicon", () => {
    const royal = propertyGalleryFor("northbridge-royal");
    const gardens = propertyGalleryFor("northbridge-gardens");
    expect(royal).toHaveLength(6);
    expect(gardens).toHaveLength(6);
    expect(royal[0].id).not.toBe(gardens[0].id);
    expect(royal.slice(0, 5).map((p) => p.id)).not.toEqual(
      gardens.slice(0, 5).map((p) => p.id),
    );
    for (const item of royal) {
      expect(
        fs.existsSync(
          path.resolve(process.cwd(), "public/photos", `${item.id}.jpg`),
        ),
      ).toBe(true);
    }
    expect(
      fs.existsSync(path.resolve(process.cwd(), "public/favicon.ico")),
    ).toBe(true);
  });

  it("auto-opens the group desk once for a new hold or cancel preview without locking Hide details", () => {
    const empty = { holdKey: "", cancelPreviewKey: "" };
    const firstHold = {
      holdKey: deskHoldKey({ expiresAt: 1_700_000_180_000, fingerprint: "fp-1" }),
      cancelPreviewKey: "",
    };
    expect(shouldAutoOpenDesk(empty, firstHold)).toBe(true);
    // Subsequent 5s polls with the same hold must not force the desk back open after Hide details.
    expect(shouldAutoOpenDesk(firstHold, firstHold)).toBe(false);

    // A new hold or a new cancel preview opens the desk once.
    const nextHold = {
      holdKey: deskHoldKey({ expiresAt: 1_700_000_360_000, fingerprint: "fp-2" }),
      cancelPreviewKey: "",
    };
    expect(shouldAutoOpenDesk(firstHold, nextHold)).toBe(true);
    expect(shouldAutoOpenDesk(nextHold, nextHold)).toBe(false);

    const preview = {
      holdKey: nextHold.holdKey,
      cancelPreviewKey: deskCancelPreviewKey({ id: "SA-1", token: "tok-1" }),
    };
    expect(shouldAutoOpenDesk(nextHold, preview)).toBe(true);
    expect(shouldAutoOpenDesk(preview, preview)).toBe(false);

    // Clearing hold/preview does not re-open the desk.
    expect(shouldAutoOpenDesk(preview, empty)).toBe(false);
  });

  it("only shows schedules-unavailable on explicit { available: false } and surfaces HTTP errors", async () => {
    expect(
      classifyTransportResponse(true, true, { available: false }),
    ).toEqual({ kind: "unavailable" });
    expect(
      classifyTransportResponse(true, true, { available: true }),
    ).toEqual({ kind: "ok" });
    expect(
      classifyTransportResponse(false, true, {
        error: "No travel catalogue is available for this session yet.",
      }),
    ).toEqual({
      kind: "error",
      message: "No travel catalogue is available for this session yet.",
    });
    expect(
      classifyTransportResponse(false, true, {
        error: "Transport store is not configured",
      }),
    ).toEqual({
      kind: "error",
      message: "Transport store is not configured",
    });
    expect(
      classifyTransportResponse(false, false, { error: "Missing passenger name" }),
    ).toEqual({
      kind: "error",
      message: "Missing passenger name",
    });

    const previousDb = process.env.OSWORLD_MARKET_DB;
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "stayatlas-transport-"));
    try {
      delete process.env.OSWORLD_MARKET_DB;
      const unseededRes = await getTransport(
        new NextRequest("http://127.0.0.1:3103/api/transport?cookie=unseeded-user"),
      );
      expect(unseededRes.status).toBe(200);
      expect(await unseededRes.json()).toMatchObject({ available: false });

      process.env.OSWORLD_MARKET_DB = path.join(tempDir, "market.sqlite");
      const misconfiguredRes = await getTransport(
        new NextRequest("http://127.0.0.1:3103/api/transport?cookie=missing-catalog"),
      );
      expect(misconfiguredRes.status).toBeGreaterThanOrEqual(400);
      const misconfiguredBody = await misconfiguredRes.json();
      expect(misconfiguredBody.error).toMatch(/no travel catalogue/i);
      expect(
        classifyTransportResponse(
          misconfiguredRes.ok,
          true,
          misconfiguredBody,
        ),
      ).toEqual({
        kind: "error",
        message: misconfiguredBody.error,
      });
    } finally {
      if (previousDb === undefined) {
        delete process.env.OSWORLD_MARKET_DB;
      } else {
        process.env.OSWORLD_MARKET_DB = previousDb;
      }
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });
});
