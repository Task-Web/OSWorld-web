import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import fixture from "../../../fixtures/group-stays.json";
import GroupStaysPage from "./page";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function createMarket(phase: "ready" | "booking" | "replanning") {
  return {
    presentation: "standard-terms",
    phase,
    serverTime: 1_700_000_000_000,
    startedAt: phase === "ready" ? null : 1_700_000_005_000,
    hold: null,
    transport: true,
    message:
      phase === "ready"
        ? "Booking session not started."
        : "Booking session open.",
    orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
    groupCredit: {
      reference: "EDINBURGH-GROUP",
    },
    settlement: {
      gross: 0,
      losses: 0,
      amendments: 0,
      qualifyingRooms: 0,
      credit: 0,
      coach: 0,
      total: 0,
    },
    cancellationOrders: [],
  };
}

describe("GroupStaysPage cross-tab ready -> active draft persistence", () => {
  it("immediately flushes a pending single-room draft when another tab starts the session and this tab regains focus", async () => {
    const baseGroup = structuredClone(fixture.data.groupBooking);
    let currentPhase: "ready" | "booking" = "ready";
    const savedDrafts: unknown[] = [];

    const fetchMock = vi.fn(async (_url: unknown, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      if (body?.action === "draft") {
        if (currentPhase === "ready") {
          return {
            ok: false,
            status: 422,
            json: async () => ({ error: "Booking has not opened yet" }),
          };
        }
        savedDrafts.push(body.selection);
        return {
          ok: true,
          json: async () => ({
            saved: true,
            group: {
              ...baseGroup,
              draft: body.selection,
              market: createMarket(currentPhase),
            },
          }),
        };
      }
      return {
        ok: true,
        json: async () => ({
          group: {
            ...baseGroup,
            market: createMarket(currentPhase),
          },
        }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupStaysPage />);
    await screen.findByText("Session ready");

    // Edit a valid single-room selection while cached phase is still "ready".
    fireEvent.click(screen.getByRole("button", { name: "Add Accessible Twin" }));
    await screen.findByText("Who is staying in each room?");
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 name"), {
      target: { value: "Guohua Lin" },
    });

    // Zero POSTs while in ready phase.
    expect(
      fetchMock.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(0);

    // Another tab starts the session; switching back triggers focus refresh.
    currentPhase = "booking";
    window.dispatchEvent(new Event("focus"));

    await screen.findByText("Booking open");
    await waitFor(() => {
      expect(savedDrafts).toHaveLength(1);
    });
    expect(savedDrafts[0]).toMatchObject({
      hotelId: "northbridge-royal",
      rooms: [
        expect.objectContaining({
          roomId: "accessible-twin",
          guests: [expect.objectContaining({ name: "Guohua Lin" })],
        }),
      ],
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("flushes a pending draft on same-tab Start booking session and skips empty-room selections", async () => {
    const baseGroup = structuredClone(fixture.data.groupBooking);
    let currentPhase: "ready" | "booking" = "ready";
    const postActions: string[] = [];

    const fetchMock = vi.fn(async (_url: unknown, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      if (body?.action) postActions.push(body.action);
      if (body?.action === "market-start") {
        currentPhase = "booking";
      }
      return {
        ok: true,
        json: async () => ({
          group: {
            ...baseGroup,
            market: createMarket(currentPhase),
          },
        }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupStaysPage />);
    await screen.findByText("Session ready");

    // Switch property (0 rooms) -> add room -> edit guest -> start session.
    fireEvent.change(screen.getByLabelText("Property"), {
      target: { value: "northbridge-gardens" },
    });
    await screen.findByRole("heading", { name: "Northbridge Gardens" });
    fireEvent.click(screen.getByRole("button", { name: "Add Accessible Twin" }));
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 name"), {
      target: { value: "Mei Lin" },
    });
    expect(postActions).toEqual([]);

    fireEvent.click(
      screen.getByRole("button", { name: "Start booking session" }),
    );
    await screen.findByText("Booking open");
    await waitFor(() => {
      expect(postActions).toEqual(["market-start", "draft"]);
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not fire a 422 draft POST when transitioning ready -> booking with zero rooms selected", async () => {
    const baseGroup = structuredClone(fixture.data.groupBooking);
    let currentPhase: "ready" | "booking" = "ready";
    const postActions: string[] = [];

    const fetchMock = vi.fn(async (_url: unknown, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      if (body?.action) postActions.push(body.action);
      return {
        ok: true,
        json: async () => ({
          group: {
            ...baseGroup,
            market: createMarket(currentPhase),
          },
        }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupStaysPage />);
    await screen.findByText("Session ready");

    // Switch property (0 rooms selected) while in ready phase.
    fireEvent.change(screen.getByLabelText("Property"), {
      target: { value: "northbridge-gardens" },
    });
    await screen.findByRole("heading", { name: "Northbridge Gardens" });

    currentPhase = "booking";
    window.dispatchEvent(new Event("focus"));
    await screen.findByText("Booking open");
    await Promise.resolve();

    expect(postActions).toEqual([]);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it.each(["booking", "replanning"] as const)(
    "preserves a newer server draft instead of overwriting it with stale ready-phase edits on ready -> %s",
    async (targetPhase) => {
      const baseGroup = structuredClone(fixture.data.groupBooking);
      let currentPhase: "ready" | "booking" | "replanning" = "ready";
      const newerServerDraft = {
        hotelId: "northbridge-gardens",
        rooms: [
          {
            roomId: "accessible-twin",
            guests: [
              {
                name: "Newer Server Guest",
                birthDate: "1988-08-08",
                arrival: "2027-05-14",
                departure: "2027-05-17",
                breakfastDates: [],
              },
            ],
            discountId: "",
            extraBed: false,
          },
        ],
        couponCode: "",
      };
      const postActions: string[] = [];

      const fetchMock = vi.fn(async (_url: unknown, init?: RequestInit) => {
        const body = init?.body ? JSON.parse(String(init.body)) : undefined;
        if (body?.action) postActions.push(body.action);
        return {
          ok: true,
          json: async () => ({
            group: {
              ...baseGroup,
              draft: currentPhase === "ready" ? undefined : newerServerDraft,
              market: createMarket(currentPhase),
            },
          }),
        };
      });
      vi.stubGlobal("fetch", fetchMock);

      render(<GroupStaysPage />);
      await screen.findByText("Session ready");

      // Stale tab edits local draft A while still in ready phase.
      fireEvent.click(screen.getByRole("button", { name: "Add Accessible Twin" }));
      await screen.findByText("Who is staying in each room?");
      fireEvent.change(screen.getByLabelText("Room 1 guest 1 name"), {
        target: { value: "Stale Local Guest" },
      });
      expect(postActions).toEqual([]);

      // Another tab of TravelHub started the session and saved newerServerDraft.
      currentPhase = targetPhase;
      window.dispatchEvent(new Event("focus"));

      await waitFor(() => {
        expect(
          (screen.getByLabelText("Room 1 guest 1 name") as HTMLInputElement).value,
        ).toBe("Newer Server Guest");
      });
      expect(postActions).toEqual([]);
      expect(screen.queryByRole("alert")).toBeNull();
    },
  );
});
