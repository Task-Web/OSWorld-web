import fs from "node:fs";
import path from "node:path";
import React from "react";
import { renderToString } from "react-dom/server";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import fixture from "../../../fixtures/group-stays.json";
import type { GroupState } from "@/lib/group-stays";
import GroupStaysPage from "./page";
import { canPersistDraft } from "./draft-policy";

// Isolate the parent loading state from sibling packages' React installations.
vi.mock("../../components/vendor/MarketPanel", () => ({ default: () => null }));
vi.mock("../../components/vendor/AmendBooking", () => ({ default: () => null }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const baseSelection = {
  hotelId: "northbridge-royal",
  couponCode: "",
  rooms: [
    {
      roomId: "accessible-twin",
      guests: [
        {
          name: "Guohua Lin",
          birthDate: "1945-02-18",
          arrival: "2027-05-14",
          departure: "2027-05-17",
          breakfastDates: [],
        },
      ],
    },
  ],
};

it("renders before asynchronous group data exists", () => {
  expect(renderToString(<GroupStaysPage />)).toContain("Loading your stay options");
});

it("loads no external fonts or remote CSS on initial render", () => {
  const globalsCss = fs.readFileSync(
    path.resolve(process.cwd(), "src/app/globals.css"),
    "utf8",
  );
  expect(globalsCss).not.toMatch(/https?:\/\//i);
});

describe("canPersistDraft", () => {
  const baseGroup = fixture.data.groupBooking as unknown as GroupState;

  it("allows draft persistence in standalone mode without a market wrapper", () => {
    expect(canPersistDraft(baseGroup, { hotelId: "northbridge-royal", rooms: [], couponCode: "" })).toBe(true);
    expect(canPersistDraft(baseGroup, baseSelection)).toBe(true);
  });

  it("skips draft writes before session start and after submission", () => {
    const readyGroup = { ...baseGroup, market: { phase: "ready", groupCredit: { reference: "EDINBURGH-GROUP" } } };
    const submittedGroup = { ...baseGroup, market: { phase: "submitted", groupCredit: { reference: "EDINBURGH-GROUP" } } };
    expect(canPersistDraft(readyGroup, baseSelection)).toBe(false);
    expect(canPersistDraft(submittedGroup, baseSelection)).toBe(false);
  });

  it("only persists single-room drafts while single-room groupCredit rules are active", () => {
    const bookingGroup = { ...baseGroup, market: { phase: "booking", groupCredit: { reference: "EDINBURGH-GROUP" } } };
    expect(canPersistDraft(bookingGroup, { hotelId: "northbridge-gardens", rooms: [], couponCode: "" })).toBe(false);
    expect(canPersistDraft(bookingGroup, baseSelection)).toBe(true);
    expect(
      canPersistDraft(bookingGroup, {
        ...baseSelection,
        rooms: [...baseSelection.rooms, ...baseSelection.rooms],
      }),
    ).toBe(false);
  });

  it("allows draft writes in replanning phase for a valid single-room selection", () => {
    const replanningGroup = { ...baseGroup, market: { phase: "replanning", groupCredit: { reference: "EDINBURGH-GROUP" } } };
    expect(canPersistDraft(replanningGroup, baseSelection)).toBe(true);
  });
});

describe("pre-session and active-session group-stays UI", () => {
  it("allows browsing properties and adding rooms in ready phase without firing 422 draft POSTs", async () => {
    const readyGroup = {
      ...structuredClone(fixture.data.groupBooking),
      market: {
        phase: "ready",
        groupCredit: { reference: "EDINBURGH-GROUP" },
      },
    };
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ group: readyGroup }),
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupStaysPage />);
    await screen.findByRole("heading", { name: "Northbridge Royal" });

    fireEvent.change(screen.getByLabelText("Property"), {
      target: { value: "northbridge-gardens" },
    });
    await screen.findByRole("heading", { name: "Northbridge Gardens" });

    fireEvent.click(screen.getByRole("button", { name: "Add Accessible Twin" }));
    await screen.findByText("Who is staying in each room?");

    fireEvent.click(screen.getByRole("button", { name: "Review total" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      /Start your booking session above to lock in a live quote/i,
    );

    const postCalls = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(postCalls).toHaveLength(0);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("persists single-room drafts in booking phase while skipping empty-room property-switch drafts", async () => {
    const bookingGroup = {
      ...structuredClone(fixture.data.groupBooking),
      market: {
        phase: "booking",
        groupCredit: { reference: "EDINBURGH-GROUP" },
      },
    };
    const fetchMock = vi.fn().mockImplementation(async (_url, init) => {
      if (init?.method === "POST") {
        return { ok: true, json: async () => ({ saved: true, group: bookingGroup }) };
      }
      return { ok: true, json: async () => ({ group: bookingGroup }) };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GroupStaysPage />);
    await screen.findByRole("heading", { name: "Northbridge Royal" });

    fireEvent.change(screen.getByLabelText("Property"), {
      target: { value: "northbridge-gardens" },
    });
    await screen.findByRole("heading", { name: "Northbridge Gardens" });
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Add Accessible Twin" }));
    await waitFor(() => {
      const postCalls = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
      expect(postCalls).toHaveLength(1);
      expect(JSON.parse(String(postCalls[0][1].body)).action).toBe("draft");
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("public navigation & offline asset hygiene", () => {
  it("does not install disable-devtool redirects in Router.tsx", () => {
    const routerSrc = fs.readFileSync(path.resolve(process.cwd(), "src/Router.tsx"), "utf8");
    expect(routerSrc).not.toContain("disable-devtool");
    expect(routerSrc).not.toContain("window.location.replace('/')");
  });

  it("ensures all referenced offline photos exist in public/offline-photos", () => {
    const filesToCheck = [
      "src/views/HomePage.tsx",
      "src/views/AttractionsPage.tsx",
      "src/views/SearchResultsPage.tsx",
      "src/views/FlightsPage.tsx",
      "src/app/group-stays/page.tsx",
    ];
    for (const rel of filesToCheck) {
      const content = fs.readFileSync(path.resolve(process.cwd(), rel), "utf8");
      const matches = [...content.matchAll(/\/offline-photos\/([a-z0-9._-]+)/gi)];
      expect(matches.length).toBeGreaterThan(0);
      for (const [, filename] of matches) {
        const assetPath = path.resolve(process.cwd(), "public/offline-photos", filename);
        expect(fs.existsSync(assetPath), `Missing ${assetPath} referenced in ${rel}`).toBe(true);
      }
    }
  });

  it("does not instruct users that website URLs must start with hardcoded travelhub.com", () => {
    for (const rel of ["src/views/HelpPage.tsx", "src/views/TrustSafetyPage.tsx"]) {
      const content = fs.readFileSync(path.resolve(process.cwd(), rel), "utf8");
      expect(content).not.toMatch(/URLs?\s+starts?\s+with\s+"?travelhub\.com"?/i);
    }
  });
});
