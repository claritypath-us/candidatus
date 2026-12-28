const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
const DAY_UTC = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: 'UTC' });
const MOMENT = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const MONTH = new Intl.DateTimeFormat(undefined, { month: 'short', year: 'numeric', timeZone: 'UTC' });

/** Shows a calendar date (`2024-05-01`) or the local day of a moment. */
export function day(value: string): string {
  // A plain date has no time zone; reading it as local time could show the day before.
  return value.length === 10 ? DAY_UTC.format(new Date(value)) : DAY.format(new Date(value));
}

/** Shows a moment in local time. */
export function moment(value: string): string {
  return MOMENT.format(new Date(value));
}

/** Shows a job date that may be only a year. */
export function partial(value: string): string {
  return value.length === 4 ? value : MONTH.format(new Date(`${value}-01`));
}

/** Shows when a job started and ended. */
export function period(start?: string | null, end?: string | null, current?: boolean): string {
  const last = current ? 'now' : end ? partial(end) : '';
  if (!start) return last && (current ? 'Current' : `Until ${last}`);
  return last ? `${partial(start)} to ${last}` : `From ${partial(start)}`;
}

/** Shows the size of a file. */
export function size(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Shows when a project starts and finishes. Both are optional. */
export function span(start?: string | null, finish?: string | null): string {
  if (start && finish) return `${day(start)} to ${day(finish)}`;
  return start ? `From ${day(start)}` : finish ? `Until ${day(finish)}` : '';
}

/** Today's date where the person is, as `YYYY-MM-DD`. */
export function today(now = new Date()): string {
  const pad = (part: number) => String(part).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
