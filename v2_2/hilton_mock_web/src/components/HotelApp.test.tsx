import React from "react";
import { beforeEach, afterEach, describe, it, expect, vi } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup,
} from "@testing-library/react";
import HotelApp from "./HotelApp";
import { defaultHotel, applyAction } from "@/lib/hotel";
import city from "../../fixtures/city-break.json";
import limited from "../../fixtures/limited-suite.json";
import { parseHotel } from "@/lib/hotel-schema";
beforeEach(() => {
  let hotel = defaultHotel([]);
  hotel.session.cookieConsent = true;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url, options) => {
      if (options?.body) hotel = applyAction(hotel, JSON.parse(options.body));
      return { ok: true, json: async () => ({ hotel }) };
    }),
  );
  vi.stubGlobal("scrollTo", vi.fn());
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
describe("interactive hotel", () => {
  it("submits once while the final field save is still pending", async () => {
    let hotel = parseHotel(city.data.hotel);
    hotel = applyAction(hotel, {
      action: "room",
      payload: { roomId: "city-king", index: 0 },
    });
    hotel = applyAction(hotel, {
      action: "rate",
      payload: { rateId: "flex", member: false },
    });
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    let guestWrites = 0,
      bookingWrites = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url, options) => {
        if (options?.body) {
          const input = JSON.parse(options.body);
          if (input.action === "guest" && ++guestWrites === 1) await gate;
          if (input.action === "book") bookingWrites++;
          hotel = applyAction(hotel, input);
        }
        return { ok: true, json: async () => ({ hotel }) };
      }),
    );
    render(<HotelApp page="book/payment" />);
    const first = await screen.findByLabelText("First name");
    fireEvent.change(first, { target: { value: "Alex" } });
    fireEvent.change(screen.getByLabelText("Last name"), {
      target: { value: "Example" },
    });
    const email = screen.getByLabelText("Email");
    fireEvent.change(email, { target: { value: "alex@example.invalid" } });
    fireEvent.blur(email);
    await waitFor(() => expect(guestWrites).toBe(1));
    const submit = screen.getByRole("button", {
      name: "Book Reservation",
    });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    fireEvent.click(submit);
    release();
    expect(
      await screen.findByRole("heading", {
        name: "Your stay is confirmed",
      }),
    ).toBeInTheDocument();
    expect(bookingWrites).toBe(1);
    expect(hotel.bookings[0].guest.firstName).toBe("Alex");
  });
  it.each([city, limited])(
    "renders injected identity, price and availability",
    async (fixture) => {
      const hotel = parseHotel(fixture.data.hotel);
      vi.stubGlobal(
        "fetch",
        vi.fn(async () => ({ ok: true, json: async () => ({ hotel }) })),
      );
      render(<HotelApp page="rooms" />);
      expect(
        await screen.findByRole("heading", { name: hotel.catalog.name }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("heading", { name: "Family Studio Suite" }),
      ).toBeInTheDocument();
      if (hotel.catalog.id === "northbridge-garden-edinburgh") {
        expect(
          screen.getByRole("button", { name: "Sold out for these dates" }),
        ).toBeDisabled();
        expect(
          screen.getByRole("button", { name: "Explore Rates From £279.00" }),
        ).toBeEnabled();
      } else
        expect(
          screen.getByRole("button", { name: "Explore Rates From £108.00" }),
        ).toBeEnabled();
    },
  );
  it("loads the room catalog and enters the rate-selection page", async () => {
    render(<HotelApp page="rooms" />);
    await waitFor(() =>
      expect(screen.queryByText("Loading hotel…")).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("heading", { name: "Double Guest Room" }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getAllByRole("button", { name: "Explore Rates From £381.98" })[0],
    );
    expect(
      await screen.findByRole("heading", { name: "Select a Rate" }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Select Flexible Rate" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Customize Your Stay" }),
    ).toBeInTheDocument();
  });
  it("shows separate rate code fields and keeps account inputs disabled", async () => {
    render(<HotelApp page="home" />);
    await waitFor(() =>
      expect(screen.queryByText("Loading hotel…")).not.toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Special rates" }));
    expect(screen.getByLabelText("Group code")).toBeInTheDocument();
    expect(screen.getByLabelText("Corporate account")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Done" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close modal" }));
    fireEvent.click(screen.getByRole("button", { name: /Sign In/ }));
    expect(
      screen.getByRole("heading", { name: "Sign In" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeDisabled();
  });
  it("opens Language modal with Language heading and populates all gallery tabs", async () => {
    const gallery = [
      {
        alt: "Hotel lobby and front desk / reception area",
        src: "/hotel-photos/lobby-reception.webp",
      },
      {
        alt: "King Junior Suite",
        src: "/hotel-photos/king-junior-suite.webp",
      },
      {
        alt: "Northbridge Lounge hotel bar with warm lighting and booth seating",
        src: "/hotel-photos/northbridge-lounge-bar.webp",
      },
      {
        alt: "The Lantern Kitchen hotel breakfast buffet and sunlit dining area",
        src: "/hotel-photos/lantern-kitchen-breakfast.webp",
      },
      {
        alt: "Marble guest bathroom with walk-in rain shower",
        src: "/hotel-photos/marble-bathroom.webp",
      },
    ];
    let hotel = defaultHotel(gallery);
    hotel.session.cookieConsent = true;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url, options) => {
        if (options?.body) hotel = applyAction(hotel, JSON.parse(options.body));
        return { ok: true, json: async () => ({ hotel }) };
      }),
    );
    render(<HotelApp page="gallery" />);
    await waitFor(() =>
      expect(screen.queryByText("Loading hotel…")).not.toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: /Language: English/ }));
    expect(
      screen.getByRole("heading", { name: "Language" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    for (const tab of ["All", "Hotel", "Rooms", "Dining", "Amenities"]) {
      fireEvent.click(screen.getByRole("button", { name: tab }));
      expect(screen.getAllByRole("img").length).toBeGreaterThan(0);
    }
  });
});
