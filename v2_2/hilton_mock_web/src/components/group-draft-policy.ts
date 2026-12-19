import type { GroupSelection, GroupState } from "@/lib/group-booking";
import type { MarketSummary } from "./MarketPanel";

export interface DraftMarketContext extends Partial<GroupState> {
  market?: Pick<MarketSummary, "phase" | "groupCredit">;
}

export function canPersistDraft(
  group: DraftMarketContext | null | undefined,
  next: GroupSelection,
): boolean {
  const market = group?.market;
  if (!market) return true;
  if (market.phase !== "booking" && market.phase !== "replanning") return false;
  if (market.groupCredit && next.rooms.length !== 1) return false;
  return true;
}
