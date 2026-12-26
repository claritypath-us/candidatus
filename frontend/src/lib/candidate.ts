import type { Schemas } from './api';

type Person = Schemas['CandidateOut'];
type Draft = Schemas['ResumeDraft'];
type Contact = Pick<Schemas['ContactOut'], 'kind' | 'value'>;

/** The single-value text boxes of the candidate form. */
export const TEXT_FIELDS = [
  'first_name', 'middle_name', 'last_name', 'preferred_name', 'suffix', 'current_title', 'current_employer',
  'location_city', 'location_state', 'location_country', 'preferred_location', 'profile_summary', 'source',
] as const;
export type TextField = (typeof TEXT_FIELDS)[number];

/** What the candidate form edits. */
export interface CandidateFields extends Record<TextField, string> {
  career_status: Schemas['CareerStatus'] | null;
  relationship_status: Schemas['Relationship'];
  relocation: Schemas['Relocation'] | null;
  owner_id: string | null;
  contacts: Contact[];
  tags: string[];
  skills: string[];
  term_ids: string[];
}

/** Fills the form from a saved candidate, or leaves it empty for a new one. */
export function fieldsOf(person: Person | undefined, owner: string | null): CandidateFields {
  const text = Object.fromEntries(TEXT_FIELDS.map((name) => [name, person?.[name] ?? ''])) as Record<TextField, string>;
  return {
    ...text,
    career_status: person?.career_status ?? null,
    relationship_status: person?.relationship_status ?? 'new',
    relocation: person?.relocation ?? null,
    owner_id: person ? (person.owner?.id ?? null) : owner,
    contacts: person?.contacts.map(({ kind, value }) => ({ kind, value })) ?? [],
    tags: person?.tags.map((tag) => tag.name) ?? [],
    skills: person?.terms.filter((term) => term.kind === 'skill').map((term) => term.name) ?? [],
    term_ids: person?.terms.filter((term) => term.kind !== 'skill').map((term) => term.id) ?? [],
  };
}

const same = (one: string, two: string) => one.trim().toLowerCase() === two.trim().toLowerCase();

/** Reduces a phone number or link to what identifies it. */
function bare({ kind, value }: Contact): string {
  const text = kind === 'phone' ? value.replace(/\D/g, '') : value.toLowerCase().replace(/^https?:\/\/(www\.)?|\/+$/g, '');
  return `${kind} ${text}`;
}

/** Adds what a resume says. It fills gaps and extends lists, but never replaces a saved value. */
export function withDraft(fields: CandidateFields, draft: Draft): CandidateFields {
  const found = draft.candidate;
  const result = { ...fields };
  for (const name of TEXT_FIELDS) result[name] = fields[name] || (found[name] ?? '');
  result.career_status = fields.career_status ?? found.career_status ?? null;
  const known = new Set(fields.contacts.map(bare));
  result.contacts = [...fields.contacts, ...(found.contacts ?? []).filter((row) => !known.has(bare(row)))];
  result.skills = [...fields.skills, ...(found.skills ?? []).filter((skill) => !fields.skills.some((have) => same(have, skill)))];
  result.term_ids = [...new Set([...fields.term_ids, ...(found.term_ids ?? [])])];
  return result;
}

/** What to tell the reviewer about a text box, if anything. */
export function remark(draft: Draft, name: TextField, value: string): { kind: 'doubt' } | { kind: 'other'; value: string } | null {
  const found = draft.candidate[name];
  if (!found) return null;
  if (!same(found, value)) return { kind: 'other', value: found };
  return draft.doubts?.includes(name) ? { kind: 'doubt' } : null;
}

/** Says whether a job from a resume is already on the profile. */
export function hasJob(person: Person | undefined, job: Schemas['DraftPosition']): boolean {
  return person?.positions.some((row) => same(row.title, job.title ?? '') && same(row.employer, job.employer ?? '')) ?? false;
}

/** Says whether an education entry from a resume is already on the profile. */
export function hasSchool(person: Person | undefined, entry: Schemas['DraftEducation']): boolean {
  return person?.education.some((row) => same(row.degree ?? '', entry.degree ?? '') && same(row.institution ?? '', entry.institution ?? '')) ?? false;
}

/** The single-value fields that two profiles can disagree about when they are merged. */
const MERGE_FIELDS = [
  'first_name', 'middle_name', 'last_name', 'preferred_name', 'suffix', 'current_title', 'current_employer', 'career_status',
  'relationship_status', 'location_city', 'location_state', 'location_country', 'preferred_location', 'relocation', 'source', 'profile_summary',
] as const satisfies readonly Schemas['MergeIn']['take'][number][];
export type MergeField = (typeof MERGE_FIELDS)[number] | 'owner_id';

/** Lists where two profiles both have a value and the values differ. */
export function differences(kept: Person, other: Person): { field: MergeField; kept: string; other: string }[] {
  const found: { field: MergeField; kept: string; other: string }[] = [];
  for (const field of MERGE_FIELDS) {
    const [mine, theirs] = [kept[field], other[field]];
    // "Do not contact" always wins, so there is nothing to choose.
    if (field === 'relationship_status' && [mine, theirs].includes('do_not_contact')) continue;
    if (mine && theirs && !same(mine, theirs)) found.push({ field, kept: mine, other: theirs });
  }
  if (kept.owner && other.owner?.is_active && kept.owner.id !== other.owner.id) found.push({ field: 'owner_id', kept: kept.owner.name, other: other.owner.name });
  return found;
}
