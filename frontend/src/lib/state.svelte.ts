import { api, message, whenSignedOut, type Schemas } from './api';
import type { Suggestion } from './words';

export type Permission = Schemas['Permission'];

/** What the whole app shares: who is signed in, the lists, and the current message. */
export const app = $state<{
  ready: boolean;
  me: Schemas['Me'] | null;
  terms: Schemas['TermOut'][];
  tags: Schemas['TagCount'][];
  people: Schemas['Person'][];
  /** The person's own groups; every group for administrators. */
  groups: Schemas['GroupOut'][];
  notice: { text: string; bad: boolean } | null;
  /** Open pop-ups. They cover the page, so they show problems themselves. */
  dialogs: number;
}>({ ready: false, me: null, terms: [], tags: [], people: [], groups: [], notice: null, dialogs: 0 });

/** Says whether the signed-in person may do something. */
export function can(permission: Permission): boolean {
  return app.me?.permissions.includes(permission) ?? false;
}

/** The groups the signed-in person is in. */
export function myGroups(): Schemas['GroupOut'][] {
  return app.groups.filter((group) => group.members.some((one) => one.id === app.me?.id));
}

/** The tags in use, for suggestions. */
export function tagsInUse(): Suggestion[] {
  return app.tags.map((tag) => ({ name: tag.name, count: tag.candidates }));
}

let timer: ReturnType<typeof setTimeout> | undefined;

/** Shows a short message. Problems stay until they are closed. */
export function notify(text: string, bad = false): void {
  clearTimeout(timer);
  app.notice = { text, bad };
  if (!bad) timer = setTimeout(() => (app.notice = null), 4000);
}

/** Runs an action and shows a message if it fails. Returns whether it worked. */
export async function attempt(action: () => Promise<unknown>, done?: string): Promise<boolean> {
  try {
    await action();
  } catch (error) {
    notify(message(error), true);
    return false;
  }
  if (done) notify(done);
  return true;
}

/** Loads the categories, tags, people and groups used by forms and filters. */
export async function loadLists(): Promise<void> {
  [app.terms, app.tags, app.people, app.groups] = await Promise.all([
    api.get<Schemas['TermOut'][]>('/terms'),
    api.get<Schemas['TagCount'][]>('/tags'),
    api.get<Schemas['Person'][]>('/people'),
    api.get<Schemas['GroupOut'][]>('/groups'),
  ]);
}

/** Finishes signing in. */
export async function enter(me: Schemas['Me']): Promise<void> {
  app.notice = null;
  await loadLists();
  app.me = me;
}

/** Picks up an existing session when the page opens. */
export async function resume(): Promise<void> {
  try {
    // Together, because every trip to a server that has to wake up is slow.
    [app.me] = await Promise.all([api.get<Schemas['Me']>('/auth/me'), loadLists()]);
  } catch {
    app.me = null; // The sign-in screen explains the rest.
  }
  app.ready = true;
}

/** Forgets everything that belongs to the signed-in person. */
function clear(): void {
  Object.assign(app, { me: null, terms: [], tags: [], people: [], groups: [] });
}

/** Signs out here and on the server. */
export async function leave(): Promise<void> {
  if (await attempt(() => api.post('/auth/sign-out'))) {
    clear();
    location.hash = '#/';
  }
}

whenSignedOut(() => {
  if (app.me) notify('You were signed out. Please sign in again.', true);
  clear();
});
