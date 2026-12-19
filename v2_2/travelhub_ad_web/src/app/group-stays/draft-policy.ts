import type { BookingSelection, GroupState } from '@/lib/group-stays';

export interface DraftMarketContext extends Partial<GroupState> {
  market?: {
    phase?: string;
    groupCredit?: unknown;
  };
}

export function canPersistDraft(
  group: DraftMarketContext | null,
  next: BookingSelection,
): boolean {
  const market = group?.market;
  if (!market) return true;
  if (market.phase !== 'booking' && market.phase !== 'replanning') return false;
  if (market.groupCredit && next.rooms.length !== 1) return false;
  return true;
}
