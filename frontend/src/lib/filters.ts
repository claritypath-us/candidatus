import type { Schemas } from './api';

/** The search on screen. Text boxes hold empty strings; the address and API leave those out. */
export interface Filters {
  q: string; about: string; title: string; past_titles: boolean; employer: string; location: string; education: string;
  status: Schemas['Relationship'][]; term: string[]; tag: string[]; owner: string; min_years: string;
  scope: '' | 'mine' | 'shared' | 'held'; group: string; board: boolean; ma: boolean; added_from: string; added_to: string;
  contacted_since: string; not_contacted_since: string; hide_archived: boolean; sort: string;
}

/** A search for everyone. */
export function blank(): Filters {
  return {
    q: '', about: '', title: '', past_titles: true, employer: '', location: '', education: '',
    status: [], term: [], tag: [], owner: '', min_years: '', scope: '', group: '', board: false, ma: false,
    added_from: '', added_to: '', contacted_since: '', not_contacted_since: '', hide_archived: false, sort: '',
  };
}

/** Reads a search from the address. */
export function read(query: URLSearchParams): Filters {
  const result = blank();
  const values = result as unknown as Record<string, string | boolean | string[]>;
  for (const [name, start] of Object.entries(values)) {
    if (!query.has(name)) continue;
    if (Array.isArray(start)) values[name] = query.getAll(name);
    else values[name] = typeof start === 'boolean' ? query.get(name) === 'true' : (query.get(name) ?? '');
  }
  return result;
}

/** Reads a search that the API sent, such as a saved one. */
export function fill(found: Schemas['CandidateFilters']): Filters {
  const result = blank();
  const values = result as unknown as Record<string, string | boolean | string[]>;
  for (const [name, start] of Object.entries(values)) {
    const value = (found as Record<string, unknown>)[name];
    if (value === null || value === undefined) continue;
    values[name] = typeof start === 'string' ? String(value) : (value as boolean | string[]);
  }
  return result;
}

/** Writes a search for the address or the API, leaving out everything at its starting value. */
export function write(filters: Filters): URLSearchParams {
  const query = new URLSearchParams();
  const start = blank() as unknown as Record<string, unknown>;
  for (const [name, value] of Object.entries(filters)) {
    if (Array.isArray(value)) value.forEach((item) => query.append(name, item));
    else if (value !== start[name] && String(value).trim()) query.set(name, String(value));
  }
  return query;
}

/** The same search as a request body. */
export function body(filters: Filters): Record<string, unknown> {
  const start = blank() as unknown as Record<string, unknown>;
  return Object.fromEntries(
    Object.entries(filters).filter(([name, value]) => (Array.isArray(value) ? value.length : value !== start[name])),
  );
}

/** Counts the filters in use, not counting the search words, whose they are, and sorting. */
export function count(filters: Filters): number {
  return Object.keys(body({ ...filters, q: '', scope: '', group: '', sort: '' })).length;
}
