import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import MarketPanel from "./MarketPanel";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const baseMarket = {
  presentation: "standard-terms",
  phase: "ready",
  serverTime: 1_700_000_000_000,
  startedAt: null,
  hold: null,
  transport: true,
  message: "Booking session not started.",
  orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
  groupCredit: {
    version: "linked-rooms-v1",
    site: "northbridge",
    hotelId: "northbridge-royal",
    minimumRooms: 3,
    amount: 30000,
    roomIds: ["double", "twin", "family"],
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
  amendmentPolicy: {
    fee: 4000,
    description: "After initial review, confirmed single-room orders allow one guest amendment.",
  },
};

describe("MarketPanel", () => {
  it("renders a concise corporate group desk header in ready phase and transitions to booking on start", async () => {
    const onGroup = vi.fn();
    const bookingGroup = {
      market: {
        ...baseMarket,
        phase: "booking",
        startedAt: 1_700_000_005_000,
        message: "Booking session open.",
      },
    };
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ group: bookingGroup }),
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<MarketPanel initialMarket={baseMarket} onGroup={onGroup} />);

    expect(screen.getByText("Session ready")).toBeInTheDocument();
    expect(screen.getByText("Group desk · EDINBURGH-GROUP")).toBeInTheDocument();
    expect(screen.queryByText("Group itinerary · ready")).toBeNull();
    expect(screen.queryByText(/TeamChat/i)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Start booking session" }));

    await waitFor(() => {
      expect(screen.getByText("Booking open")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Submit initial itinerary for review" })).toBeInTheDocument();
    expect(screen.getByText("Qualifying rooms")).toBeInTheDocument();
    expect(screen.queryByText(/TeamChat/i)).toBeNull();
    expect(screen.queryByText(/Post your itinerary/i)).toBeNull();
    const holdDetails = screen.getByText("Quote holds & partner travel billing").closest("details");
    expect(holdDetails?.hasAttribute("open")).toBe(false);
    expect(onGroup).toHaveBeenCalledWith(bookingGroup);
  });

  it("immediately syncs market phase on window focus and visibilitychange without waiting for 5s poll", async () => {
    const onGroup = vi.fn();
    const bookingGroup = {
      market: {
        ...baseMarket,
        phase: "booking",
        startedAt: 1_700_000_005_000,
        message: "Booking session open.",
      },
    };
    const replanningGroup = {
      market: {
        ...bookingGroup.market,
        phase: "replanning",
        message: "Initial review complete.",
      },
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ group: bookingGroup }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ group: replanningGroup }),
      });
    vi.stubGlobal("fetch", fetchMock);

    render(<MarketPanel initialMarket={baseMarket} onGroup={onGroup} />);
    expect(screen.getByText("Session ready")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(0);

    window.dispatchEvent(new Event("focus"));
    await waitFor(() => {
      expect(screen.getByText("Booking open")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(onGroup).toHaveBeenCalledWith(bookingGroup);

    Object.defineProperty(document, "visibilityState", {
      value: "hidden",
      configurable: true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
    expect(fetchMock).toHaveBeenCalledTimes(1);

    Object.defineProperty(document, "visibilityState", {
      value: "visible",
      configurable: true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
    await waitFor(() => {
      expect(screen.getByText("Revision open")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(onGroup).toHaveBeenLastCalledWith(replanningGroup);
  });
});
