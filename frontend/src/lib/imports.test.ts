import { expect, test } from 'vitest';
import type { Schemas } from './api';
import { differences } from './candidate';
import { active, finished, standing } from './imports';

const batch = (counts: Schemas['ImportOut']['counts'], more: Partial<Schemas['ImportOut']> = {}): Schemas['ImportOut'] => ({
  id: 'x', name: 'x', is_list: false, state: 'running', created_at: '2026-01-01T00:00:00Z', created_by: 'x', possible_duplicates: 0, counts,
  total: Object.values(counts).reduce((sum, value) => sum + (value ?? 0), 0), ...more,
});

test('a batch is described in words', () => {
  expect(standing(batch({ waiting: 3, reading: 1, review: 2, failed: 1 }))).toBe('7 files, 4 still to do, 2 to check, 1 failed');
  expect(standing(batch({ done: 1 }, { is_list: true }))).toBe('1 row, finished');
  expect(standing(batch({ waiting: 2 }, { state: 'paused' }))).toBe('2 files, paused');
  expect(finished(batch({ waiting: 3, done: 2 }))).toBe(2);
});

test('a paused batch still finishes the file being read', () => {
  expect(active(batch({ waiting: 2 }, { state: 'paused' }))).toBe(false);
  expect(active(batch({ waiting: 2, reading: 1 }, { state: 'paused' }))).toBe(true);
  expect(active(batch({ review: 2 }))).toBe(false);
});

test('only real disagreements are shown before a merge', () => {
  const person = (values: object) => ({ relationship_status: 'new', owner: null, ...values }) as unknown as Schemas['CandidateOut'];
  const one = person({ current_title: 'CFO', location_city: 'Boston', source: null });
  expect(differences(one, person({ current_title: 'cfo ', location_city: 'Atlanta', source: 'Referral' }))).toEqual([{ field: 'location_city', kept: 'Boston', other: 'Atlanta' }]);
  expect(differences(person({}), person({ relationship_status: 'do_not_contact' }))).toEqual([]);
});
