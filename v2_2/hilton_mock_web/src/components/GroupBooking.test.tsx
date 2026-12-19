import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeEach, describe, it, expect, vi } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup,
} from "@testing-library/react";
import GroupBooking from "./GroupBooking";
import { canPersistDraft } from "./group-draft-policy";
import fixture from "../../fixtures/group-stays.json";
import {
  readGroupState,
  quoteGroup,
  confirmGroup,
  cancelGroup,
  selectionSchema,
} from "@/lib/group-booking";
vi.mock("@/hooks/use-cookie-override", () => ({
  useCookieOverride: () => ({ ready: true }),
}));
beforeEach(() => {
  const group = readGroupState(fixture.data.groupBooking);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url, options) => {
      try {
        const a = options?.body ? JSON.parse(options.body) : undefined;
        if (a?.action === "draft")
          group.draft = selectionSchema.parse(a.selection);
        if (a?.action === "quote")
          return {
            ok: true,
            json: async () => ({ quote: quoteGroup(group, a.selection) }),
          };
        const order =
          a?.action === "confirm"
            ? confirmGroup(group, a.selection, a.requestId, a.expectedTotal)
            : a?.action === "cancel"
              ? cancelGroup(group, a.id)
              : undefined;
        return {
          ok: true,
          json: async () => structuredClone({ group, order }),
        };
      } catch (e) {
        return {
          ok: false,
          json: async () => ({ error: (e as Error).message }),
        };
      }
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
describe("group booking UI", () => {
  it("selects a room, validates travellers, reviews and confirms once", async () => {
    render(<GroupBooking />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Add Single Room" }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Review total & cancellation terms" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter every guest",
    );
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 full name"), {
      target: { value: "Test Traveller" },
    });
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 date of birth"), {
      target: { value: "1990-01-01" },
    });
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 arrival"), {
      target: { value: "2027-05-15" },
    });
    expect(
      screen.queryByLabelText("Room 1 guest 1 breakfast 2027-05-15"),
    ).not.toBeInTheDocument();
    fireEvent.click(
      screen.getByLabelText("Room 1 guest 1 breakfast 2027-05-16"),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Review total & cancellation terms" }),
    );
    const confirm = await screen.findByRole("button", {
      name: "Confirm reservation",
    });
    expect(
      screen.getByRole("heading", { name: "Total £528.00" }),
    ).toBeInTheDocument();
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Reservation confirmed",
    );
    const calls = vi
      .mocked(fetch)
      .mock.calls.filter(
        ([, options]) =>
          options?.body &&
          JSON.parse(String(options.body)).action === "confirm",
      );
    expect(calls).toHaveLength(1);
    expect(
      screen.getByRole("heading", { name: "Northbridge Royal · confirmed" }),
    ).toBeInTheDocument();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    fireEvent.click(screen.getByRole("button", { name: /^Cancel NB-/ }));
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(
        "Reservation cancelled",
      ),
    );
  });
  it("clears selections when switching property and exposes exact policies", async () => {
    render(<GroupBooking />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Add Accessible Twin" }),
    );
    expect(screen.getAllByText(/11 May 2027, 18:00/).length).toBeGreaterThan(0);
    fireEvent.click(
      screen.getByRole("button", { name: /^Northbridge Gardens / }),
    );
    expect(
      screen.queryByLabelText("Room 1 guest 1 full name"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Add Garden Double" }),
    ).toBeInTheDocument();
  });
  it("loads no external URLs or missing git-ignored font assets in globals.css", () => {
    const globalsCss = fs.readFileSync(
      path.resolve(process.cwd(), "src/app/globals.css"),
      "utf8",
    );
    expect(globalsCss).not.toMatch(/https?:\/\//i);
    expect(globalsCss).not.toContain("/reference-assets/");
  });

  it("allows pre-session preview selections without firing 422 draft POSTs or error banners", async () => {
    const readyGroup = {
      ...readGroupState(fixture.data.groupBooking),
      market: {
        phase: "ready",
        message: "Booking session not started.",
        presentation: "standard-terms",
        orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
        serverTime: 1_700_000_000_000,
        hold: null,
        groupCredit: { reference: "EDINBURGH-GROUP" },
        settlement: {
          gross: 0,
          losses: 0,
          amendments: 0,
          qualifyingRooms: 0,
          credit: 0,
          coach: 0,
          total: 0,
        },
      },
    };
    const fetchMock = vi.fn<
      (
        url?: unknown,
        opts?: RequestInit,
      ) => Promise<{ ok: boolean; json: () => Promise<unknown> }>
    >(async () => ({
      ok: true,
      json: async () => structuredClone({ group: readyGroup }),
    }));
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupBooking />);
    await screen.findByText("Group Booking Desk");

    fireEvent.click(
      screen.getByRole("button", { name: /^Northbridge Gardens / }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Add Accessible Twin" }),
    );

    expect(
      screen.getByText(
        "Start your booking session above when you are ready to request a live quote.",
      ),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Review total & cancellation terms" }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      /Start your booking session above/i,
    );

    const postCalls = fetchMock.mock.calls.filter(
      ([, opts]) => opts?.method === "POST",
    );
    expect(postCalls).toHaveLength(0);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("immediately displays the 180s quote hold and release button upon quote success without waiting for 5s poll", async () => {
    const base = readGroupState(fixture.data.groupBooking);
    const serverTime = 1_700_000_000_000;
    const activeMarket = {
      phase: "booking",
      message: "Booking session open.",
      presentation: "standard-terms",
      orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
      serverTime,
      hold: null as { expiresAt: number } | null,
      groupCredit: { reference: "EDINBURGH-GROUP" },
      settlement: {
        gross: 0,
        losses: 0,
        amendments: 0,
        qualifyingRooms: 0,
        credit: 0,
        coach: 0,
        total: 0,
      },
    };
    const fetchMock = vi.fn(async (_url, options) => {
      const a = options?.body ? JSON.parse(String(options.body)) : undefined;
      if (a?.action === "draft") {
        base.draft = selectionSchema.parse(a.selection);
      }
      if (a?.action === "quote") {
        const quoted = quoteGroup(base, a.selection);
        activeMarket.hold = { expiresAt: serverTime + 180_000 };
        return {
          ok: true,
          json: async () =>
            structuredClone({
              quote: quoted,
              group: { ...base, market: activeMarket },
            }),
        };
      }
      return {
        ok: true,
        json: async () =>
          structuredClone({ group: { ...base, market: activeMarket } }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupBooking />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Add Single Room" }),
    );
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 full name"), {
      target: { value: "Claire Henderson" },
    });
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 date of birth"), {
      target: { value: "1986-04-12" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Review total & cancellation terms" }),
    );

    expect(
      await screen.findByText(/Quote reserved for 180 seconds/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Release this quote hold" }),
    ).toBeInTheDocument();
  });

  it("enforces single-room draft persistence rules only during active sessions", () => {
    const sample = {
      hotelId: "northbridge-royal",
      rooms: [
        {
          roomId: "single",
          guests: [
            {
              name: "Claire",
              birthDate: "1986-04-12",
              arrival: "2027-05-14",
              departure: "2027-05-17",
              breakfastDates: [],
            },
          ],
          discountId: "",
          extraBed: false,
        },
      ],
    };
    expect(canPersistDraft(undefined, { hotelId: "northbridge-royal", rooms: [] })).toBe(true);
    expect(canPersistDraft({ market: { phase: "ready", groupCredit: { reference: "EDINBURGH-GROUP" } } }, sample)).toBe(false);
    expect(canPersistDraft({ market: { phase: "booking", groupCredit: { reference: "EDINBURGH-GROUP" } } }, { hotelId: "northbridge-gardens", rooms: [] })).toBe(false);
    expect(canPersistDraft({ market: { phase: "booking", groupCredit: { reference: "EDINBURGH-GROUP" } } }, sample)).toBe(true);
    expect(canPersistDraft({ market: { phase: "submitted", groupCredit: { reference: "EDINBURGH-GROUP" } } }, sample)).toBe(false);
  });

  it("flushes a pending ready-phase single-room draft immediately when another tab activates the session", async () => {
    const base = readGroupState(fixture.data.groupBooking);
    let currentPhase: "ready" | "booking" = "ready";
    const makeMarket = () => ({
      phase: currentPhase,
      message:
        currentPhase === "ready"
          ? "Booking session not started."
          : "Booking session open.",
      presentation: "standard-terms",
      orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
      serverTime: 1_700_000_000_000,
      hold: null,
      groupCredit: { reference: "EDINBURGH-GROUP" },
      settlement: {
        gross: 0,
        losses: 0,
        amendments: 0,
        qualifyingRooms: 0,
        credit: 0,
        coach: 0,
        total: 0,
      },
    });
    const savedDrafts: unknown[] = [];
    const fetchMock = vi.fn(async (_url, options) => {
      const a = options?.body ? JSON.parse(String(options.body)) : undefined;
      if (a?.action === "draft") {
        if (currentPhase === "ready") {
          return {
            ok: false,
            status: 422,
            json: async () => ({ error: "Booking has not opened yet" }),
          };
        }
        base.draft = selectionSchema.parse(a.selection);
        savedDrafts.push(base.draft);
      }
      return {
        ok: true,
        json: async () =>
          structuredClone({ group: { ...base, market: makeMarket() } }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupBooking />);
    await screen.findByText("Ready to book");

    // Edit a valid single-room draft while this tab still sees phase === "ready".
    fireEvent.click(screen.getByRole("button", { name: "Add Single Room" }));
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 full name"), {
      target: { value: "Claire Henderson" },
    });

    // Zero POSTs while in ready phase.
    expect(
      fetchMock.mock.calls.filter(([, opts]) => opts?.method === "POST"),
    ).toHaveLength(0);

    // Another tab (e.g. StayAtlas) starts the session; user switches back to Northbridge.
    currentPhase = "booking";
    window.dispatchEvent(new Event("focus"));

    await screen.findByText("Booking open");
    await waitFor(() => {
      expect(savedDrafts).toHaveLength(1);
    });
    expect(base.draft?.rooms).toHaveLength(1);
    expect(base.draft?.rooms[0].guests[0].name).toBe("Claire Henderson");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("flushes a pending draft on same-tab Start booking session and skips empty selections", async () => {
    const base = readGroupState(fixture.data.groupBooking);
    let currentPhase: "ready" | "booking" = "ready";
    const makeMarket = () => ({
      phase: currentPhase,
      message:
        currentPhase === "ready"
          ? "Booking session not started."
          : "Booking session open.",
      presentation: "standard-terms",
      orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
      serverTime: 1_700_000_000_000,
      hold: null,
      groupCredit: { reference: "EDINBURGH-GROUP" },
      settlement: {
        gross: 0,
        losses: 0,
        amendments: 0,
        qualifyingRooms: 0,
        credit: 0,
        coach: 0,
        total: 0,
      },
    });
    const postActions: string[] = [];
    const fetchMock = vi.fn(async (_url, options) => {
      const a = options?.body ? JSON.parse(String(options.body)) : undefined;
      if (a?.action) postActions.push(a.action);
      if (a?.action === "market-start") {
        currentPhase = "booking";
      }
      if (a?.action === "draft") {
        base.draft = selectionSchema.parse(a.selection);
      }
      return {
        ok: true,
        json: async () =>
          structuredClone({ group: { ...base, market: makeMarket() } }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupBooking />);
    await screen.findByText("Ready to book");

    fireEvent.click(screen.getByRole("button", { name: "Add Single Room" }));
    fireEvent.change(screen.getByLabelText("Room 1 guest 1 full name"), {
      target: { value: "David Reid" },
    });
    expect(postActions).toEqual([]);

    fireEvent.click(
      screen.getByRole("button", { name: "Start booking session" }),
    );
    await screen.findByText("Booking open");
    await waitFor(() => {
      expect(postActions).toEqual(["market-start", "draft"]);
    });
    expect(base.draft?.rooms[0].guests[0].name).toBe("David Reid");
  });

  it("skips draft POST when transitioning ready -> booking with zero rooms selected", async () => {
    const base = readGroupState(fixture.data.groupBooking);
    let currentPhase: "ready" | "booking" = "ready";
    const makeMarket = () => ({
      phase: currentPhase,
      message:
        currentPhase === "ready"
          ? "Booking session not started."
          : "Booking session open.",
      presentation: "standard-terms",
      orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
      serverTime: 1_700_000_000_000,
      hold: null,
      groupCredit: { reference: "EDINBURGH-GROUP" },
      settlement: {
        gross: 0,
        losses: 0,
        amendments: 0,
        qualifyingRooms: 0,
        credit: 0,
        coach: 0,
        total: 0,
      },
    });
    const postActions: string[] = [];
    const fetchMock = vi.fn(async (_url, options) => {
      const a = options?.body ? JSON.parse(String(options.body)) : undefined;
      if (a?.action) postActions.push(a.action);
      return {
        ok: true,
        json: async () =>
          structuredClone({ group: { ...base, market: makeMarket() } }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupBooking />);
    await screen.findByText("Ready to book");

    fireEvent.click(
      screen.getByRole("button", { name: /^Northbridge Gardens / }),
    );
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
      const base = readGroupState(fixture.data.groupBooking);
      let currentPhase: "ready" | "booking" | "replanning" = "ready";
      const newerServerDraft = selectionSchema.parse({
        hotelId: "northbridge-gardens",
        rooms: [
          {
            roomId: "single",
            guests: [
              {
                name: "Newer Tab Guest",
                birthDate: "1985-05-05",
                arrival: "2027-05-14",
                departure: "2027-05-17",
                breakfastDates: [],
              },
            ],
            discountId: "",
            extraBed: false,
          },
        ],
      });
      const makeMarket = () => ({
        phase: currentPhase,
        message:
          currentPhase === "ready"
            ? "Booking session not started."
            : "Booking session open.",
        presentation: "standard-terms",
        orderPolicy: "One room per confirmation. Group reference EDINBURGH-GROUP.",
        serverTime: 1_700_000_000_000,
        hold: null,
        groupCredit: { reference: "EDINBURGH-GROUP" },
        settlement: {
          gross: 0,
          losses: 0,
          amendments: 0,
          qualifyingRooms: 0,
          credit: 0,
          coach: 0,
          total: 0,
        },
      });
      const postActions: string[] = [];
      const fetchMock = vi.fn(async (_url, options) => {
        const a = options?.body ? JSON.parse(String(options.body)) : undefined;
        if (a?.action) postActions.push(a.action);
        return {
          ok: true,
          json: async () =>
            structuredClone({
              group: {
                ...base,
                draft: currentPhase === "ready" ? base.draft : newerServerDraft,
                market: makeMarket(),
              },
            }),
        };
      });
      vi.stubGlobal("fetch", fetchMock);

      render(<GroupBooking />);
      await screen.findByText("Ready to book");

      // Stale tab edits local draft A while cached phase is still "ready".
      fireEvent.click(screen.getByRole("button", { name: "Add Single Room" }));
      fireEvent.change(screen.getByLabelText("Room 1 guest 1 full name"), {
        target: { value: "Stale Tab Guest" },
      });
      expect(postActions).toEqual([]);

      // Another tab of the same site activated session and saved newerServerDraft.
      currentPhase = targetPhase;
      window.dispatchEvent(new Event("focus"));

      await waitFor(() => {
        expect(
          (screen.getByLabelText("Room 1 guest 1 full name") as HTMLInputElement)
            .value,
        ).toBe("Newer Tab Guest");
      });
      expect(postActions).toEqual([]);
      expect(screen.queryByRole("alert")).toBeNull();
    },
  );
});
