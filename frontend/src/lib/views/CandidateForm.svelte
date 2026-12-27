<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import { api, type Schemas } from '../api';
  import { fieldsOf, remark, withDraft, type CandidateFields, type TextField } from '../candidate';
  import { career, contact, options, relationship, relocation } from '../labels';
  import Choice from '../parts/Choice.svelte';
  import Terms from '../parts/Terms.svelte';
  import Words from '../parts/Words.svelte';
  import { go } from '../route.svelte';
  import { app, attempt, loadLists, myGroups, tagsInUse } from '../state.svelte';

  /** Adds a candidate by hand, edits one, or checks what was read from a resume (`review`). */
  interface Review { draft: Schemas['ResumeDraft']; save: (values: object) => Promise<Schemas['CandidateOut']>; entries: Snippet; cancel: string; next?: () => Promise<string> }
  interface Props { person?: Schemas['CandidateOut'] | undefined; review?: Review; onsaved?: (person: Schemas['CandidateOut']) => void }
  const { person, review, onsaved }: Props = $props();

  const KINDS = [['industry', 'Industries'], ['function', 'Functions'], ['executive_level', 'Levels held'], ['leadership', 'Leadership experience']] as const;
  const NAMES = { first_name: 'First name', preferred_name: 'Preferred name', middle_name: 'Middle name', last_name: 'Last name', suffix: 'Suffix' } as const;

  const start = untrack(() => fieldsOf(person));
  let form = $state<CandidateFields>(untrack(() => structuredClone(review ? withDraft(start, review.draft) : start)));
  if (untrack(() => !person && !form.contacts.length)) form.contacts = [{ kind: 'email', value: '' }, { kind: 'phone', value: '' }, { kind: 'linkedin', value: '' }];
  let note = $state('');
  let busy = $state(false);
  let saved = false;

  const cleaned = (): CandidateFields => ({ ...$state.snapshot(form), contacts: $state.snapshot(form.contacts).filter((row) => row.value.trim()) });
  /** Only what changed is sent, so two people editing different fields do not undo each other. */
  const changes = () => Object.fromEntries(Object.entries(cleaned()).filter(([name, value]) => JSON.stringify(value) !== JSON.stringify(start[name as keyof CandidateFields])));

  const submit = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    await attempt(async () => {
      const result = review
        ? await review.save(person ? changes() : cleaned())
        : person
        ? await api.patch<Schemas['CandidateOut']>(`/candidates/${person.id}`, changes())
        : await api.post<Schemas['CandidateOut']>('/candidates', { ...cleaned(), note });
      saved = true;
      onsaved?.(result);
      await loadLists(); // New tags and skills become suggestions.
      go(review?.next ? await review.next() : `/candidate/${result.id}`);
    }, 'Saved.');
    busy = false;
  };
  const guard = (event: BeforeUnloadEvent) => { if (!saved && (note || Object.keys(changes()).length)) event.preventDefault(); };
  /** Who a new candidate is shared with from the start, if anyone. */
  const audience = $derived(app.me?.default_sharing === 'private' ? '' : app.me?.default_group_id ? myGroups().find((group) => group.id === app.me?.default_group_id)?.name : 'everyone here');
</script>

<svelte:window onbeforeunload={guard} />

<!-- Under a text box: what the resume says when it differs, or a warning when it says nothing. -->
{#snippet about(name: TextField)}
  {const found = $derived(review ? remark(review.draft, name, form[name]) : null)}
  {#if found?.kind === 'doubt'}<p class="doubt">Not in the resume word for word, please check.</p>
  {:else if found?.kind === 'other'}<p class="hint mt-1 wrap-anywhere">Resume: {found.value} <button type="button" class="link" aria-label="Use {found.value}" onclick={() => (form[name] = found.value)}>Use</button></p>{/if}
{/snippet}
{#snippet box(name: TextField, label: string)}
  <div><label class="field"><span>{label}</span><input bind:value={form[name]} maxlength="300" autocomplete="off" /></label>{@render about(name)}</div>
{/snippet}

<form onsubmit={submit} class="max-w-4xl space-y-6">
  {#if !review}<h1>{person ? `Edit ${person.display_name}` : 'Add candidate by hand'}</h1>{/if}

  <section class="panel space-y-5">
    <h2>Name</h2>
    <div class="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {#each Object.entries(NAMES) as [name, label] (name)}{@render box(name as keyof typeof NAMES, label)}{/each}
    </div>
    <p class="hint">A first or last name is enough to start.</p>
  </section>

  <section class="panel space-y-5">
    <h2>Now</h2>
    <div class="grid gap-5 sm:grid-cols-2">
      {@render box('current_title', 'Current title')}
      {@render box('current_employer', 'Current employer')}
      <Choice label="Career status" labels={career} bind:value={form.career_status} empty="Not known" />
      <Choice label="Relationship" labels={relationship} bind:value={form.relationship_status} />
    </div>
  </section>

  {@render review?.entries()}

  <section class="panel space-y-4">
    <h2>Contact details</h2>
    {#each form.contacts as row, index (row)}
      <div class="flex flex-wrap gap-3">
        <select class="w-full! sm:w-40!" bind:value={row.kind} aria-label="Kind of contact detail">{#each options(contact) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select>
        <input class="w-auto! min-w-48 flex-1" bind:value={row.value} maxlength="300" aria-label={contact[row.kind]} type={row.kind === 'email' ? 'email' : 'text'} autocomplete="off" />
        <button type="button" class="btn-quiet px-3!" aria-label="Remove this {contact[row.kind]}" onclick={() => form.contacts.splice(index, 1)}>Remove</button>
      </div>
      {#if review?.draft.doubts?.includes(`${row.kind}: ${row.value}`)}<p class="doubt">Not in the resume word for word, please check.</p>{/if}
    {/each}
    <button type="button" class="btn-quiet" onclick={() => form.contacts.push({ kind: 'email', value: '' })}>Add another</button>
    <p class="hint">The first of each kind is the main one.</p>
  </section>

  <section class="panel space-y-5">
    <h2>Location</h2>
    <div class="grid gap-5 sm:grid-cols-3">
      {@render box('location_city', 'City')}
      {@render box('location_state', 'State or region')}
      {@render box('location_country', 'Country')}
    </div>
    <div class="grid gap-5 sm:grid-cols-2">
      <label class="field"><span>Preferred location</span><input bind:value={form.preferred_location} maxlength="300" autocomplete="off" /></label>
      <Choice label="Would relocate" labels={relocation} bind:value={form.relocation} empty="Not known" />
    </div>
  </section>

  <section class="panel space-y-5">
    <h2>Experience</h2>
    <label class="field"><span>Summary</span><textarea rows="5" bind:value={form.profile_summary} maxlength="20000"></textarea></label>
    {@render about('profile_summary')}
    {#if review}<p class="hint">The categories below are the AI's suggestions, so check them.</p>{/if}
    <div class="grid gap-5 sm:grid-cols-2">
      {#each KINDS as [kind, label] (kind)}
        {const own = $derived(app.terms.filter((term) => term.kind === kind).map((term) => term.id))}
        <Terms {label} {kind} bind:values={() => form.term_ids.filter((id) => own.includes(id)), (ids) => (form.term_ids = [...form.term_ids.filter((id) => !own.includes(id)), ...ids])} />
      {/each}
    </div>
    <Words label="Skills" bind:values={form.skills} suggestions={app.terms.filter((term) => term.kind === 'skill' && term.is_active).map((term) => ({ name: term.name }))} />
  </section>

  <section class="panel space-y-5">
    <h2>Your records</h2>
    <Words label="Tags" bind:values={form.tags} suggestions={tagsInUse()} />
    <label class="field"><span>Source</span><input bind:value={form.source} maxlength="300" placeholder="Referral, conference, application…" autocomplete="off" /></label>
    {#if !person}<p class="hint">{!audience ? 'Only you will see this candidate. You can share the profile once it is saved.' : `This candidate will be shared with ${audience}, as you chose in Settings.`}</p>{/if}
    {#if !person && !review}<label class="field"><span>First note</span><textarea bind:value={note} maxlength="20000"></textarea></label>{/if}
  </section>

  <div class="flex flex-wrap gap-3">
    <button class="btn" disabled={busy}>{busy ? 'Saving…' : review && person ? `Save to ${person.display_name}` : 'Save candidate'}</button>
    <a class="btn-quiet" href={review ? `#${review.cancel}` : person ? `#/candidate/${person.id}` : '#/new'}>{review ? 'Leave without saving' : 'Cancel'}</a>
  </div>
</form>
