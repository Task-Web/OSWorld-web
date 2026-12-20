/** Studio wall-clock inputs and labels, independent of the browser's timezone. */
const WALL = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?)?$/;
const OFFSET = /(?:Z|[+-]\d{2}:?\d{2})$/i;

function wall(value) {
  if (typeof value !== 'string') return null;
  const match = value.trim().match(WALL);
  if (!match) return null;
  const [year, month, day, hour = 0, minute = 0, second = 0] = match.slice(1, 7).map(v => v === undefined ? undefined : Number(v));
  const ms = Number((match[7] || '').slice(0, 3).padEnd(3, '0'));
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  date.setUTCHours(hour, minute, second, ms);
  if (year < 1 || month < 1 || month > 12 || day < 1 || hour > 23 || minute > 59 || second > 59 ||
      date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return {date, dateOnly: match[4] === undefined};
}

function input(value, timezone) {
  // Validate rather than silently falling back to the local browser timezone.
  if (typeof timezone !== 'string' || !timezone.trim()) throw new RangeError('Studio timezone is required');
  new Intl.DateTimeFormat('en-US', {timeZone: timezone});
  if (value === null || value === undefined || value === '') return null;
  const plain = wall(value);
  if (plain) return {...plain, timeZone: 'UTC'};
  let date;
  if (value instanceof Date) date = new Date(value.getTime());
  else if (typeof value === 'number' && Number.isFinite(value)) date = new Date(value);
  else if (typeof value === 'string' && OFFSET.test(value.trim())) {
    const sourceWall = wall(value.trim().replace(OFFSET, ''));
    if (!sourceWall || sourceWall.dateOnly) return null;
    date = new Date(value.trim().replace(' ', 'T'));
  }
  else return null;
  return Number.isNaN(date.getTime()) ? null : {date, dateOnly: false, timeZone: timezone};
}

export function studioInput(value, timezone) {
  const parsed = input(value, timezone);
  if (!parsed) return '';
  const parts = new Intl.DateTimeFormat('en-US', {timeZone: parsed.timeZone, year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'}).formatToParts(parsed.date);
  const values = Object.fromEntries(parts.map(p => [p.type, p.value]));
  return `${values.year.padStart(4, '0')}-${values.month}-${values.day}T${values.hour}:${values.minute}`;
}

export function studioDate(value, timezone) {
  return studioInput(value, timezone).slice(0, 10);
}

export function studioDay(value, timezone, opts = {}) {
  const parsed = input(value, timezone);
  return parsed ? new Intl.DateTimeFormat('en-US', {month: 'short', day: 'numeric', year: 'numeric',
    ...opts, timeZone: parsed.timeZone}).format(parsed.date) : '—';
}

export function studioTime(value, timezone, opts = {}) {
  const parsed = input(value, timezone);
  return parsed && !parsed.dateOnly ? new Intl.DateTimeFormat('en-US', {hour: 'numeric', minute: '2-digit',
    ...opts, timeZone: parsed.timeZone}).format(parsed.date) : '—';
}

export function studioFormatters(timezone) {
  if (typeof timezone !== 'string' || !timezone.trim()) throw new RangeError('Studio timezone is required');
  new Intl.DateTimeFormat('en-US', {timeZone: timezone});
  return {day: (value, opts = {}) => studioDay(value, timezone, opts),
          time: (value, opts = {}) => studioTime(value, timezone, opts)};
}
