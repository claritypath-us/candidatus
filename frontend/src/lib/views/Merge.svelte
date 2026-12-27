<script lang="ts">
  import { untrack } from 'svelte';
  import { api, message, type Schemas } from '../api';
  import { differences, type MergeField } from '../candidate';
  import { day } from '../format';
  import { career, listField, relationship, relocation, words } from '../labels';
  import { go } from '../route.svelte';
  import { attempt } from '../state.svelte';

  /** Compares two profiles of one person and merges them. Without `other`, asks who it is. */
  interface Props { kept: string; other?: string | undefined }
  const { kept, other }: Props = $props();
  type Person = Schemas['CandidateOut'];

  let one = $state.raw<Person | null>(null);
  let two = $state.raw<Person | null>(null);
  let take = $state<MergeField[]>([]);
  let problem = $state('');
  let busy = $state(false);
  let text = $state('');
  let results = $state.raw<Schemas['CandidateRow'][]>([]);
  let searched = $state(false);

  const LABELS: Record<string, string> = { ...career, ...relationship, ...relocation };
  const CODES = new Set<MergeField>(['career_status', 'relationship_status', 'relocation']);
  const heading = (field: MergeField) => field in listField ? listField[field as keyof typeof listField] : words(field);
  const show = (field: MergeField, value: string) => (CODES.has(field) ? (LABELS[value] ?? value) : value);
  const differs = $derived(one && two ? differences(one, two) : []);
  const blocked = $derived(one && two && [one, two].some((person) => person.relationship_status === 'do_not_contact'));
  const exposed = $derived(one && two && two.sharing === 'private' && (one.sharing !== 'private' || (!one.is_mine && !one.is_held) || one.shares.some((row) => !two?.shares.some((other) => other.group_id === row.group_id))));
  const amount = (count: number, name: string) => `${count} ${name}${count === 1 ? '' : 's'}`;
  const facts = (person: Person) => [
    [person.current_title, person.current_employer].filter(Boolean).join(' at ') || 'No current job',
    [person.location_city, person.location_state, person.location_country].filter(Boolean).join(', '),
    ...person.contacts.map((row) => row.value),
    `${amount(person.positions.length, 'job')}, ${person.education.length} in education, ${person.terms.length} categories and skills`,
    `Added ${day(person.created_at)}`,
  ].filter(Boolean);

  $effect(() => {
    untrack(() => {
      Promise.all([api.get<Person>(`/candidates/${kept}`), other ? api.get<Person>(`/candidates/${other}`) : null]).then(
        ([first, second]) => {
          one = first;
          two = second;
          if (second && first.id === second.id) go(`/candidate/${first.id}`); // Already merged.
        },
        (error) => (problem = message(error)),
      );
    });
  });
  /** Searches shortly after typing stops; an older answer never replaces a newer one. */
  $effect(() => {
    const wanted = text.trim();
    let stale = false;
    const timer = setTimeout(async () => {
      if (!wanted) { results = []; searched = false; return; }
      try {
        const page = await api.get<Schemas['CandidatePage']>(`/candidates?${new URLSearchParams({ q: wanted, scope: 'mine' })}`);
        if (!stale) { results = page.items.filter((row) => row.id !== kept); searched = true; }
      } catch (error) { if (!stale) problem = message(error); }
    }, 250);
    return () => { stale = true; clearTimeout(timer); };
  });

  const merge = async () => {
    busy = true;
    const chosen = $state.snapshot(take).filter((field) => differs.some((row) => row.field === field));
    if (await attempt(() => api.post(`/candidates/${kept}/merge`, { candidate_id: other, take: chosen }), 'Merged. You can undo this on the profile.')) go(`/candidate/${kept}`);
    busy = false;
  };
</script>

{#if problem}<p class="error" role="alert">{problem}</p><a class="link" href="#/candidates">Back to candidates</a>
{:else if !one}<p class="text-muted">Loading…</p>
{:else if !other}
  <div class="max-w-3xl space-y-5">
    <div><a class="link" href="#/candidate/{kept}">Back to {one.display_name}</a><h1>Which profile is also {one.display_name}?</h1></div>
    <input type="search" bind:value={text} aria-label="Find the other profile" placeholder="Search by name, employer or email" />
    {#if searched}
      <ul class="rows panel py-2!">
        {#each results as row (row.id)}
          <li class="relative py-3"><a class="font-medium after:absolute after:inset-0 hover:underline" href="#/merge/{kept}/{row.id}">{row.display_name}</a><p class="hint">{[row.current_title, row.current_employer].filter(Boolean).join(' at ') || 'No current job'}</p></li>
        {:else}<li class="py-3 text-muted">None of your own candidates match.</li>{/each}
      </ul>
    {/if}
  </div>
{:else if two}
  <div class="max-w-5xl space-y-6">
    <div>
      <h1>Is this the same person?</h1>
      <p class="mt-1 text-muted">Both profiles become one. Jobs, education, contact details, skills and tags are combined, and notes, logged contact and resumes move along. You can undo it later.</p>
    </div>
    <div class="grid gap-4 md:grid-cols-2">
      {#each [[one, 'Stays'], [two, 'Merged into it']] as const as [person, label] (person.id)}
        <section class="panel">
          <span class="chip">{label}</span>
          <h2 class="mt-2"><a class="wrap-anywhere underline underline-offset-3" href="#/candidate/{person.id}">{person.display_name}</a></h2>
          <ul class="mt-1">{#each facts(person) as fact, index (index)}<li class="wrap-anywhere">{fact}</li>{/each}</ul>
        </section>
      {/each}
    </div>
    <a class="btn-quiet" href="#/merge/{two.id}/{one.id}">Keep the other one instead</a>

    {#if differs.length}
      <section class="panel">
        <h2>Which is right?</h2>
        {#each differs as row (row.field)}
          <fieldset class="border-t border-line py-3 first-of-type:border-0">
            <legend class="float-left mb-1 font-medium">{heading(row.field)}</legend>
            <div class="clear-both grid gap-x-6 md:grid-cols-2">
              <label class="tick"><input type="radio" name={row.field} checked={!take.includes(row.field)} onchange={() => (take = take.filter((field) => field !== row.field))} /><span class="line-clamp-4 min-w-0 wrap-anywhere">{show(row.field, row.kept)}</span></label>
              <label class="tick"><input type="radio" name={row.field} checked={take.includes(row.field)} onchange={() => (take = [...take, row.field])} /><span class="line-clamp-4 min-w-0 wrap-anywhere">{show(row.field, row.other)}</span></label>
            </div>
          </fieldset>
        {/each}
      </section>
    {/if}
    {#if blocked}<p class="doubt">One of them is marked “Do not contact”, so the merged profile will be too.</p>{/if}
    {#if exposed}<p class="doubt">The profile that stays is shared with more people, who will also see everything from the other one.</p>{/if}
    <div class="flex flex-wrap gap-3">
      <button type="button" class="btn" disabled={busy} onclick={merge}>{busy ? 'Merging…' : 'Merge the profiles'}</button>
      <a class="btn-quiet" href="#/candidate/{kept}">Cancel</a>
    </div>
  </div>
{/if}
