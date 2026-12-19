/** Parse camera EXIF and application ISO dates without displaying Invalid Date. */
export function parseGalleryDate(value) {
  if (value instanceof Date) {
    return Number.isFinite(value.getTime()) ? new Date(value.getTime()) : null;
  }
  if (typeof value !== 'string' || !value.trim()) return null;
  let text = value.trim();
  const parts = text.match(/^(\d{4})([-:])(\d{2})\2(\d{2})(?=T|\s|$)/);
  if (parts) {
    const year = Number(parts[1]);
    const month = Number(parts[3]);
    const day = Number(parts[4]);
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    if (month < 1 || month > 12 || day < 1 || day > days[month - 1]) return null;
    text = `${parts[1]}-${parts[3]}-${parts[4]}${text.slice(10)}`;
    if (text.length === 10) {
      const local = new Date(0);
      local.setFullYear(year, month - 1, day);
      local.setHours(0, 0, 0, 0);
      return local;
    }
    text = text.replace(/^(\d{4}-\d{2}-\d{2})\s+/, '$1T');
  }
  const date = new Date(text);
  return Number.isFinite(date.getTime()) ? date : null;
}

export function galleryDateLabel(value) {
  const date = parseGalleryDate(value);
  return date ? date.toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric'}) : '';
}

/** Calendar day encoded by the camera, independent of the viewer's timezone. */
export function galleryCaptureDateKey(value) {
  if (typeof value === 'string') {
    const match = value.trim().match(/^(\d{4})([-:])(\d{2})\2(\d{2})(?=T|\s|$)/);
    if (match) return parseGalleryDate(value) ? `${match[1]}-${match[3]}-${match[4]}` : '';
  }
  const date = parseGalleryDate(value);
  if (!date) return '';
  return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
}
