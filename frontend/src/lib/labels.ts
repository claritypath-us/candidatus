import type { Schemas } from './api';

/** Words for the API's codes. A missing code is a type error. */
type Labels<Code extends keyof Schemas> = Schemas[Code] extends string
  ? Record<Schemas[Code], string>
  : never;

export const relationship: Labels<'Relationship'> = {
  new: 'New',
  unreviewed: 'Unreviewed',
  active: 'Active relationship',
  passive: 'Passive candidate',
  not_interested: 'Not interested',
  do_not_contact: 'Do not contact',
  unavailable: 'Unavailable',
  placed: 'Placed',
};

export const career: Labels<'CareerStatus'> = {
  employed: 'Employed',
  between_roles: 'Between roles',
  retired: 'Retired',
};

export const relocation: Labels<'Relocation'> = { yes: 'Yes', maybe: 'Maybe', no: 'No' };

export const contact: Labels<'ContactKind'> = {
  email: 'Email',
  phone: 'Phone',
  linkedin: 'LinkedIn',
  website: 'Website',
  alternate_name: 'Also known as',
  external_id: 'Other ID',
};

export const term: Labels<'TermKind'> = {
  industry: 'Industry',
  function: 'Function',
  executive_level: 'Level',
  leadership: 'Leadership experience',
  skill: 'Skill',
  ownership: 'Company ownership',
};

export const note: Labels<'NoteType'> = {
  general: 'General',
  career_interest: 'Career interest',
  compensation: 'Compensation',
  availability: 'Availability',
  relocation: 'Relocation',
  interview: 'Interview',
  assessment: 'Assessment',
  reference: 'Reference',
  client_feedback: 'Client feedback',
  follow_up: 'Follow-up',
  referral: 'Referral',
  confidential: 'Confidential',
};

export const interaction: Labels<'InteractionType'> = {
  call: 'Call',
  email: 'Email',
  meeting: 'Meeting',
  interview: 'Interview',
  expressed_interest: 'Expressed interest',
  declined: 'Declined',
  referred_someone: 'Referred someone',
  placed: 'Placed',
  follow_up: 'Follow-up',
  resume_received: 'Resume received',
};

export const direction: Labels<'Direction'> = {
  outbound: 'I contacted them',
  inbound: 'They contacted me',
};

export const revenue: Labels<'RevenueBand'> = {
  under_10m: 'Under $10M',
  '10m_50m': '$10M to $50M',
  '50m_100m': '$50M to $100M',
  '100m_500m': '$100M to $500M',
  '500m_1b': '$500M to $1B',
  over_1b: 'Over $1B',
};

export const employees: Labels<'EmployeeBand'> = {
  under_50: 'Under 50',
  '50_250': '50 to 250',
  '250_1000': '250 to 1,000',
  '1000_5000': '1,000 to 5,000',
  over_5000: 'Over 5,000',
};

export const role: Labels<'Role'> = {
  admin: 'Administrator',
  recruiter: 'Recruiter',
  researcher: 'Researcher',
  read_only: 'Read only',
};

export const roleHint: Labels<'Role'> = {
  admin: 'Everything, including people and permanent deletion.',
  recruiter: 'All candidates and restricted notes, archive, export and lists.',
  researcher: 'Adds and edits candidates. Cannot see restricted notes or export.',
  read_only: 'Looks only. Cannot see restricted notes or export.',
};

export const progress: Labels<'DocumentStatus'> = {
  queued: 'Waiting to be read',
  reading: 'Taking the text out of the file',
  parsing: 'Filling in the profile',
  review: 'Ready for you to check',
  failed: 'Could not be read',
  done: 'Saved',
};

/** Says whether a resume is still on its way to being ready. */
export function busy(status: Schemas['DocumentStatus']): boolean {
  return status === 'queued' || status === 'reading' || status === 'parsing';
}

/** Lists a label map as code and label pairs, for a select box. */
export function options<Code extends string>(labels: Record<Code, string>): [Code, string][] {
  return Object.entries(labels) as [Code, string][];
}

/** Turns a field name such as `current_title` into words. */
export function words(name: string): string {
  const text = name.replaceAll('_', ' ').replace(/\bid\b/, '').trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}
