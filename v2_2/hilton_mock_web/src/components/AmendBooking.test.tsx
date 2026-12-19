import React from "react";
import {afterEach, expect, it, vi} from "vitest";
import {cleanup, fireEvent, render, screen, waitFor} from "@testing-library/react";
import AmendBooking from "./AmendBooking";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const order={id:"NB-example",status:"confirmed",quote:{hotelId:"royal",checkIn:"2027-05-14",checkOut:"2027-05-17",
  lines:[{roomId:"family",name:"Family Room",discountId:"",extraBed:false,
    guests:[{name:"Hannah",birthDate:"1988-07-15",arrival:"2027-05-14",departure:"2027-05-17",breakfastDates:["2027-05-15"]}]}]}};
const market={phase:"replanning",amendmentPolicy:{fee:2500,description:"One amendment; price reductions are not refunded."}};

it("edits real guest fields and previews fees without cancelling or confirming",async()=>{
  const fetch=vi.fn(async()=>({ok:true,json:async()=>({amendment:{quote:{total:99500},fee:2500,retainedReduction:0,due:3400,token:"preview"}})}));
  vi.stubGlobal("fetch",fetch);
  render(<AmendBooking order={order} market={market}/>);
  fireEvent.click(screen.getByText("Change guests on NB-example"));
  fireEvent.change(screen.getByLabelText("name"),{target:{value:"Daniel Brooks"}});
  fireEvent.click(screen.getByText("Add guest"));
  expect(screen.getAllByLabelText("name")).toHaveLength(2);
  fireEvent.click(screen.getByText("Remove guest 2"));
  fireEvent.click(screen.getByText("Review guest amendment"));
  await waitFor(()=>expect(screen.getByText("Confirm guest amendment")).toBeTruthy());
  const body=JSON.parse((fetch.mock.calls[0] as unknown as [string, { body: string }])[1].body);
  expect(body.action).toBe("amend-quote");
  expect(body.selection.rooms[0].guests[0].name).toBe("Daniel Brooks");
  expect(screen.getByRole("status").textContent).toContain("£34.00");
  fireEvent.change(screen.getByLabelText("name"),{target:{value:"Mia Brooks"}});
  expect(screen.queryByText("Confirm guest amendment")).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("does not expose amendment controls for legacy, submitted or already amended orders",()=>{
  const {rerender}=render(<AmendBooking order={order} market={null}/>);
  expect(screen.queryByText(/Change guests on/)).toBeNull();
  rerender(<AmendBooking order={order} market={{...market,phase:"submitted"}}/>);
  expect(screen.queryByText(/Change guests on/)).toBeNull();
  rerender(<AmendBooking order={{...order,amendment:{due:3400,fee:2500,retainedReduction:0}}} market={market}/>);
  expect(screen.queryByText(/Change guests on/)).toBeNull();
  expect(screen.getByText(/Additional payment/).textContent).toContain("£34.00");
});
