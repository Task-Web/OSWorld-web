import base from "./vendor/group-stays.json";
import { readGroupState } from "./commerce";

export function defaultGroup() {
  const group = structuredClone(base.data.groupBooking);
  for (const hotel of group.catalog.hotels) {
    hotel.discounts = [];
    hotel.description =
      "An independently allocated StayAtlas rate. Compare the full price and cancellation policy before booking.";
    for (const room of hotel.rooms) {
      room.stayPrice = Math.max(0, room.stayPrice - 1500);
      room.mandatoryFee = 2500;
      room.feeRefundableUntil = room.refundableUntil;
    }
  }
  return readGroupState(group);
}
