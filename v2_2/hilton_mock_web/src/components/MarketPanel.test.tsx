import React from "react";
import {afterEach, expect, it, vi} from "vitest";
import {cleanup, fireEvent, render, screen, waitFor} from "@testing-library/react";
import MarketPanel from "./MarketPanel";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it("v9 keeps discoverable terms without reassignment coaching",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({group:{market:{
    ...market,presentation:"standard-terms",message:"Initial review complete."
  }}})})));
  render(<MarketPanel onGroup={()=>{}}/>);
  await screen.findByText("Initial review complete.");
  const details=screen.getByText("Group rate terms").closest("details");
  expect(details?.hasAttribute("open")).toBe(false);
  expect(details?.textContent).toContain("£300");
  expect(screen.queryByText(/Names may change/)).toBeNull();
  expect(screen.queryByText(/incomplete room reassignment/)).toBeNull();
  expect(screen.getByText("Review cancellation NB-double")).toBeTruthy();
});
const balance={gross:424350,losses:0,amendments:0,coach:0,qualifyingRooms:3,credit:30000,total:394350};
const market={phase:"replanning",message:"Private updates available",orderPolicy:"One room per confirmation.",
  groupCredit:{reference:"EDINBURGH-GROUP"},settlement:balance,
  cancellationOrders:[{id:"NB-double",hotel:"Royal"}]};

it("discloses credit clawback and requires a reviewed cancellation token",async()=>{
  const fetch=vi.fn(async(_url:unknown,opts?:{body?:string})=>{
    const body=opts?.body?JSON.parse(opts.body):{};
    return {ok:true,json:async()=>({group:{market},...(body.action==="cancel-quote"?{
      cancellationPreview:{token:"review-token",refunded:0,retained:88050,creditLost:30000,netRefund:-30000,
        settlement:{...balance,credit:0,total:424350}}}: {})})};
  });
  vi.stubGlobal("fetch",fetch);
  render(<MarketPanel onGroup={()=>{}}/>);
  await screen.findByText("Group reference EDINBURGH-GROUP");
  expect(screen.queryByText("Confirm reviewed cancellation")).toBeNull();
  fireEvent.click(screen.getByText("Review cancellation NB-double"));
  await screen.findByText("Confirm reviewed cancellation");
  expect(screen.getByRole("status").textContent).toContain("£300.00");
  expect(screen.getByRole("status").textContent).toContain("£4243.50");
  expect(fetch.mock.calls.filter(([,o])=>o?.body && JSON.parse(o.body).action==="cancel")).toHaveLength(0);
  fireEvent.click(screen.getByText("Confirm reviewed cancellation"));
  await waitFor(()=>expect(fetch.mock.calls.some(([,o])=>o?.body && JSON.parse(o.body).token==="review-token")).toBe(true));
});

it("leaves legacy identities without linked-credit controls",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({group:{market:{phase:"booking",message:"Legacy"}}})})));
  render(<MarketPanel onGroup={()=>{}}/>);
  await screen.findByText("Legacy");
  expect(screen.queryByLabelText("Linked group reservations")).toBeNull();
});

it("keeps ready-phase top desk compact without TeamChat or inline 3-minute hold copy",async()=>{
  const readyMarket={
    ...market,
    phase:"ready",
    presentation:"standard-terms",
    message:"Booking session not started.",
    serverTime:1_700_000_000_000,
    hold:null,
  };
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({group:{market:readyMarket}})})));
  render(<MarketPanel initialMarket={readyMarket} onGroup={()=>{}}/>);
  expect(screen.getByText("Group Booking Desk")).toBeTruthy();
  expect(screen.getByText("Ready to book")).toBeTruthy();
  expect(screen.getByRole("button",{name:"Start booking session"})).toBeTruthy();
  expect(screen.queryByText(/TeamChat/i)).toBeNull();
  expect(screen.queryByText(/Reviewing a quote reserves its rooms for 3 minutes/i)).toBeNull();
  expect(screen.queryByText("Group reference EDINBURGH-GROUP")).toBeNull();

  fireEvent.click(screen.getByRole("button",{name:"Group details"}));
  expect(screen.getByText("Group reference EDINBURGH-GROUP")).toBeTruthy();
  const holdDetails=screen.getByText("Quote hold & booking policy").closest("details");
  expect(holdDetails?.hasAttribute("open")).toBe(false);
  expect(screen.queryByText(/TeamChat/i)).toBeNull();
});

it("immediately refreshes market phase on window focus and tab visibility restore",async()=>{
  const readyMarket={
    ...market,
    phase:"ready",
    presentation:"standard-terms",
    message:"Booking session not started.",
    serverTime:1_700_000_000_000,
    hold:null,
  };
  const bookingMarket={
    ...readyMarket,
    phase:"booking",
    message:"Booking session open.",
  };
  const onGroup=vi.fn();
  const fetchMock=vi.fn()
    .mockResolvedValueOnce({ok:true,json:async()=>({group:{market:bookingMarket}})})
    .mockResolvedValueOnce({ok:true,json:async()=>({group:{market:{...bookingMarket,phase:"replanning",message:"Initial review complete."}}})});
  vi.stubGlobal("fetch",fetchMock);

  render(<MarketPanel initialMarket={readyMarket} onGroup={onGroup}/>);
  expect(screen.getByText("Ready to book")).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledTimes(0);

  window.dispatchEvent(new Event("focus"));
  await screen.findByText("Booking open");
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(onGroup).toHaveBeenCalledWith({market:bookingMarket});

  Object.defineProperty(document,"visibilityState",{value:"hidden",configurable:true});
  document.dispatchEvent(new Event("visibilitychange"));
  expect(fetchMock).toHaveBeenCalledTimes(1);

  Object.defineProperty(document,"visibilityState",{value:"visible",configurable:true});
  document.dispatchEvent(new Event("visibilitychange"));
  await screen.findByText("Revision open");
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
