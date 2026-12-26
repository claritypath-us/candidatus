import type { Schemas } from './api';

export type Event =
  | { kind: 'note'; id: string; when: string; note: Schemas['NoteOut'] }
  | { kind: 'contact'; id: string; when: string; contact: Schemas['InteractionOut'] }
  | { kind: 'change'; id: string; when: string; change: Schemas['ChangeOut'] };

export type EventKind = Event['kind'];

/** Entries that would repeat a note or contact that is already in the list. */
function repeats(change: Schemas['ChangeOut']): boolean {
  return change.entity === 'interaction'
    ? change.action === 'logged'
    : change.entity === 'note' && change.action !== 'removed';
}

/** Merges notes, contact and changes into one list, newest first. */
export function buildTimeline(history: Schemas['History']): Event[] {
  const events: Event[] = [
    ...history.notes.map((note) => ({ kind: 'note', id: note.id, when: note.created_at, note }) as const),
    ...history.interactions.map(
      // A contact has a day but no time; place it at the end of that day.
      (contact) =>
        ({ kind: 'contact', id: contact.id, when: `${contact.occurred_on}T23:59:59Z`, contact }) as const,
    ),
    ...history.changes
      .filter((change) => !repeats(change))
      .map((change) => ({ kind: 'change', id: change.id, when: change.at, change }) as const),
  ];
  return events.sort((a, b) => Date.parse(b.when) - Date.parse(a.when));
}

/** Shows an old or new value from the change log. */
export function show(value: unknown): string {
  if (value === null || value === undefined || value === '') return 'empty';
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'empty';
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  return String(value);
}
