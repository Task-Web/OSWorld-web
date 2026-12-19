/** Refresh policy only; no timers, requests, document access or state writes. */
export function canRefreshManager({busy = false, documentHidden = false, hasDialog = false,
  editing = false, focusedTag = '', focusedEditable = false} = {}) {
  if (busy || documentHidden || hasDialog || editing) return false;
  if (focusedEditable === true || focusedEditable === 'true' || focusedEditable === 'plaintext-only') return false;
  const tag = typeof focusedTag === 'string' ? focusedTag.toUpperCase() : '';
  return !['INPUT', 'TEXTAREA', 'SELECT'].includes(tag);
}

export function refreshedBookingDate(days, currentDate, preserve = false) {
  const dates = Array.isArray(days) ? days.map(day => typeof day === 'string' ? day : day?.date)
    .filter(date => typeof date === 'string' && date) : [];
  if (typeof currentDate === 'string' && currentDate && dates.includes(currentDate)) return currentDate;
  // A 409 refresh must show the same chosen date as unavailable, not silently
  // switch the customer's appointment to another day.
  if (preserve && typeof currentDate === 'string' && currentDate) return currentDate;
  return dates[0] || '';
}
