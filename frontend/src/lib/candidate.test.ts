import { describe, expect, it } from 'vitest';
import type { Schemas } from './api';
import { fieldsOf, hasJob, remark, withDraft } from './candidate';

const draft = {
  candidate: {
    first_name: 'Jane', last_name: 'Roe', current_title: 'CFO', career_status: 'employed',
    contacts: [{ kind: 'phone', value: '404-555-0142' }, { kind: 'email', value: 'jane@example.com' }],
    skills: ['SAP', 'treasury'], term_ids: ['a', 'b'],
  },
  doubts: ['last_name'],
} as unknown as Schemas['ResumeDraft'];
const saved = {
  first_name: 'Jane', current_title: 'Controller', owner: null, relationship_status: 'active',
  contacts: [{ kind: 'phone', value: '(404) 555-0142', verification: 'verified' }],
  tags: [{ id: 't', name: 'Board ready' }],
  terms: [{ id: 'a', kind: 'industry', name: 'Healthcare' }, { id: 's', kind: 'skill', name: 'Treasury' }],
  positions: [{ title: 'CFO', employer: 'MedCo' }], education: [],
} as unknown as Schemas['CandidateOut'];

describe('resume and profile', () => {
  it('fills an empty form', () => {
    const form = withDraft(fieldsOf(undefined, 'me'), draft);
    expect(form).toMatchObject({ first_name: 'Jane', current_title: 'CFO', owner_id: 'me', career_status: 'employed', skills: ['SAP', 'treasury'] });
  });
  it('adds to a saved profile without replacing anything', () => {
    const form = withDraft(fieldsOf(saved, 'me'), draft);
    expect(form).toMatchObject({ last_name: 'Roe', current_title: 'Controller', relationship_status: 'active', owner_id: null, tags: ['Board ready'], skills: ['Treasury', 'SAP'], term_ids: ['a', 'b'] });
    expect(form.contacts.map((row) => row.value)).toEqual(['(404) 555-0142', 'jane@example.com']);
  });
  it('says what needs a look', () => {
    expect(remark(draft, 'last_name', 'Roe')).toEqual({ kind: 'doubt' });
    expect(remark(draft, 'last_name', 'Rowe')).toEqual({ kind: 'other', value: 'Roe' });
    expect(remark(draft, 'first_name', 'Jane')).toBeNull();
    expect(remark(draft, 'suffix', 'Jr.')).toBeNull();
  });
  it('recognises jobs that are already saved', () => {
    expect(hasJob(saved, { title: 'cfo', employer: 'MEDCO' } as Schemas['DraftPosition'])).toBe(true);
    expect(hasJob(saved, { title: 'CFO', employer: 'Other' } as Schemas['DraftPosition'])).toBe(false);
    expect(hasJob(undefined, { title: 'CFO', employer: 'MedCo' } as Schemas['DraftPosition'])).toBe(false);
  });
});
