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
  case_study: 'Case study',
  confidential: 'Confidential',
};

/** How far a candidate is on one slate. */
export const stage: Labels<'Stage'> = {
  considering: 'Considering',
  contacted: 'Contacted',
  interested: 'Interested',
  interviewing: 'Interviewing',
  presented: 'Presented',
  offer: 'Offer',
  placed: 'Placed',
  declined: 'Declined',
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
  admin: 'Everything a recruiter does, plus people, groups, the holding area and AI settings. Cannot open private candidates of others.',
  recruiter: 'Own and shared candidates, restricted notes, archive, export and lists.',
  researcher: 'Adds and edits own and shared candidates. Cannot see restricted notes or export.',
  read_only: 'Looks at shared candidates only. Cannot see restricted notes or export.',
};

export const access: Labels<'Sharing'> = {
  private: 'Cannot open it',
  view: 'Can look',
  edit: 'Can look and edit',
};

export const progress: Labels<'DocumentStatus'> = {
  queued: 'Waiting to be read',
  reading: 'Taking the text out of the file',
  parsing: 'Filling in the profile',
  review: 'Ready for you to check',
  failed: 'Could not be read',
  done: 'Saved',
};

export const item: Labels<'ItemStatus'> = {
  waiting: 'Waiting',
  reading: 'Being read',
  review: 'To check',
  done: 'Saved',
  duplicate: 'Exact copy',
  failed: 'Could not be read',
  refused: 'Not accepted',
  skipped: 'Left out',
  cancelled: 'Cancelled',
};

export const listField: Labels<'ListField'> = {
  full_name: 'Full name',
  first_name: 'First name',
  middle_name: 'Middle name',
  last_name: 'Last name',
  preferred_name: 'Preferred name',
  suffix: 'Suffix',
  current_title: 'Current title',
  current_employer: 'Current employer',
  email: 'Email',
  phone: 'Phone',
  linkedin: 'LinkedIn',
  website: 'Website',
  location: 'City, state, country',
  location_city: 'City',
  location_state: 'State or region',
  location_country: 'Country',
  relationship_status: 'Relationship',
  industry: 'Industries',
  function: 'Functions',
  executive_level: 'Levels held',
  leadership: 'Leadership experience',
  skill: 'Skills',
  tags: 'Tags',
  profile_summary: 'Summary',
  source: 'Source',
  note: 'Keep in a note',
  ignore: 'Leave out',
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
