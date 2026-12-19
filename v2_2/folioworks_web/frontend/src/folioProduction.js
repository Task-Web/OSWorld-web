const ordered = value => Array.isArray(value) ? value.map(ordered) : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key])])) : value;
const same = (left, right) => JSON.stringify(ordered(left)) === JSON.stringify(ordered(right));

function approvalAvailability(album, {unsaved = false} = {}) {
  if (unsaved) return {allowed: false, reason: 'Save the current design before preparing production files.'};
  const latest = [...(album?.proofs || [])].sort((a, b) => Number(b.version || 0) - Number(a.version || 0))[0];
  if (!latest) return {allowed: false, reason: 'Send the current design to your client for approval before production export.'};
  if (!['document', 'metadata', 'cover'].every(key => same(album[key], latest[key]))) {
    return {allowed: false, reason: 'The saved design has changed. Send a new proof and obtain approval for that version.'};
  }
  if (album.approval !== 'approved' || latest.status !== 'approved') {
    return {allowed: false, reason: 'The current proof needs client approval before production export.'};
  }
  return {allowed: true, reason: ''};
}

export function productionExportAvailability(album, {unsaved = false, preflight = album?.preflight} = {}) {
  const approval = approvalAvailability(album, {unsaved});
  if (!approval.allowed) return approval;
  if (preflight?.ok !== true) return {allowed: false, reason: 'Run preflight and resolve blocking issues before production export.'};
  return {allowed: true, reason: ''};
}

export function coverProductionExportAvailability(album, {unsaved = false, coverPreflight} = {}) {
  const approval = approvalAvailability(album, {unsaved});
  if (!approval.allowed) return approval;
  if (coverPreflight?.production_allowed !== true) return {allowed: false, reason: 'Save the cover and resolve its supplier checks before production export.'};
  return {allowed: true, reason: ''};
}
