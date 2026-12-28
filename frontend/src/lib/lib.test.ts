import { describe, expect, it } from 'vitest';
import type { Schemas } from './api';
import { day, partial, period, today } from './format';
import { blank, count, fill, read, write } from './filters';
import { words } from './labels';
import { buildTimeline, show } from './timeline';

const person = { id: 'u', name: 'Pat', is_active: true };

describe('dates', () => {
  it('never shifts a calendar date to the day before', () => {
    expect(day('2024-05-01')).toContain('1');
    expect(day('2024-05-01')).toContain('2024');
    expect(partial('2024-01')).toContain('2024');
  });
  it('shows job periods as precisely as they are known', () => {
    expect(period('2001', '2012')).toBe('2001 to 2012');
    expect(period('2015', null, true)).toBe('2015 to now');
    expect(period(null, '2012')).toBe('Until 2012');
    expect(period('2001')).toBe('From 2001');
    expect(period()).toBe('');
  });
  it('uses the local day for today', () => expect(today(new Date(2024, 0, 5, 23, 59))).toBe('2024-01-05'));
});

describe('timeline', () => {
  const change = (entity: string, action: string, at: string): Schemas['ChangeOut'] => ({
    id: entity + action, at, user: 'Pat', entity, action, source: 'manual', changes: {},
  });
  it('merges everything, newest first, without repeats', () => {
    const events = buildTimeline({
      notes: [{ id: 'n', note_type: 'general', visibility: 'team', content: 'Hi', created_at: '2024-02-01T10:00:00Z', updated_at: null, author: person, files: [] }],
      interactions: [{ id: 'i', interaction_type: 'call', occurred_on: '2024-03-01', direction: null, summary: null, outcome: null, created_at: '2024-04-01T00:00:00Z', author: person, files: [] }],
      changes: [
        change('candidate', 'created', '2024-01-01T00:00:00Z'),
        change('note', 'added', '2024-02-01T10:00:00Z'),
        change('note', 'removed', '2024-02-02T10:00:00Z'),
        change('interaction', 'logged', '2024-04-01T00:00:00Z'),
      ],
    });
    expect(events.map((event) => event.id)).toEqual(['i', 'noteremoved', 'n', 'candidatecreated']);
  });
  it('shows values in words', () => {
    expect(show(['a', 'b'])).toBe('a, b');
    expect([show(null), show([]), show(true)]).toEqual(['empty', 'empty', 'yes']);
    expect(words('owner_id')).toBe('Owner');
  });
});

describe('filters', () => {
  it('survive the address and a saved search', () => {
    const saved = { q: 'cfo', about: null, past_titles: true, min_years: 10, status: ['active'], term: [], tag: [], board: true, scope: 'mine', group: 'g' } as unknown as Schemas['CandidateFilters'];
    const filters = fill(saved);
    expect(filters).toEqual({ ...blank(), q: 'cfo', min_years: '10', status: ['active'], board: true, scope: 'mine', group: 'g' });
    expect(read(write(filters))).toEqual(filters);
    expect(count(filters)).toBe(3); // Not the words, nor whose they are.
  });
});
